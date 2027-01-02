"""실행 서비스를 부른다(contracts/approvals/writer.openapi.yaml).

승인 창구는 DB에 닿지 않는다. 신청을 읽는 것도 여기를 거친다. 받은 답은 형식을 본 뒤에만 쓰고,
사람에게 보여 주는 값은 실행 서비스가 준 JSON 그대로다.
"""

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

import httpx2
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)

from .text import is_stored_reason, is_visible

# 신청을 읽는 것(하나, 목록)을 기다리는 시간. 읽기 3초, 정책 1초, 결정 15초를 더해도
# 승인 창구를 부르는 쪽의 25초 안에 끝난다(contracts/common.md).
READ_SECONDS = 3.0
# 승인이나 거절의 답을 기다리는 시간(contracts/common.md의 "M3에서 더하는 것"의 시간 제한).
DECIDE_SECONDS = 15.0
CONNECT_SECONDS = 2.0
MAX_LISTED = 200

Status = Literal["pending", "approved", "rejected", "executed", "failed"]
REQUEST_ID = re.compile(r"TRQ-[0-9A-HJKMNP-TV-Z]{8}")
IDENTIFIER = r"^[a-z0-9][a-z0-9._-]{0,63}$"
# 실행 서비스의 오류 코드와 그 상태. 짝이 맞지 않는 답은 답으로 치지 않는다.
_REFUSALS = {
    "invalid_request": 400,
    "self_approval": 403,
    "request_not_found": 404,
    "already_decided": 409,
    "ledger_unavailable": 503,
    # 금고에서 DB의 자격증명을 받지 못했다. ledger_unavailable과 같은 보장이다(단계 2).
    "credentials_unavailable": 503,
}


class Unreachable(Exception):
    """연결하지 못했다. 보낸 것이 없으므로 바뀐 것도 없다."""


class NoAnswer(Exception):
    """보냈지만 쓸 수 있는 답을 받지 못했다. 쓰는 요청이었다면 반영됐는지 모른다."""


class Refused(Exception):
    """실행 서비스가 오류로 답했다. 바뀐 것이 없다."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def uuid_text(value: str) -> str:
    if str(UUID(value)) != value.lower():
        raise ValueError("UUID의 형식이 아니다")
    return value


def _moment(value: str) -> str:
    if datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("시간대가 없다")
    return value


def _check(passes: Any) -> Any:
    def validator(value: str) -> str:
        if not passes(value):
            raise ValueError("받을 수 없는 글자가 있다")
        return value

    return AfterValidator(validator)


_Identifier = Annotated[str, StringConstraints(pattern=IDENTIFIER)]
_Uuid = Annotated[str, AfterValidator(uuid_text)]
_Moment = Annotated[str, AfterValidator(_moment)]
# 승인권자가 보고 결정하는 글이다. 보이지 않는 글자가 든 값은 보여 주지 않는다.
_Name = Annotated[str, StringConstraints(min_length=1, max_length=50), _check(is_visible)]


class TransferRequest(BaseModel):
    """저장된 신청(contracts/approvals/openapi.yaml의 TransferRequest)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    request_id: Annotated[str, StringConstraints(pattern=f"^{REQUEST_ID.pattern}$")]
    status: Status
    requested_by: _Identifier
    agent: _Identifier
    session_id: _Uuid
    run_id: _Uuid
    call_id: _Uuid
    from_department: _Name
    to_department: _Name
    expense_item: _Name
    quarter: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-Q[1-4]$")]
    amount: Annotated[int, Field(ge=1)]
    available_at_intake: int
    contract_package: Annotated[str, StringConstraints(max_length=200), _check(is_visible)]
    contract_version: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    requested_at: _Moment
    decided_by: _Identifier | None
    decided_at: _Moment | None
    decision_id: _Uuid | None
    rejection_reason: Annotated[str, _check(is_stored_reason)] | None
    failure_reason: Literal["insufficient_balance"] | None
    applied: bool
    # 실행이 끝난 때. 실행 서비스가 아직 싣지 않으면 항목이 없다(ADR-T128-03).
    finished_at: _Moment | None = None


@dataclass(frozen=True)
class Stored:
    """실행 서비스가 준 신청 하나. shown은 받은 JSON 그대로이고 fields는 형식을 본 값이다."""

    shown: dict[str, Any]
    fields: TransferRequest


def _stored(value: Any) -> Stored:
    try:
        return Stored(value, TransferRequest.model_validate(value))
    except ValidationError:
        raise NoAnswer from None


class Ledger:
    def __init__(self, http: httpx2.AsyncClient, base_url: str) -> None:
        self._http = http
        self._base = f"{base_url}/v1/transfer-requests"

    async def read(self, request_id: str) -> Stored | None:
        """신청 하나. 없으면 None이다."""
        try:
            stored = _stored(await self._call("GET", f"/{request_id}", READ_SECONDS))
        except Refused as refused:
            if refused.code == "request_not_found":
                return None
            raise
        if stored.fields.request_id != request_id:
            raise NoAnswer
        return stored

    async def listing(self, departments: tuple[str, ...], status: str) -> list[Stored]:
        """보내는 부서가 departments 가운데 하나인 신청. 접수한 순서다."""
        params = [("from_department", name) for name in departments] + [("status", status)]
        answer = await self._call("GET", "", READ_SECONDS, params=params)
        if not isinstance(answer, dict) or answer.keys() != {"requests"}:
            raise NoAnswer
        requests = answer["requests"]
        if not isinstance(requests, list) or len(requests) > MAX_LISTED:
            raise NoAnswer
        listed = [_stored(item) for item in requests]
        # 묻지 않은 부서나 상태의 신청이 섞인 답은 답으로 치지 않는다. 골라서 보여 주지도 않는다.
        for stored in listed:
            if stored.fields.from_department not in departments or stored.fields.status != status:
                raise NoAnswer
        return listed

    async def decide(
        self,
        action: Literal["approve", "reject"],
        request_id: str,
        decided_by: str,
        decision_id: str,
        reason: str | None,
    ) -> Stored:
        """승인이나 거절을 적게 한다. 승인은 실행까지 간다. 돌아오는 것은 지금의 신청이다."""
        body = {"decided_by": decided_by, "decision_id": decision_id}
        if reason is not None:
            body["reason"] = reason
        path = f"/{request_id}/{action}"
        stored = _stored(await self._call("POST", path, DECIDE_SECONDS, json=body))
        expected = ("approved", "executed", "failed") if action == "approve" else ("rejected",)
        if stored.fields.request_id != request_id or stored.fields.status not in expected:
            raise NoAnswer
        return stored

    async def _call(self, method: str, path: str, seconds: float, **content: Any) -> Any:
        """200의 본문을 돌려준다. 그 밖은 Unreachable, Refused, NoAnswer 가운데 하나다."""
        try:
            async with asyncio.timeout(seconds):
                response = await self._http.request(method, self._base + path, **content)
        except (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout):
            raise Unreachable from None
        except Exception:  # 시간 초과, 끊김, 그 밖의 무엇이든
            raise NoAnswer from None
        try:
            answer = json.loads(response.content)
        except (ValueError, RecursionError):
            raise NoAnswer from None
        if response.status_code == 200:
            return answer
        code = answer.get("code") if isinstance(answer, dict) else None
        if isinstance(code, str) and _REFUSALS.get(code) == response.status_code:
            raise Refused(code)
        raise NoAnswer
