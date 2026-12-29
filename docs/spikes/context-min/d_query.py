# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""지점 D. context.yaml의 조회를 SQL 한 문장으로 만들어 원장의 읽기 전용 역할로 돌린다.

    uv run --no-sync python docs/spikes/context-min/d_query.py

PostgreSQL 18이 떠 있어야 한다(context-check.md의 "돌리는 법"). context_min 데이터베이스를 지우고 새로 만든다.
"""

import asyncio
import copy
import os
from typing import Any

import psycopg
from aiagenthub_db.prepare import prepare
from compiler import check_formula, load, query_sql, ref
from expense_ledger import ledger
from psycopg.rows import dict_row

ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:local-only@127.0.0.1:55432/postgres"
)
BASE = ADMIN_URL.rsplit("/", 1)[0].split("@")[1]
READER_URL = f"postgresql://ledger_reader:reader-only@{BASE}/context_min"
KEY = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
VIEW = """
CREATE VIEW semantic.budget_status AS
SELECT b.department, b.expense_item, b.quarter, b.allocated,
       coalesce(e.spent, 0) AS spent, coalesce(t.committed, 0) AS committed,
       b.allocated - coalesce(e.spent, 0) - coalesce(t.committed, 0) AS available_balance
FROM ledger.budgets b
LEFT JOIN (SELECT department, expense_item, quarter, sum(committed) AS committed
           FROM ledger.trips GROUP BY 1, 2, 3) t USING (department, expense_item, quarter)
LEFT JOIN (SELECT department, expense_item, quarter, sum(amount) AS spent
           FROM ledger.expenses JOIN ledger.trips USING (trip_id) GROUP BY 1, 2, 3) e
       USING (department, expense_item, quarter)
"""


def run(package: dict[str, Any], key: dict[str, str]) -> dict[str, Any]:
    with psycopg.connect(READER_URL, row_factory=dict_row) as conn:
        return conn.execute(query_sql(package, "budget_status"), key).fetchone() or {}


async def m1_status() -> dict[str, Any]:
    """M1의 MCP 서버가 파이썬으로 계산하는 값."""
    async with ledger.open_pool(READER_URL) as pool:
        budget = await ledger.read_budget(pool, **KEY)
    assert budget is not None
    return ledger.budget_status(budget)


def denied(url: str, statement: str) -> str:
    try:
        with psycopg.connect(url) as conn:
            conn.execute(statement)
    except psycopg.Error as error:
        return type(error).__name__
    raise AssertionError("막혀야 할 문장이 통과했다")


def main() -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS context_min WITH (FORCE)")
        admin.execute("CREATE DATABASE context_min")
    owner_url = ADMIN_URL.rsplit("/", 1)[0] + "/context_min"
    with psycopg.connect(owner_url) as owner:
        prepare(owner, {"runtime": "runtime-only", "ledger_reader": "reader-only"})

    package = load()
    print("[SQL]", query_sql(package, "budget_status"))
    now = run(package, KEY)
    m1 = asyncio.run(m1_status())
    assert now == {
        "allocated": m1["allocated"],
        "spent": m1["spent"],
        "committed": m1["committed"],
        "available_balance": m1["available"],
        "overspent": m1["overspent"],
    }, (now, m1)
    print("[통과] 조회 하나가 M1의 get_budget_status와 같은 값을 준다:", now)

    changed = copy.deepcopy(package)
    changed["terms"]["available_balance"]["formula"] = "allocated - spent"
    after = run(changed, KEY)
    assert after["available_balance"] == now["available_balance"] + now["committed"]
    assert ref(changed, "available_balance") != ref(package, "available_balance")
    assert ref(changed, "spent") == ref(package, "spent")
    print(
        "[통과] 정의(formula)만 바꾸면 값과 정의 참조가 함께 바뀐다:",
        f"{now['available_balance']} → {after['available_balance']},",
        f"{ref(package, 'available_balance')} → {ref(changed, 'available_balance')}",
    )

    missing = run(package, KEY | {"department": "없는팀"})
    assert missing["allocated"] is None and missing["available_balance"] is None
    print("[통과] 예산이 없는 조건은 편성이 NULL이라 찾지 못한 것과 0원이 구분된다:", missing)

    for formula in ("allocated; DROP TABLE ledger.budgets", "(SELECT 1)", "pg_sleep(10)"):
        try:
            check_formula(package, formula)
        except ValueError as error:
            print("[통과] formula 검사가 막는다:", error)
        else:
            raise AssertionError(formula)
    # measures의 SQL은 검사하지 않는다. 코드처럼 검토받는 글로 본다. 막는 것은 문장의 모양과 DB의 권한이다.
    changed = copy.deepcopy(package)
    changed["measures"]["spent"] = "DELETE FROM ledger.expenses RETURNING 1"
    try:
        run(changed, KEY)
    except psycopg.Error as error:
        print(
            "[통과] measures에 쓰기 문장을 넣으면 하위 조회 자리라 문법 오류다:",
            type(error).__name__,
        )
    else:
        raise AssertionError("쓰기가 통과했다")
    reason = denied(READER_URL, "DELETE FROM ledger.expenses")
    print("[통과] 읽기 전용 역할은 직접 보내도 쓰지 못한다:", reason)

    reason = denied(READER_URL, "CREATE VIEW ledger.v AS SELECT 1")
    print("[통과] 뷰로 두는 방법: 읽기 전용 역할은 뷰를 만들지 못한다:", reason)
    with psycopg.connect(owner_url) as owner:
        owner.execute("CREATE SCHEMA semantic")
        owner.execute(VIEW)
    reason = denied(READER_URL, "SELECT * FROM semantic.budget_status")
    print("[통과] 뷰로 두는 방법: 권한을 따로 주기 전에는 읽지 못한다:", reason)
    with psycopg.connect(owner_url) as owner:
        owner.execute("GRANT USAGE ON SCHEMA semantic TO ledger_reader")
        owner.execute("GRANT SELECT ON semantic.budget_status TO ledger_reader")
    with psycopg.connect(READER_URL, row_factory=dict_row) as conn:
        where = "department = %(department)s AND expense_item = %(expense_item)s"
        statement = f"SELECT * FROM semantic.budget_status WHERE {where} AND quarter = %(quarter)s"
        row = conn.execute(statement, KEY).fetchone()
    assert row is not None and row["available_balance"] == now["available_balance"]
    print("[통과] 뷰로 두는 방법: 관리 역할이 뷰와 권한을 만든 뒤에는 같은 값을 준다")


if __name__ == "__main__":
    main()
