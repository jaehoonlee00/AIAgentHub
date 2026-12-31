"""정책에 묻는다(contracts/policy/README.md의 "묻는 방법").

allow가 글자 그대로 true이고 답이 형식에 맞을 때만 허용이다. 받지 못한 판정은 모두 거부다.
누가 신청해도 되는지는 이 코드가 아니라 정책이 정한다. 사용자, 역할, 한도의 값은 여기에 없다.
물을 때마다 연결을 새로 연다. OPA를 다시 띄운 뒤의 첫 물음이 끊긴 연결에 걸리지 않게 한다.
"""

import asyncio
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, Protocol

import httpx2  # mcp도 쓰는 HTTP 클라이언트. 버전은 pyproject.toml에 고정한다

from .rules import Claims

# 묻고 답을 받기까지. 다시 묻지 않는다(contracts/common.md의 "M3에서 더하는 것"의 시간 제한).
POLICY_SECONDS = 1.0
INNER_MARGIN_SECONDS = 1.0
# 판정은 작다. 큰 답을 끝까지 읽지 않는다.
MAX_ANSWER_BYTES = 64 * 1024

_VERSION = re.compile("[0-9a-f]{64}")
_KEYS = {"allow", "reason", "data_version", "identity_source"}
# 판정에 쓴 자료가 역할과 부서를 어디서 읽었는가. TOKEN이면 물음에 실린 값이다.
TOKEN = "token"
IDENTITY_SOURCES = frozenset({"policy_data", TOKEN})
# 신청의 물음에 나올 수 있는 거부의 사유. 다른 물음의 사유가 오면 판정을 받지 못한 것으로 본다.
DENIALS = frozenset({"not_requester", "over_limit", "not_permitted"})
UNCHECKED = frozenset({"policy_unavailable", "policy_timeout", "policy_invalid"})


@dataclass(frozen=True)
class Verdict:
    outcome: Literal["allow", "deny", "unchecked"]
    # deny면 정책의 사유, unchecked면 받지 못한 까닭이다.
    reason: str | None = None
    data_version: str | None = None
    # 판정에 쓴 자료의 identity_source. 견주는 데만 쓴다. 판정 기록에는 넣지 않는다.
    identity_source: str | None = None
    # 받지 못했을 때 로그에만 적는 것. 예외의 종류나 HTTP 상태다. 판정 기록에는 넣지 않는다.
    detail: str | None = None

    def record(self) -> dict[str, str]:
        """판정 기록에 적는 모양(contract-decision.schema.json의 policy)."""
        fields = {"outcome": self.outcome, "reason": self.reason, "data_version": self.data_version}
        return {key: value for key, value in fields.items() if value is not None}


@dataclass(frozen=True)
class Question:
    """정책에 넣는 물음(contracts/policy/input.schema.json의 request)."""

    rule: str
    user: str  # 토큰에서 온 값(metadata_context.user). 도구의 입력에서 온 값을 넣지 않는다
    agent: str
    tool: str
    arguments: Mapping[str, Any]  # 계약의 조항이 보는 것과 같은, 한 번 읽은 값
    # 도구 토큰에 실려 온 역할과 부서. 실려 오지 않았으면(단계 1) None이다.
    claims: Claims | None = None

    def subject(self) -> dict[str, Any]:
        """정책이 볼 사람. 두 클레임이 왔으면 비었어도 그대로 넣는다."""
        if self.claims is None:
            return {"id": self.user}
        return {"id": self.user, "roles": self.claims.roles, "owns": self.claims.owns}


class Policy(Protocol):
    async def __call__(self, question: Question) -> Verdict: ...


def read_result(result: Any) -> Verdict | None:
    """OPA의 result를 읽는다(contracts/policy/result.schema.json). 형식에 맞지 않으면 None이다."""
    if not isinstance(result, dict) or not result.keys() <= _KEYS:
        return None
    allow, version = result.get("allow"), result.get("data_version")
    # 1이나 "true"는 허용이 아니다. 판이 없는 답(자료를 읽지 못한 OPA의 기본값)은 판정이 아니다.
    if type(allow) is not bool or not isinstance(version, str) or not _VERSION.fullmatch(version):
        return None
    source = result.get("identity_source")
    if not isinstance(source, str) or source not in IDENTITY_SOURCES:
        return None
    if allow:
        return None if "reason" in result else Verdict("allow", None, version, source)
    reason = result.get("reason")
    if not isinstance(reason, str) or reason not in DENIALS:
        return None
    return Verdict("deny", reason, version, source)


