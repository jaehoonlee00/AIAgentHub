"""승인 창구의 경로(contracts/approvals/openapi.yaml).

요청 하나를 다루는 순서는 contracts/approvals/README.md의 표와 같다. 인증, 형식, 신청 읽기, 정책,
기록(attempt), 실행 서비스, 기록(result)이고 어느 줄에서 끝나든 그 아래는 하지 않는다.
"""

import json
import logging
from typing import Any, Literal, get_args
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .identity import Identity, Person
from .ledger import REQUEST_ID, Ledger, NoAnswer, Refused, Status, Stored, Unreachable
from .logs import utc_now
from .policy import Policy
from .problems import Problem
from .record import ApprovalLog
from .text import is_new_reason
from .trail import Trails

logger = logging.getLogger("aiagenthub_approvals.app")

Action = Literal["approve", "reject"]
# 거절의 본문은 사유 하나다. 200자를 모두 \uXXXX의 짝으로 적어도 이 안에 든다.
MAX_BODY_BYTES = 8 * 1024
REASON_RULE = "reason은 1자 이상 200자 이하의 한 줄이다. 제어 문자와 보이지 않는 글자는 쓸 수 없다"
# 실행 서비스가 바뀐 것이 없다고 답한 오류와, 승인 창구가 돌려주는 오류의 (code, reason).
_UNCHANGED: dict[str, tuple[str, str | None]] = {
    "invalid_request": ("invalid_request", None),
    "self_approval": ("not_permitted", "self_approval"),
    "request_not_found": ("request_not_found", None),
    "already_decided": ("already_decided", None),
    "ledger_unavailable": ("ledger_unavailable", None),
    "credentials_unavailable": ("credentials_unavailable", None),
}


def create_app(
    identify: Identity, policy: Policy, ledger: Ledger, records: ApprovalLog, trails: Trails
) -> FastAPI:
    # 자동 문서는 화면을 외부 CDN에서 받고, 명세의 원본은 contracts/이므로 끈다.
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.add_exception_handler(Problem, _on_problem)
    app.add_exception_handler(RequestValidationError, _on_invalid)
    app.add_exception_handler(HTTPException, _on_http_error)
    app.add_exception_handler(Exception, _on_crash)

    async def read(request_id: str) -> Stored | None:
        try:
            return await ledger.read(request_id)
        except (Unreachable, NoAnswer, Refused) as error:
            raise _unread(error) from None

    async def listable(person: Person) -> tuple[str, ...]:
        """이 사람이 볼 수 있는 보내는 부서. 없으면 403, 판정을 받지 못하면 503이다."""
        verdict = await policy.may_list(person)
        if verdict.outcome == "deny":
            raise Problem("not_permitted", reason=verdict.reason)
        if verdict.outcome != "allow":
            raise Problem("policy_unavailable")
        return verdict.departments

    @app.get("/v1/transfer-requests")
    async def list_requests(request: Request) -> dict[str, Any]:
        person = await identify(request)
        chosen = request.query_params.getlist("status") or ["pending"]
        if len(chosen) != 1 or chosen[0] not in get_args(Status):
            raise Problem("invalid_request", "status의 형식이 틀렸다")
        departments = await listable(person)
        try:
            listed = await ledger.listing(departments, chosen[0])
        except (Unreachable, NoAnswer, Refused) as error:
            raise _unread(error) from None
        return {"requests": [stored.shown for stored in listed]}

    @app.get("/v1/transfer-requests/{request_id}")
    async def get_request(request: Request, request_id: str) -> dict[str, Any]:
        person = await identify(request)
        _check_request_id(request_id)
        departments = await listable(person)
        stored = await read(request_id)
        if stored is None:
            raise Problem("request_not_found")
        if stored.fields.from_department not in departments:
            # 목록에 나올 수 없는 신청이다. 보내는 부서의 책임자가 아니다.
            raise Problem("not_permitted", reason="not_budget_owner")
        return stored.shown

    @app.get("/v1/transfer-requests/{request_id}/trail")
    async def get_trail(request: Request, request_id: str) -> dict[str, Any]:
        """처리 기록. 차례는 contracts/approvals/README.md의 "처리 기록의 조회"다. 읽기만 한다."""
        person = await identify(request)
        _check_request_id(request_id)
        stored = await read(request_id)
        # 없는 번호에도 묻는다. 묻지 않으면 정책이 내려가 있을 때 번호가 있는지 드러난다.
        asked = None
        if stored is not None:
            asked = {
                "request_id": request_id,
                "requested_by": stored.fields.requested_by,
                "from_department": stored.fields.from_department,
            }
        verdict = await policy.may_view(person, asked)
        if verdict.outcome == "unchecked":
            raise Problem("policy_unavailable")
        if verdict.outcome != "allow" or stored is None:
            # 없는 번호와 볼 수 없는 번호가 여기서 함께 끝난다. 정책의 사유는 어디에도 싣지 않는다.
            raise Problem("request_not_found")
        return await trails.of(stored)

    async def decide(request: Request, request_id: str, action: Action) -> JSONResponse:
        # 1. 사람
        person = await identify(request)
        # 2. 형식. 본문에서 받는 것은 거절 사유뿐이다. 승인의 본문은 읽지 않는다.
        _check_request_id(request_id)
        reason = await _read_reason(request) if action == "reject" else None
        # 3. 저장된 신청
        stored = await read(request_id)
        if stored is None:
            # 없는 번호와 볼 수 없는 번호를 가려 주지 않는다. 책임지는 부서가 있는 사람에게만 404다.
            await listable(person)
            raise Problem("request_not_found")
        # 4. 정책. 물음의 값은 저장된 신청의 것이다. 판정이 무엇이든 5로 간다.
        fields = stored.fields
        transfer = {
            "from_department": fields.from_department,
            "to_department": fields.to_department,
            "expense_item": fields.expense_item,
            "quarter": fields.quarter,
            "amount": fields.amount,
        }
        verdict = await policy.may_decide(person, action, request_id, fields.requested_by, transfer)
        # 5. 기록. 쓰지 못하면 판정도 알려 주지 않고 실행 서비스도 부르지 않는다.
        entry = {
            "decision_id": str(uuid4()),
            "request_id": request_id,
            "action": action,
            "user": person.id,
        }
        try:
            records.write(
                {"time": utc_now(), "kind": "attempt", **entry, "policy": verdict.record()}
            )
        except OSError:
            logger.error("approval.record_failed", extra={"kind": "attempt", **entry})
            raise Problem("record_failed") from None
        logger.info("approval.attempt", extra={**entry, **verdict.record()})
        if verdict.outcome == "deny":
            raise Problem("not_permitted", reason=verdict.reason)
        if verdict.outcome != "allow":
            raise Problem("policy_unavailable")
        # 6. 실행 서비스
        problem, current, conflict = await _execute(ledger, action, entry, reason)
        # 7. 결과의 기록. 바뀐 것이 없다는 답이면 3에서 읽은 상태를, 답을 받지 못했으면
        # unknown을 적는다.
        result: dict[str, Any] = {"status": "unknown", "applied": None}
        if problem is None or problem.code != "execution_unknown":
            known = (current or stored).fields
            result = {"status": known.status, "applied": known.applied}
        if conflict:
            result["conflict"] = True
        try:
            records.write({"time": utc_now(), "kind": "result", **entry, **result})
        except OSError:
            # 되돌리지 않는다. 결과는 신청 줄에 있고 attempt 줄이 그 결정을 가리킨다.
            logger.error("approval.record_failed", extra={"kind": "result", **entry})
        logger.info("approval.result", extra={**entry, **result})
        if problem is not None:
            raise problem
        assert current is not None
        # 8. 보여 주는 값은 실행 서비스가 준 것뿐이다.
        return JSONResponse(current.shown)

    @app.post("/v1/transfer-requests/{request_id}/approve")
    async def approve(request: Request, request_id: str) -> JSONResponse:
        return await decide(request, request_id, "approve")

    @app.post("/v1/transfer-requests/{request_id}/reject")
    async def reject(request: Request, request_id: str) -> JSONResponse:
        return await decide(request, request_id, "reject")

    return app


