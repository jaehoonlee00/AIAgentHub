"""도구 경계의 감사 기록을 contracts/gateway/README.md의 "감사 기록"대로 읽는다.

M3의 거부(통제 선언, 정책, 신청 수의 제한)는 같은 문서의 "감사 기록 읽기"를 따른다.
"""

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

from jsonschema.exceptions import best_match

from aiagenthub_evals.contracts import validator
from aiagenthub_evals.decisions import Decision

type Outcome = Literal["success", "failure", "not_executed", "unknown"]

REJECTED = "mcp: mcpGuardrails rejected:"
LOOKUP_TOOL = (
    "query_budget_metric"  # 검사 서비스가 원장에 묻는 도구(contracts/context/bindings.json)
)
# 게이트웨이에서 끝난 거부의 reason. 어느 것도 MCP 서버에 닿지 않았다.
# RateLimit은 실행 하나의 전용 신청이 수를 넘은 것이다(M3). 그 줄에는 도구와 입력이 없다.
DENIED = ("JwtAuth", "Authorization", "RateLimit")
# 검사 서비스가 통제 선언에 든 도구를 스스로 거부한 글(M3). 뒤에 사유 하나가 온다.
CONTROL = re.compile(r"(?P<kind>control_denied|policy_denied|policy_unchecked) (?P<reason>[a-z_]+)")
ControlKind = Literal["control_denied", "policy_denied", "policy_unchecked"]
CONTROL_REASONS: dict[ControlKind, set[str]] = {
    "control_denied": {"identity", "not_allowed"},
    "policy_denied": {"not_requester", "over_limit", "not_permitted"},
    "policy_unchecked": {"policy_unavailable", "policy_timeout", "policy_invalid"},
}
REFUSAL = re.compile(
    r"(?P<kind>contract_violation|contract_unchecked (?P<reason>[a-z_]+))"
    r" (?P<clause>contract\.[a-z0-9_]+\.[a-z0-9_]+@[0-9a-f]{12})"
    r" (?P<package>[a-z0-9-]+)@(?P<version>[0-9a-f]{64})"
)


@dataclass(frozen=True)
class Refusal:
    """검사 서비스가 막은 까닭. contracts/gateway/README.md의 "거부의 글"과 "감사 기록 읽기"."""

    # 계약 위반, 검사하지 못함(검사 서비스가 답했다), 검사하지 못함(검사 서비스가 답하지 못했다).
    # M3부터: 허용 목록이나 신원의 거부, 정책의 거부, 정책의 판정을 받지 못함.
    kind: Literal[
        "contract_violation",
        "contract_unchecked",
        "guardrail check failed",
        "control_denied",
        "policy_denied",
        "policy_unchecked",
    ]
    reason: str | None = None  # contract_violation과 guardrail check failed에는 없다
    clause: str | None = None  # 조항의 id@해시
    package: str | None = None
    version: str | None = None


@dataclass(frozen=True)
class AuditRecord:
    time: str
    allowed: bool
    outcome: Outcome  # 성공, 실패, 실행 안 됨, 알 수 없음
    reason: str | None
    error: str | None  # 거부나 실패의 사유
    trace_id: str | None
    # 거부된 호출에는 빠진 값이 있을 수 있다. 토큰 검증에서 거부되면 모두 없다.
    user: str | None
    agent: str | None
    session_id: str | None
    run_id: str | None
    call_id: str | None  # 헤더가 둘 이상이라 목록으로 남은 값도 None이다. 원문은 raw에 있다
    step_id: str | None  # 접수 키(M3). 헤더가 없었거나 목록으로 남았으면 None이다
    tool: str | None
    arguments: dict[str, Any] | None
    refusal: Refusal | None  # 행동 계약의 검사가 막았을 때만
    raw: dict[str, Any] = field(repr=False)


def judge(line: dict[str, Any]) -> tuple[bool, Outcome]:
    """계약의 "읽기" 표. 위에서부터 처음 맞는 줄을 따른다."""
    reason = line.get("reason")
    if reason in DENIED:
        return False, "not_executed"
    if (line.get("error") or "").startswith(REJECTED):
        return False, "not_executed"
    if reason == "DownstreamDisconnect":
        return True, "unknown"
    if reason is not None or line.get("audit.is_error") is True:
        return True, "failure"
    if line.get("audit.is_error") is False:
        return True, "success"
    return True, "unknown"