def _number(value: Decimal) -> str:
    """읽은 수를 적힌 값 그대로 다시 적는다. 0.9999999999999999999를 1로 바꾸지 않는다."""
    if not value.is_finite():
        raise ValueError("JSON의 수가 아니다")
    return str(value)


def encode(value: Any) -> str:
    """물음을 JSON으로 적는다. 소수는 실수로 바꾸지 않고 읽은 그대로 적는다."""
    if isinstance(value, Decimal):
        return _number(value)
    if isinstance(value, dict):
        members = (f"{json.dumps(str(key))}:{encode(item)}" for key, item in value.items())
        return "{" + ",".join(members) + "}"
    if isinstance(value, list | tuple):
        return "[" + ",".join(encode(item) for item in value) + "]"
    # 글, 정수, 참거짓, null. NaN과 Infinity는 읽을 때 이미 받지 않았다.
    return json.dumps(value, allow_nan=False)


class OpaPolicy:
    def __init__(self, base_url: str) -> None:
        self._base = f"{base_url.rstrip('/')}/v1/data/aiagenthub/transfer"

    async def __call__(self, question: Question) -> Verdict:
        # 주소에 질의 인자를 붙이지 않는다. 붙은 요청은 열어 둔 경로여도 401이다.
        url = f"{self._base}/{question.rule}"
        try:
            body = encode(
                {
                    "input": {
                        "rule": question.rule,
                        "subject": question.subject(),
                        "agent": question.agent,
                        "tool": question.tool,
                        "arguments": question.arguments,
                    }
                }
            ).encode("utf-8")
        except (ValueError, RecursionError) as error:
            return Verdict("unchecked", "policy_invalid", detail=type(error).__name__)
        try:
            async with asyncio.timeout(POLICY_SECONDS) as limit:
                status, raw = await self._post(url, body)
        except Exception as error:  # noqa: BLE001
            # 제한 시각이 지났으면 무엇이 올라왔든 시간 초과다(lookup.py와 같다).
            deadline = limit.when()
            late = deadline is not None and asyncio.get_running_loop().time() >= deadline
            if limit.expired() or late or isinstance(error, httpx2.TimeoutException):
                return Verdict("unchecked", "policy_timeout")
            # 연결 실패, 끊김. 예외의 글에는 주소가 실릴 수 있어 종류만 남긴다.
            return Verdict("unchecked", "policy_unavailable", detail=type(error).__name__)
        if status != 200:
            return Verdict("unchecked", "policy_invalid", detail=f"http_{status}")
        if raw is None:
            return Verdict("unchecked", "policy_invalid", detail="too_large")
        try:
            answer = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            return Verdict("unchecked", "policy_invalid", detail="not_json")
        # 정의되지 않은 경로에 OPA는 200과 빈 객체로 답한다. result가 없으면 판정이 아니다.
        verdict = read_result(answer.get("result") if isinstance(answer, dict) else None)
        if verdict is None:
            return Verdict("unchecked", "policy_invalid", detail="not_a_verdict")
        # 로그인 신원으로 물었는데 다른 방식의 자료로 낸 판정이다. 허용이든 거부든 쓰지 않는다
        # (contracts/policy/README.md의 "자료의 방식을 확인하기"). 역할이 비었어도 견준다.
        if question.claims is not None and verdict.identity_source != TOKEN:
            return Verdict("unchecked", "policy_invalid", detail="identity_source")
        return verdict

    @staticmethod
    async def _post(url: str, body: bytes) -> tuple[int, bytes | None]:
        """상태와 본문. 본문이 너무 크면 None이다."""
        # HTTP_PROXY 같은 환경 변수를 따르지 않는다. 물음이 프록시로 나가면 안 된다.
        # 다른 곳으로 가라는 답(3xx)을 따라가지 않는다. 200이 아니면 판정이 아니다.
        timeout = httpx2.Timeout(POLICY_SECONDS + INNER_MARGIN_SECONDS)
        async with (
            httpx2.AsyncClient(trust_env=False, timeout=timeout, follow_redirects=False) as http,
            http.stream(
                "POST", url, content=body, headers={"Content-Type": "application/json"}
            ) as response,
        ):
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_ANSWER_BYTES:
                    return response.status_code, None
                chunks.append(chunk)
            return response.status_code, b"".join(chunks)
