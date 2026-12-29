"""행동 계약의 판정 기록을 contracts/gateway/contract-decision.schema.json대로 읽는다."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from jsonschema.exceptions import best_match

from aiagenthub_evals.contracts import validator


@dataclass(frozen=True)
class Clause:
    ref: str  # 조항의 id@해시
    result: Literal["pass", "violated", "unchecked"]
    reason: str | None

    @property
    def id(self) -> str:
        return self.ref.split("@")[0]


@dataclass(frozen=True)
class Decision:
    time: str
    call_id: str  # 감사 기록의 call_id와 같다
    tool: str
    user: str
    agent: str
    session_id: str
    run_id: str
    outcome: Literal["pass", "violation", "unchecked"]
    reason: str | None  # internal_error일 때만
    package: str
    version: str
    clauses: tuple[Clause, ...]  # 본 순서. pass가 아닌 것이 나오면 거기서 끝난다
    lookups: int  # 원장에 조회를 시작한 횟수
    raw: dict[str, Any] = field(repr=False)


def read_decisions(text: str) -> list[Decision]:
    """판정 기록 파일의 글을 적힌 순서대로 읽는다. 스키마에 맞지 않는 줄이 있으면 ValueError다.

    검사 서비스는 답하기 전에 쓰므로, 호출이 끝난 뒤에 읽으면 그 호출의 기록이 있다.
    """
    *lines, _ = text.split("\n")
    schema = validator("gateway/contract-decision.schema.json")
    decisions = []
    for number, content in enumerate(lines, 1):
        line = json.loads(content)
        if problem := best_match(schema.iter_errors(line)):
            raise ValueError(f"{number}번째 줄이 판정 기록의 계약과 다르다: {problem.message}")
        clauses = tuple(
            Clause(item["ref"], item["result"], item.get("reason")) for item in line["clauses"]
        )
        rest = {key: value for key, value in line.items() if key not in ("clauses", "reason")}
        decisions.append(Decision(**rest, reason=line.get("reason"), clauses=clauses, raw=line))
    return decisions


def decisions_of(call_id: str | None, decisions: Iterable[Decision]) -> list[Decision]:
    """감사 기록의 call_id로 이어지는 판정 기록.

    조항까지 가지 않은 호출에는 없다. 부른 쪽이 같은 call_id를 다시 쓰면 여럿이다.
    """
    return [decision for decision in decisions if decision.call_id == call_id]
