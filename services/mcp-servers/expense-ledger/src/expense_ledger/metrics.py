"""패키지의 정의로 이름을 풀고 패키지의 식으로 계산한다(contracts/tools/README.md).

여기에는 DB가 없다. 원장에서 읽은 칸마다의 값을 받아 결과를 만든다.
지표의 식, 부서, 본부, 비목군의 이름은 패키지에만 있고 이 코드에 없다.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aiagenthub_context import MetricMatch, Package

from expense_ledger.context import TOOL_OUTPUTS
from expense_ledger.ledger import Cell

UNDEFINED = "정의에 없는 이름이 있어 조회하지 않았다. 비슷한 이름으로 대신 풀지 않았다."
NOT_FOUND = "이름은 모두 정의에 있지만 그 범위에 예산이 한 칸도 없다. 0원이라는 뜻이 아니다."
NOT_COMPUTABLE = "0으로 나누게 되어 값을 낼 수 없다. 0이라는 뜻이 아니다."

# group_by의 값과 칸(부서, 비목, 분기)에서의 자리
_AXES = {"department": 0, "expense_item": 1, "quarter": 2}


class NotComputableError(Exception):
    """0으로 나누게 된다. 값이 없다."""


@dataclass(frozen=True)
class Query:
    """이름을 다 푼 조회. 여기의 부서, 비목은 패키지의 값이고 모델이 보낸 글이 아니다."""

    metric: MetricMatch
    departments: tuple[str, ...]
    expense_items: tuple[str, ...]
    quarters: tuple[str, ...]
    group_by: str | None
    refs: tuple[str, ...]  # 쓴 정의의 id


def context_of(package: Package) -> dict[str, str]:
    return {"package": package.id, "version": package.version}


def sources_of(package: Package, metric: str) -> dict[str, str]:
    """지표를 계산하는 데 드는 기초 지표의 키마다 원장에서 읽을 자료의 이름."""
    return {key: package.metric(key)["source"] for key in package.base_metrics(metric)}


def resolve(package: Package, arguments: Mapping[str, Any]) -> Query | dict[str, Any]:
    """입력의 이름을 정의로 푼다. 정의에 없는 이름이 있으면 undefined의 결과를 돌려준다.

    arguments는 도구의 inputSchema를 지난 것이다.
    """
    metric = package.resolve_metric(arguments["metric"])
    organization = package.resolve_organization(arguments["organization"])
    expense_scope = package.resolve_expense_scope(arguments["expense_scope"])
    period = package.resolve_period(arguments.get("period"))
    if metric is None or organization is None or expense_scope is None or period is None:
        resolved = {
            "metric": metric,
            "organization": organization,
            "expense_scope": expense_scope,
            "period": period,
        }
        return {
            "status": "undefined",
            "message": UNDEFINED,
            "undefined": [
                {"kind": kind, "name": arguments[kind]}
                for kind, match in resolved.items()
                if match is None
            ],
            "context": context_of(package),
        }
    # JSON Schema의 integer는 2026.0도 받는다. 글에 넣기 전에 정수로 바꾼다.
    year = int(arguments["year"])
    bases = [f"metric.{key}" for key in package.base_metrics(metric.metric)]
    used = [metric.ref, *bases, metric.via, organization.ref, expense_scope.ref, period.ref]
    return Query(
        metric=metric,
        departments=organization.values,
        expense_items=expense_scope.values,
        quarters=tuple(f"{year}-Q{quarter}" for quarter in period.quarters),
        group_by=arguments.get("group_by"),
        refs=tuple(dict.fromkeys(ref for ref in used if ref is not None)),
    )


def answer(
    package: Package, query: Query, cells: Mapping[Cell, Mapping[str, int]]
) -> dict[str, Any]:
    """조회의 결과. cells는 예산이 있는 칸마다 자료의 이름과 값이다(ledger.read_cells)."""
    key = query.metric.metric
    metric = {
        "ref": query.metric.ref,
        "label": package.metric(key)["label"],
        "unit": package.metric_unit(key),
    }
    if query.metric.via is not None:
        metric["via"] = query.metric.via
    wanted: list[Cell] = [
        (department, expense_item, quarter)
        for department in query.departments
        for expense_item in query.expense_items
        for quarter in query.quarters
    ]
    found = [cell for cell in wanted if cell in cells]
    common = {
        "metric": metric,
        "scope": {
            "departments": list(query.departments),
            "expense_items": list(query.expense_items),
            "quarters": list(query.quarters),
            # 예산이 없는 칸은 0원으로 더하지 않고 뺀다.
            "missing": [
                dict(zip(_AXES, cell, strict=True)) for cell in wanted if cell not in cells
            ],
        },
        "definitions": [package.stamp(ref) for ref in query.refs],
        "context": context_of(package),
    }
    if not found:
        return {"status": "not_found", "message": NOT_FOUND, **common}
    sources = sources_of(package, key)
    base = _totals(sources, [cells[cell] for cell in found])
    value = package.compute(key, base)
    if value is None:
        return {"status": "not_computable", "message": NOT_COMPUTABLE, "base": base, **common}
    result = {"status": "ok", "value": value.as_number(), "base": base, **common}
    if query.group_by is not None:
        result["breakdown"] = {"by": query.group_by, "rows": _rows(package, query, cells, found)}
    return result


def _totals(sources: Mapping[str, str], cells: list[Mapping[str, int]]) -> dict[str, int]:
    """기초 지표의 키마다 그 칸들의 합계. 계산은 이 합계로 한다."""
    return {key: sum(cell[source] for cell in cells) for key, source in sources.items()}


def _rows(
    package: Package, query: Query, cells: Mapping[Cell, Mapping[str, int]], found: list[Cell]
) -> list[dict[str, Any]]:
    """나눠 본 줄. 줄마다 그 줄의 합계로 다시 계산한다. 줄의 값을 평균하지 않는다."""
    assert query.group_by is not None
    axis = _AXES[query.group_by]
    if query.group_by == "quarter":
        keys = sorted(query.quarters)
    else:
        # 패키지의 values에 적힌 순서
        scope = query.departments if axis == 0 else query.expense_items
        keys = [value for value in package.dimension_values(query.group_by) if value in scope]
    sources = sources_of(package, query.metric.metric)
    rows = []
    for key in keys:
        own = [cells[cell] for cell in found if cell[axis] == key]
        if not own:
            continue  # 예산이 한 칸도 없는 값은 줄이 없다
        base = _totals(sources, own)
        row: dict[str, Any] = {"key": key}
        value = package.compute(query.metric.metric, base)
        if value is not None:
            row["value"] = value.as_number()
        rows.append({**row, "base": base})
    return rows


def status_sources(package: Package) -> frozenset[str]:
    """get_budget_status가 원장에서 읽을 자료의 이름."""
    return frozenset(
        source
        for metric in TOOL_OUTPUTS["get_budget_status"].values()
        for source in sources_of(package, metric).values()
    )


def budget_status(package: Package, cell: Mapping[str, int]) -> dict[str, Any]:
    """칸 하나의 예산 현황. 항목마다 bindings.json이 가리키는 지표의 식으로 계산한다."""
    content: dict[str, Any] = {}
    used: list[str] = []
    for item, metric in TOOL_OUTPUTS["get_budget_status"].items():
        sources = sources_of(package, metric)
        value = package.compute(metric, _totals(sources, [cell]))
        if value is None:
            raise NotComputableError
        content[item] = value.as_number()
        used += [f"metric.{metric}", *(f"metric.{key}" for key in sources)]
    content["definitions"] = [package.stamp(ref) for ref in dict.fromkeys(used)]
    content["context"] = context_of(package)
    return content
