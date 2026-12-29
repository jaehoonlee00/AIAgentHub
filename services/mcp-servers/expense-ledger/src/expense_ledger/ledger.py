"""원장에서 읽은 자료와 금액 계산. 표의 모양은 contracts/db/ledger.sql에 있다."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from psycopg import AsyncConnection, IsolationLevel
from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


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

    allocated: int
    trips: list[Trip]
    expenses: list[Expense]
    policies: list[Policy]


async def _configure(conn: AsyncConnection) -> None:
    # 조회 넷이 같은 시점의 자료를 보게 한다.
    await conn.set_isolation_level(IsolationLevel.REPEATABLE_READ)
    await conn.set_read_only(True)


def open_pool(database_url: str) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        database_url,
        kwargs={"connect_timeout": 5},
        min_size=1,
        max_size=10,
        timeout=5,
        configure=_configure,
        check=AsyncConnectionPool.check_connection,  # DB를 다시 띄워도 이어서 돈다
        open=False,
    )


async def read_budget(
    pool: AsyncConnectionPool, department: str, expense_item: str, quarter: str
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


def budget_status(budget: Budget) -> dict[str, Any]:
    spent = sum(expense.amount for expense in budget.expenses)
    committed = sum(trip.committed for trip in budget.trips)
    return {
        "allocated": budget.allocated,
        "spent": spent,
        "committed": committed,
        "available": budget.allocated - spent - committed,
        "overspent": max(spent - budget.allocated, 0),
    }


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
