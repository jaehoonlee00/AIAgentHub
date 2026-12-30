"""계약의 조항을 본다. 규칙은 contracts/gateway/README.md의 "조항을 보는 방법"에 있다.

입력을 맞추지 않고 글자 그대로 견준다. 통과한 입력이 그대로 실행되므로
본 값과 실행되는 값이 같아야 한다.
"""

import math
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from aiagenthub_context import Package

from .lookup import LOOKUP_SECONDS, Cell, Lookup

# 판정 하나 전체. 넘기면 lookup_timeout이다.
DECISION_SECONDS = 5.0

MAX_NAME_LENGTH = 50
MAX_AMOUNT = 2**53 - 1
QUARTER = re.compile("^[0-9]{4}-Q[1-4]$")
VERSION = re.compile("^[0-9a-f]{64}$")
STATUSES = ("ok", "undefined", "not_found", "not_computable")

Result = Literal["pass", "violated", "unchecked"]
VIOLATIONS = frozenset(
    {"not_defined", "same_value", "below", "no_cell", "undefined_name", "invalid_argument"}
)


@dataclass(frozen=True)
class ClauseResult:
    ref: str  # 조항의 id@해시
    result: Result
    reason: str | None = None
    # metric_at_least를 보느라 원장에서 읽은 값. 판정의 근거다. 읽지 못했으면 없다(M3부터).
    observed: int | None = None

    def as_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {"ref": self.ref, "result": self.result}
        if self.reason is not None:
            record["reason"] = self.reason
        if self.observed is not None:
            record["observed"] = self.observed
        return record


@dataclass
class Progress:
    """판정 하나가 지금까지 본 것. 도중에 오류가 나도 물은 횟수는 남는다."""

    clauses: list[ClauseResult] = field(default_factory=list)
    lookups: int = 0
    lookup_error: str | None = None  # 묻지 못했을 때 예외의 종류. 로그에만 쓴다
    observed: int | None = None  # 지금 보는 조항이 원장에서 읽어 견준 값. 조항마다 비운다


def _name(arguments: Mapping[str, Any], key: str) -> str | None:
    """글자열이고 길이(코드 포인트의 수)가 1 이상 50 이하인 입력. 아니면 None이다."""
    value = arguments.get(key)
    if isinstance(value, str) and 1 <= len(value) <= MAX_NAME_LENGTH:
        return value
    return None


def _amount(arguments: Mapping[str, Any], key: str) -> int | None:
    """JSON의 수이고 정수 값이며 1 이상 2^53 - 1 이하인 입력. 아니면 None이다."""
    value = arguments.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        value = Decimal(value)
    if isinstance(value, Decimal):
        # 1000000.0과 1e6도 정수 값이다. 도구의 입력 스키마(type: integer)도 받는다.
        # 범위를 먼저 본다. 1e999999999 같은 수를 정수로 바꾸지 않는다.
        if (
            not value.is_finite()
            or not 1 <= value <= MAX_AMOUNT
            or value != value.to_integral_value()
        ):
            return None
        value = int(value)
    if isinstance(value, int) and 1 <= value <= MAX_AMOUNT:
        return value
    return None


def _reason(reason: str) -> tuple[Result, str]:
    return ("violated" if reason in VIOLATIONS else "unchecked"), reason


def read_reply(content: Any, cell: Cell, version: str, amount: int) -> str | None:
    """조회 결과를 "결과를 읽는 순서"의 ②~⑧로 읽는다. 통과면 None, 아니면 사유다."""
    # ② 판정에 쓰는 항목을 읽을 수 없다
    if not isinstance(content, dict):
        return "lookup_failed"
    context = content.get("context")
    found = context.get("version") if isinstance(context, dict) else None
    if not isinstance(found, str) or VERSION.fullmatch(found) is None:
        return "lookup_failed"
    status = content.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        return "lookup_failed"
    metric_ref: Any = None
    scope: Any = None
    if status in ("ok", "not_found"):
        metric = content.get("metric")
        metric_ref = metric.get("ref") if isinstance(metric, dict) else None
        scope = content.get("scope")
        if not isinstance(metric_ref, str) or not _is_scope(scope):
            return "lookup_failed"
        # 원 단위의 정수만 받는다. true와 100.0은 정수가 아니다.
        if status == "ok" and type(content.get("value")) is not int:
            return "lookup_failed"
    # ③ 판이 다르면 status가 무엇이든 견주지 않는다
    if found != version:
        return "version_mismatch"
    # ④ ⑤
    if status == "undefined":
        return "undefined_name"
    if status == "not_computable":
        return "lookup_failed"
    # ⑥ 조회가 이름을 다르게 풀었다. 물은 칸 하나의 값이 아니다
    if (
        metric_ref != f"metric.{cell.metric}"
        or scope["departments"] != [cell.department]
        or scope["expense_items"] != [cell.expense_item]
        or scope["quarters"] != [cell.quarter]
    ):
        return "lookup_failed"
    # ⑦ 칸이 없다. 0원으로 보지 않는다
    if status == "not_found" or scope["missing"]:
        return "no_cell"
    # ⑧
    if content["value"] < amount:
        return "below"
    return None


