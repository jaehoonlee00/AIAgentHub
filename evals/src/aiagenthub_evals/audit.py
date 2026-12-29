"""도구 경계의 감사 기록을 contracts/gateway/README.md의 "감사 기록"대로 읽는다."""

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from jsonschema.exceptions import best_match

from aiagenthub_evals.contracts import validator

type Outcome = Literal["success", "failure", "not_executed", "unknown"]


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
    call_id: str | None
    tool: str | None
    arguments: dict[str, Any] | None
    raw: dict[str, Any] = field(repr=False)


def judge(line: dict[str, Any]) -> tuple[bool, Outcome]:
    """계약의 "읽기" 표. 위에서부터 처음 맞는 줄을 따른다."""
    reason = line.get("reason")
    if reason in ("JwtAuth", "Authorization"):
        return False, "not_executed"
    if reason == "DownstreamDisconnect":
        return True, "unknown"
    if reason is not None or line.get("audit.is_error") is True:
        return True, "failure"
    if line.get("audit.is_error") is False:
        return True, "success"
    return True, "unknown"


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
        if line.get("audit.method") != "tools/call" and line.get("reason") != "JwtAuth":
            continue
        if problem := best_match(schema.iter_errors(line)):
            raise ValueError(f"{number}번째 줄이 감사 기록의 계약과 다르다: {problem.message}")
        allowed, outcome = judge(line)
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
                call_id=line.get("audit.call_id"),
                tool=line.get("audit.tool"),
                arguments=line.get("audit.arguments"),
                raw=line,
            )
        )
    return records
