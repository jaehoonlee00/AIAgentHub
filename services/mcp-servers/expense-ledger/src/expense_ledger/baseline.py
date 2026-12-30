"""전용의 행동 계약이 가리키는 기준 지표를 칸 하나에서 계산한다.

접수 도구가 신청 줄에 적을 값을 여기서 읽는다(contracts/tools/README.md의 3번).
실행하기 직전에 같은 값을 다시 보는 쪽도 같은 코드를 쓰게 서버와 따로 둔다.
어느 지표인지와 그 식은 패키지에만 있다. 이 값으로 통과와 거부를 가리지 않는다.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aiagenthub_context import Package
from psycopg import AsyncConnection

from expense_ledger import ledger

TRANSFER_TOOL = "request_budget_transfer"
_CHECK = "metric_at_least"
_AXES = ("department", "expense_item", "quarter")


class NoBaselineError(Exception):
    """계약에 기준 지표의 조항이 없거나, 그 칸에서 값을 원 단위 정수로 내지 못한다."""


class MissingCellError(NoBaselineError):
    """그 칸이 원장에 없다. 0원이 아니다."""


@dataclass(frozen=True)
class Baseline:
    """기준 지표의 키와, 칸의 세 축을 도구의 어느 입력에서 읽는지."""

    metric: str
    arguments: tuple[str, str, str]

    def cell(self, arguments: Mapping[str, Any]) -> ledger.Cell:
        department, expense_item, quarter = (arguments[name] for name in self.arguments)
        return department, expense_item, quarter


def of(package: Package, tool: str = TRANSFER_TOOL) -> Baseline | None:
    """그 도구의 계약에서 기준 지표의 조항 하나를 찾는다. 없거나 여럿이면 None이다."""
    found = package.contract_for_tool(tool)
    if found is None:
        return None
    clauses = [clause for clause in found[1]["clauses"] if clause["check"] == _CHECK]
    if len(clauses) != 1:
        return None
    [clause] = clauses
    cell = clause["cell"]
    return Baseline(clause["metric"], (cell[_AXES[0]], cell[_AXES[1]], cell[_AXES[2]]))


async def read(conn: AsyncConnection, package: Package, metric: str, cell: ledger.Cell) -> int:
    """받은 접속의 지금 트랜잭션에서 그 칸의 기준 지표를 계산한다.

    칸이 없으면 0원으로 보지 않는다. 없는 것이다.
    """
    sources = {key: package.metric(key)["source"] for key in package.base_metrics(metric)}
    department, expense_item, quarter = cell
    cells = await ledger.read_cells_on(
        conn, [department], [expense_item], [quarter], set(sources.values())
    )
    values = cells.get(cell)
    if values is None:
        raise MissingCellError
    computed = package.compute(metric, {key: values[source] for key, source in sources.items()})
    number = None if computed is None else computed.as_number()
    # 신청 줄의 열은 원 단위 정수다. 비율 같은 값은 적지 못한다.
    if type(number) is not int or package.metric_unit(metric) != "krw":
        raise NoBaselineError
    return number