def _is_scope(scope: Any) -> bool:
    """scope의 키 넷이 모두 있고 목록인가. missing이 없는 결과를 빈 것으로 보지 않는다."""
    return isinstance(scope, dict) and all(
        isinstance(scope.get(key), list)
        for key in ("departments", "expense_items", "quarters", "missing")
    )


def _defined(
    package: Package, clause: Mapping[str, Any], arguments: Mapping[str, Any]
) -> str | None:
    value = _name(arguments, clause["argument"])
    if value is None:
        return "invalid_argument"
    # 묶음의 이름("출장비"), 끝에 공백을 붙인 이름, NFD로 적은 이름은 축의 값이 아니다.
    if value not in package.dimension_values(clause["dimension"]):
        return "not_defined"
    return None


def _distinct(clause: Mapping[str, Any], arguments: Mapping[str, Any]) -> str | None:
    first, second = (_name(arguments, key) for key in clause["arguments"])
    if first is None or second is None:
        return "invalid_argument"
    return "same_value" if first == second else None


async def _metric_at_least(
    package: Package,
    clause: Mapping[str, Any],
    arguments: Mapping[str, Any],
    lookup: Lookup,
    progress: Progress,
    deadline: float,
) -> str | None:
    cell = clause["cell"]
    department = _name(arguments, cell["department"])
    expense_item = _name(arguments, cell["expense_item"])
    quarter = arguments.get(cell["quarter"])
    amount = _amount(arguments, clause["at_least"])
    if (
        department is None
        or expense_item is None
        or not isinstance(quarter, str)
        or QUARTER.fullmatch(quarter) is None
        or amount is None
    ):
        return "invalid_argument"
    # 칸 하나만 본다. 앞선 defined 조항에 기대지 않고 스스로 다시 본다.
    if department not in package.dimension_values(
        "department"
    ) or expense_item not in package.dimension_values("expense_item"):
        return "not_defined"
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return "lookup_timeout"
    asked = Cell(clause["metric"], department, expense_item, quarter)
    progress.lookups += 1
    reply = await lookup(asked, min(LOOKUP_SECONDS, remaining))
    if reply.kind == "timeout":
        return "lookup_timeout"
    if reply.kind == "failed":
        progress.lookup_error = reply.error_type
        return "lookup_failed"
    reason = read_reply(reply.content, asked, package.version, amount)
    if reason is None or reason == "below":
        # 값을 금액과 견준 때(⑧)만 근거로 남긴다. 그 앞에서 멈춘 결과의 값은 읽은 것이 아니다.
        progress.observed = reply.content["value"]
    return reason


async def check_clause(
    package: Package,
    clause: Mapping[str, Any],
    arguments: Mapping[str, Any],
    lookup: Lookup,
    progress: Progress,
    deadline: float,
) -> str | None:
    """조항 하나를 본다. 통과면 None, 아니면 사유다."""
    check = clause["check"]
    if check == "defined":
        return _defined(package, clause, arguments)
    if check == "distinct":
        return _distinct(clause, arguments)
    if check == "metric_at_least":
        return await _metric_at_least(package, clause, arguments, lookup, progress, deadline)
    raise ValueError("모르는 종류의 조항이다")


async def evaluate(
    package: Package,
    contract_key: str,
    contract: Mapping[str, Any],
    arguments: Mapping[str, Any],
    lookup: Lookup,
    progress: Progress,
    deadline: float | None = None,
) -> None:
    """조항을 목록의 순서대로 보고 progress에 적는다. 처음 통과하지 못한 조항에서 멈춘다.

    deadline은 판정 하나 전체의 제한 시각이다. 정책에 먼저 물은 판정은 그때부터 잰 값을 준다.
    """
    if deadline is None:
        deadline = time.monotonic() + DECISION_SECONDS
    for clause in contract["clauses"]:
        ref = package.stamp(f"contract.{contract_key}.{clause['key']}")
        progress.observed = None
        reason = await check_clause(package, clause, arguments, lookup, progress, deadline)
        observed = progress.observed
        if reason is not None:
            progress.clauses.append(ClauseResult(ref, *_reason(reason), observed))
            return
        progress.clauses.append(ClauseResult(ref, "pass", observed=observed))
