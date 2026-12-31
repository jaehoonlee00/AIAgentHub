"""원장에서 읽은 자료와 건마다의 계산. 표의 모양은 contracts/db/ledger.sql에 있다.

지표의 식은 여기에 없다. 컨텍스트 패키지에 있고 metrics.py가 그것으로 계산한다.
"""

from collections.abc import Collection, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date
from typing import Any, LiteralString

from psycopg import AsyncConnection, IsolationLevel
from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool

from expense_ledger.config import Settings
from expense_ledger.credentials import Connections, Role, VaultConnections

READER = Role("database/static-creds/ledger-reader", "ledger_reader")
MAX_CONNECTIONS = 10


@dataclass(frozen=True)
class Trip:
    trip_id: str
    trip_name: str
    committed: int


@dataclass(frozen=True)
class Expense:
    expense_id: str
    trip_id: str
    spent_on: date
    category: str
    amount: int
    nights: int | None


@dataclass(frozen=True)
class Policy:
    policy_id: str
    category: str
    unit_limit: int
    description: str


@dataclass(frozen=True)
class Budget:
    """부서, 비목, 분기 하나의 예산과 거기에 딸린 자료."""

    # 처음 배정한 값이다. 전용을 더하고 빼지 않았다. 도구의 결과에 싣지 않는다.
    # 지금의 값은 read_cells가 budget_allocated로 읽는다.
    allocated: int
    trips: list[Trip]
    expenses: list[Expense]
    policies: list[Policy]


type Cell = tuple[str, str, str]  # 부서, 비목, 분기

_IN_SCOPE: LiteralString = (
    " WHERE department = ANY(%s) AND expense_item = ANY(%s) AND quarter = ANY(%s)"
)
_PER_CELL: LiteralString = " GROUP BY department, expense_item, quarter"
_CELLS: LiteralString = "SELECT department, expense_item, quarter FROM ledger.budgets" + _IN_SCOPE
# contracts/context/bindings.json의 sources마다 읽는 문장. 칸마다 값 하나를 낸다.
# 패키지는 이름만 고른다. 패키지의 글도 모델이 보낸 글도 문장에 이어 붙지 않는다.
# 부서, 비목, 분기는 값으로만 넘긴다.
SOURCE_SQL: dict[str, LiteralString] = {
    # 처음 배정한 값(allocated)에 그 칸이 받은 전용의 합을 더하고 보낸 전용의 합을 뺀다.
    # 실행된 전용만 ledger.transfers에 있다. 기다리는 신청은 들어가지 않는다.
    "budget_allocated": (
        "SELECT department, expense_item, quarter, allocated"
        " + coalesce((SELECT sum(t.amount) FROM ledger.transfers t"
        " WHERE (t.to_department, t.expense_item, t.quarter)"
        " = (b.department, b.expense_item, b.quarter)), 0)"
        " - coalesce((SELECT sum(t.amount) FROM ledger.transfers t"
        " WHERE (t.from_department, t.expense_item, t.quarter)"
        " = (b.department, b.expense_item, b.quarter)), 0)"
        " FROM ledger.budgets b" + _IN_SCOPE
    ),
    "expense_amount": (
        "SELECT department, expense_item, quarter, sum(amount)"
        " FROM ledger.expenses JOIN ledger.trips USING (trip_id)" + _IN_SCOPE + _PER_CELL
    ),
    "trip_committed": (
        "SELECT department, expense_item, quarter, sum(committed) FROM ledger.trips"
        + _IN_SCOPE
        + _PER_CELL
    ),
}


async def _configure(conn: AsyncConnection) -> None:
    # 조회 넷이 같은 시점의 자료를 보게 한다.
    await conn.set_isolation_level(IsolationLevel.REPEATABLE_READ)
    await conn.set_read_only(True)


def connections(settings: Settings) -> AbstractAsyncContextManager[Connections]:
    """읽기 역할의 접속을 빌려주는 것. 자격증명이 오는 곳은 설정이 정한다."""
    if settings.vault is not None:
        return VaultConnections(settings.vault, READER, _configure, MAX_CONNECTIONS)
    assert settings.database_url is not None
    return open_pool(settings.database_url.get_secret_value())


def open_pool(database_url: str) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        database_url,
        kwargs={"connect_timeout": 5},
        min_size=1,
        max_size=MAX_CONNECTIONS,
        timeout=5,
        configure=_configure,
        check=AsyncConnectionPool.check_connection,  # DB를 다시 띄워도 이어서 돈다
        open=False,
    )