def _unread(error: Unreachable | NoAnswer | Refused) -> Problem:
    """신청을 읽지 못했다. 읽기만 했으므로 무엇이 틀렸든 바뀐 것이 없다."""
    logger.warning("ledger.unavailable", extra={"error_type": type(error).__name__})
    if isinstance(error, Refused) and error.code == "credentials_unavailable":
        return Problem("credentials_unavailable")
    return Problem("ledger_unavailable")


async def _execute(
    ledger: Ledger, action: Action, entry: dict[str, str], reason: str | None
) -> tuple[Problem | None, Stored | None, bool]:
    """실행 서비스를 부른다. (돌려줄 오류, 지금의 신청, 반대로 끝난 신청인가)를 돌려준다."""
    try:
        current = await ledger.decide(
            action, entry["request_id"], entry["user"], entry["decision_id"], reason
        )
    except Unreachable:
        return Problem("ledger_unavailable"), None, False
    except Refused as refused:
        if refused.code == "self_approval":
            # 정책이 먼저 걸렀어야 한다. 정책의 자료와 DB의 제약이 어긋났다.
            logger.error("approval.self_approval_reached_ledger", extra=entry)
        code, policy_reason = _UNCHANGED[refused.code]
        return Problem(code, reason=policy_reason), None, refused.code == "already_decided"
    except NoAnswer:
        # 반영됐을 수 있다. 신청을 다시 읽으면 안다.
        return Problem("execution_unknown"), None, False
    return None, current, False


def _check_request_id(request_id: str) -> None:
    if not REQUEST_ID.fullmatch(request_id):
        raise Problem("invalid_request", "request_id의 형식이 틀렸다")


async def _read_reason(request: Request) -> str:
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY_BYTES:
            raise Problem("invalid_request", "본문이 너무 크다")
    try:
        body = json.loads(bytes(raw))
    except (ValueError, RecursionError):
        raise Problem("invalid_request", "본문이 JSON이 아니다") from None
    if not isinstance(body, dict) or body.keys() != {"reason"}:
        raise Problem("invalid_request", "본문에는 reason 하나만 넣는다")
    reason = body["reason"]
    # 받은 글은 되돌려주지 않는다.
    if not isinstance(reason, str) or not is_new_reason(reason):
        raise Problem("invalid_request", REASON_RULE)
    return reason


async def _on_problem(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, Problem)
    return error.response()


async def _on_invalid(request: Request, error: Exception) -> JSONResponse:
    return Problem("invalid_request").response()


async def _on_http_error(request: Request, error: Exception) -> JSONResponse:
    """프레임워크가 만드는 오류. 없는 경로와 메서드가 여기로 온다."""
    assert isinstance(error, HTTPException)
    if error.status_code == 404:
        return Problem("not_found").response()
    if error.status_code == 405:
        return Problem("method_not_allowed").response(error.headers)
    if error.status_code < 500:
        return Problem("invalid_request").response()
    return Problem("internal_error").response()


async def _on_crash(request: Request, error: Exception) -> JSONResponse:
    # 응답을 보낸 뒤 프레임워크가 예외를 다시 올리고, uvicorn이 남긴 로그에 종류와 위치가 남는다.
    return Problem("internal_error").response()