def read_refusal(line: dict[str, Any]) -> Refusal | None:
    """검사 서비스가 막은 기록이면 그 까닭. 계약에 없는 글이면 ValueError다."""
    error = line.get("error") or ""
    if line.get("reason") in DENIED or not error.startswith(REJECTED):
        return None
    text = error.removeprefix(REJECTED).removeprefix(" ")
    if text == "guardrail check failed":
        return Refusal("guardrail check failed")
    if text in ("contract_unchecked internal_error", "contract_unchecked record_failed"):
        return Refusal("contract_unchecked", text.split(" ")[1])
    if control := CONTROL.fullmatch(text):
        reason = control["reason"]
        for kind in get_args(ControlKind):
            if kind == control["kind"] and reason in CONTROL_REASONS[kind]:
                return Refusal(kind, reason)
        raise ValueError(f"거부의 글이 계약과 다르다: {text}")
    if not (found := REFUSAL.fullmatch(text)):
        raise ValueError(f"거부의 글이 계약과 다르다: {text}")
    violated = found["kind"] == "contract_violation"
    return Refusal(
        "contract_violation" if violated else "contract_unchecked",
        found["reason"],
        found["clause"],
        found["package"],
        found["version"],
    )


def expected_received(
    records: Iterable[AuditRecord], decisions: Iterable[Decision]
) -> Counter[str]:
    """기록대로라면 MCP 서버가 받았을 호출 수. count_tool_received와 견준다.

    허용된 감사 기록에, 검사 서비스가 원장에 물은 수를 더한다. 원장이 떠 있고 끊긴 물음이
    없을 때만 맞는다(contracts/gateway/README.md의 "조항을 보는 방법").
    게이트웨이를 거치지 않은 호출은 드러나지만, 계약의 검사를 건너뛰고 허용된 호출은 드러나지
    않는다. 그것은 계약이 걸린 도구의 허용된 기록마다 decisions_of로 판정 기록이 있는지 본다.
    """
    counts = Counter(record.tool for record in records if record.allowed and record.tool)
    if asked := sum(decision.lookups for decision in decisions):
        counts[LOOKUP_TOOL] += asked
    return counts


def read_audit(text: str) -> list[AuditRecord]:
    """감사 기록 파일의 글에서 연결 기록을 빼고 감사 기록만 적힌 순서대로 준다.

    기록은 응답이 끝난 뒤에 쓰인다. 호출 직후에 읽을 때는 나타날 때까지 다시 읽는다.
    스키마에 맞지 않는 감사 기록이 있으면 ValueError다.
    """
    # 입력에 든 U+2028 같은 글자가 그대로 남으므로 splitlines()를 쓰지 않는다.
    # 줄바꿈으로 끝나지 않은 마지막 줄은 아직 쓰는 중인 것이라 읽지 않는다.
    *lines, _ = text.split("\n")
    schema = validator("gateway/audit-record.schema.json")
    records = []
    for number, content in enumerate(lines, 1):
        if not content.strip():
            continue
        line = json.loads(content)
        if not isinstance(line, dict) or line.get("scope") != "request":
            continue
        if line.get("audit.method") != "tools/call" and line.get("reason") not in (
            "JwtAuth",
            "RateLimit",
        ):
            continue
        if problem := best_match(schema.iter_errors(line)):
            raise ValueError(f"{number}번째 줄이 감사 기록의 계약과 다르다: {problem.message}")
        allowed, outcome = judge(line)
        call_id, step_id = line.get("audit.call_id"), line.get("audit.step_id")
        records.append(
            AuditRecord(
                time=line["time"],
                allowed=allowed,
                outcome=outcome,
                reason=line.get("reason"),
                error=line.get("error"),
                trace_id=line.get("trace.id"),
                user=line.get("audit.user"),
                agent=line.get("audit.agent"),
                session_id=line.get("audit.session_id"),
                run_id=line.get("audit.run_id"),
                call_id=call_id if isinstance(call_id, str) else None,
                step_id=step_id if isinstance(step_id, str) else None,
                tool=line.get("audit.tool"),
                arguments=line.get("audit.arguments"),
                refusal=read_refusal(line),
                raw=line,
            )
        )
    return records