async def read_budget(
    pool: Connections, department: str, expense_item: str, quarter: str
) -> Budget | None:
    key = (department, expense_item, quarter)
    async with pool.connection() as conn:
        cursor = await conn.execute(
            "SELECT allocated FROM ledger.budgets"
            " WHERE department = %s AND expense_item = %s AND quarter = %s",
            key,
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        trips = await conn.cursor(row_factory=class_row(Trip)).execute(
            "SELECT trip_id, trip_name, committed FROM ledger.trips"
            " WHERE department = %s AND expense_item = %s AND quarter = %s",
            key,
        )
        expenses = await conn.cursor(row_factory=class_row(Expense)).execute(
            "SELECT expense_id, trip_id, spent_on, category, amount, nights"
            " FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
            " WHERE department = %s AND expense_item = %s AND quarter = %s",
            key,
        )
        policies = await conn.cursor(row_factory=class_row(Policy)).execute(
            "SELECT policy_id, category, unit_limit, description FROM ledger.policies"
            " WHERE expense_item = %s",
            (expense_item,),
        )
        return Budget(
            allocated=row[0],
            trips=await trips.fetchall(),
            # 순서는 DB의 정렬 규칙에 기대지 않고 여기서 정한다.
            expenses=sorted(await expenses.fetchall(), key=lambda e: (e.spent_on, e.expense_id)),
            policies=sorted(await policies.fetchall(), key=lambda p: p.policy_id),
        )


async def read_cells(
    pool: Connections,
    departments: Sequence[str],
    expense_items: Sequence[str],
    quarters: Sequence[str],
    sources: Collection[str],
) -> dict[Cell, dict[str, int]]:
    """범위 안에서 예산이 있는 칸마다 자료(sources)의 값을 읽는다.

    예산이 없는 칸은 결과에 없다. 0원이 아니다. 예산은 있고 그 자료의 줄이 없으면 0이다.
    문장 여럿이 한 트랜잭션(REPEATABLE READ)에서 돌아 같은 시점의 자료를 본다.
    """
    async with pool.connection() as conn:
        return await read_cells_on(conn, departments, expense_items, quarters, sources)


async def read_cells_on(
    conn: AsyncConnection,
    departments: Sequence[str],
    expense_items: Sequence[str],
    quarters: Sequence[str],
    sources: Collection[str],
) -> dict[Cell, dict[str, int]]:
    """read_cells를 받은 접속에서 한다. 같은 시점을 보게 하는 것은 부른 쪽의 트랜잭션이다."""
    scope = (list(departments), list(expense_items), list(quarters))
    cursor = await conn.execute(_CELLS, scope)
    cells: dict[Cell, dict[str, int]] = {
        (row[0], row[1], row[2]): dict.fromkeys(sources, 0) for row in await cursor.fetchall()
    }
    if not cells:
        return cells
    for source in sorted(sources):
        cursor = await conn.execute(SOURCE_SQL[source], scope)
        for department, expense_item, quarter, value in await cursor.fetchall():
            # sum()은 numeric이다. 금액은 원 단위 정수라 잃는 것이 없다.
            # 출장은 예산이 있는 칸에만 딸리고(외래 키) 같은 시점을 읽으므로 칸은 위에 있다.
            cells[department, expense_item, quarter][source] = int(value)
    return cells


def expense_list(budget: Budget) -> dict[str, Any]:
    names = {trip.trip_id: trip.trip_name for trip in budget.trips}
    totals: dict[str, int] = {}
    for expense in budget.expenses:
        totals[expense.trip_id] = totals.get(expense.trip_id, 0) + expense.amount
    return {
        "total": sum(totals.values()),
        "trips": [
            {"trip_id": trip_id, "trip_name": names[trip_id], "total": total}
            for trip_id, total in sorted(totals.items(), key=lambda item: (-item[1], item[0]))
        ],
        "expenses": [
            {
                "expense_id": expense.expense_id,
                "trip_id": expense.trip_id,
                "spent_on": expense.spent_on.isoformat(),
                "category": expense.category,
                "amount": expense.amount,
                "nights": expense.nights,
            }
            for expense in budget.expenses
        ],
    }


def policy_check(budget: Budget) -> dict[str, Any]:
    names = {trip.trip_id: trip.trip_name for trip in budget.trips}
    checked: set[str] = set()
    violations = []
    for expense in budget.expenses:
        for policy in budget.policies:
            if expense.category != policy.category or expense.nights is None:
                continue
            checked.add(expense.expense_id)
            excess = expense.amount - policy.unit_limit * expense.nights
            if excess <= 0:
                continue
            violations.append(
                {
                    "expense_id": expense.expense_id,
                    "trip_id": expense.trip_id,
                    "trip_name": names[expense.trip_id],
                    "policy_id": policy.policy_id,
                    "nights": expense.nights,
                    "amount": expense.amount,
                    "unit_amount": -(-expense.amount // expense.nights),  # 올림
                    "unit_limit": policy.unit_limit,
                    "excess_amount": excess,
                }
            )
    return {
        "checked_count": len(checked),
        "policies": [
            {"policy_id": policy.policy_id, "description": policy.description}
            for policy in budget.policies
        ],
        "violations": violations,
    }
