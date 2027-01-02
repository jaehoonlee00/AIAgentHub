"""정책에 묻는다(contracts/policy/README.md의 "묻는 방법").

allow가 글자 그대로 true이고 답이 형식에 맞을 때만 허용이다. 받지 못한 판정은 모두 거부다.
누가 결정해도 되는지는 이 코드가 아니라 정책이 정한다. 사용자, 부서, 한도의 값은 여기에 없다.
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx2  # 검사 서비스와 같은 HTTP 클라이언트. 버전은 pyproject.toml에 고정한다

from .identity import Person

logger = logging.getLogger("aiagenthub_approvals.policy")

# 묻고 답을 받기까지. 다시 묻지 않는다(contracts/common.md의 "M3에서 더하는 것"의 시간 제한).
TIMEOUT_SECONDS = 1.0
MAX_DEPARTMENTS = 32  # 실행 서비스가 한 번에 받는 보내는 부서의 수

Rule = Literal["decide", "list", "view"]
_VERSION = re.compile(r"[0-9a-f]{64}")
_KEYS = {"allow", "reason", "departments", "data_version", "identity_source"}
# 판정에 쓴 자료가 역할과 부서를 어디서 읽었는가. TOKEN이면 물음에 실린 값이다.
TOKEN = "token"
IDENTITY_SOURCES = {"policy_data", TOKEN}
# 물음마다 나올 수 있는 거부의 사유. 다른 물음의 사유가 오면 판정을 받지 못한 것으로 본다.
_DENIALS = {
    "decide": {"not_budget_owner", "self_approval", "not_permitted"},
    "list": {"not_budget_owner", "not_permitted"},
    "view": {"not_related", "not_permitted"},
}


@dataclass(frozen=True)
class Verdict:
    outcome: Literal["allow", "deny", "unchecked"]
    # deny면 정책의 사유, unchecked면 받지 못한 까닭이다
    # (policy_unavailable, policy_timeout, policy_invalid).
    reason: str | None = None
    data_version: str | None = None
    departments: tuple[str, ...] = ()  # list를 허용했을 때만
    # 판정에 쓴 자료의 identity_source. 견주는 데만 쓴다. 기록에는 넣지 않는다.
    identity_source: str | None = None

    def record(self) -> dict[str, str]:
        """승인 창구의 기록에 적는 모양(approval-record.schema.json의 policy)."""
        fields = {"outcome": self.outcome, "reason": self.reason, "data_version": self.data_version}
        return {key: value for key, value in fields.items() if value is not None}


def _unchecked(rule: Rule, reason: str, **extra: Any) -> Verdict:
    logger.warning("policy.unchecked", extra={"rule": rule, "reason": reason, **extra})
    return Verdict("unchecked", reason)


def read_result(rule: Rule, result: Any) -> Verdict | None:
    """OPA의 result를 읽는다(contracts/policy/result.schema.json). 형식에 맞지 않으면 None이다."""
    if not isinstance(result, dict) or not result.keys() <= _KEYS:
        return None
    allow, version = result.get("allow"), result.get("data_version")
    if type(allow) is not bool or not isinstance(version, str) or not _VERSION.fullmatch(version):
        return None
    source = result.get("identity_source")
    if not isinstance(source, str) or source not in IDENTITY_SOURCES:
        return None
    if not allow:
        reason = result.get("reason")
        if "departments" in result or not isinstance(reason, str) or reason not in _DENIALS[rule]:
            return None
        return Verdict("deny", reason, version, identity_source=source)
    if "reason" in result:
        return None
    if rule != "list":
        if "departments" in result:
            return None
        return Verdict("allow", None, version, identity_source=source)
    departments = result.get("departments")
    if not isinstance(departments, list) or not 1 <= len(departments) <= MAX_DEPARTMENTS:
        return None
    if not all(isinstance(name, str) and 1 <= len(name) <= 50 for name in departments):
        return None
    return Verdict("allow", None, version, tuple(departments), source)


class Policy:
    def __init__(self, http: httpx2.AsyncClient, base_url: str) -> None:
        self._http = http
        self._base = f"{base_url}/v1/data/aiagenthub/transfer"

    async def may_decide(
        self,
        person: Person,
        action: Literal["approve", "reject"],
        request_id: str,
        requested_by: str,
        transfer: dict[str, Any],
    ) -> Verdict:
        """승인이나 거절을 해도 되는가. request와 transfer는 저장된 신청에서 읽은 값이어야 한다."""
        stored = {"request_id": request_id, "requested_by": requested_by, "transfer": transfer}
        return await self._ask("decide", {"action": action, "request": stored}, person)

    async def may_list(self, person: Person) -> Verdict:
        """목록을 보아도 되는가. 허용이면 볼 수 있는 보내는 부서가 함께 온다."""
        return await self._ask("list", {}, person)

    async def may_view(self, person: Person, request: dict[str, str] | None) -> Verdict:
        """처리 기록을 보아도 되는가. request는 저장된 신청의 값이고, 없는 번호면 None이다.

        없는 번호는 언제나 거부다. 허용이 왔으면 판정이 틀린 것이고 받지 못한 것으로 본다.
        """
        verdict = await self._ask("view", {"request": request}, person)
        if request is None and verdict.outcome == "allow":
            return _unchecked("view", "policy_invalid")
        return verdict

    async def _ask(self, rule: Rule, question: dict[str, Any], person: Person) -> Verdict:
        # subject에는 인증에서 얻은 것만 넣는다. 단계 1에서 역할과 부서는 정책의 자료에 있다.
        body = {"input": {"rule": rule, "subject": person.subject(), **question}}
        try:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                response = await self._http.post(f"{self._base}/{rule}", json=body)
        except (TimeoutError, httpx2.TimeoutException):
            return _unchecked(rule, "policy_timeout")
        except Exception as error:  # 무엇이 나든 판정을 받지 못한 것이고 거부다
            return _unchecked(rule, "policy_unavailable", error_type=type(error).__name__)
        if response.status_code != 200:
            return _unchecked(rule, "policy_invalid", status_code=response.status_code)
        try:
            answer = response.json()
        except ValueError:
            return _unchecked(rule, "policy_invalid")
        # 정의되지 않은 경로에 OPA는 200과 빈 객체로 답한다. result가 없으면 판정이 아니다.
        verdict = read_result(rule, answer.get("result") if isinstance(answer, dict) else None)
        if verdict is None:
            return _unchecked(rule, "policy_invalid")
        # 로그인 신원으로 물었는데 다른 방식의 자료로 낸 판정이다. 허용이든 거부든 쓰지 않는다
        # (contracts/policy/README.md의 "자료의 방식을 확인하기"). 역할과 부서가 비었어도 견준다.
        if person.claims is not None and verdict.identity_source != TOKEN:
            return _unchecked(rule, "policy_invalid", detail="identity_source")
        return verdict
