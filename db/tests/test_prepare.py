"""빈 DB에 준비 명령을 돌리고 진짜 역할로 접속해 확인한다."""

import json
import re
import secrets
import subprocess
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from aiagenthub_db.prepare import prepare
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.errors import CheckViolation

from .conftest import ROLES, ROTATOR, Database

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts/db"
TABLES = [
    "app.context_packages",
    "app.events",
    "app.runs",
    "app.sessions",
    "ledger.budgets",
    "ledger.expenses",
    "ledger.policies",
    "ledger.transfer_requests",
    "ledger.transfers",
    "ledger.trips",
]


def shape(database: Database) -> dict[str, list[tuple[Any, ...]]]:
    schemas = "('app', 'checkpoint', 'ledger')"
    return {
        "columns": database.rows(
            "SELECT table_schema, table_name, column_name, data_type,"
            " is_nullable, column_default FROM information_schema.columns"
            f" WHERE table_schema IN {schemas} ORDER BY 1, 2, ordinal_position"
        ),
        "constraints": database.rows(
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)"
            f" FROM pg_constraint WHERE connamespace::regnamespace::text IN {schemas} ORDER BY 1, 2"
        ),
        "indexes": database.rows(
            f"SELECT indexdef FROM pg_indexes WHERE schemaname IN {schemas} ORDER BY 1"
        ),
        # 제약을 지키는 방아쇠(외래 키)는 위의 제약에서 본다.
        "triggers": database.rows(
            "SELECT tgrelid::regclass::text, tgname, tgenabled::text, pg_get_triggerdef(oid)"
            f" FROM pg_trigger WHERE NOT tgisinternal"
            f" AND tgrelid IN (SELECT oid FROM pg_class WHERE relnamespace::regnamespace::text"
            f" IN {schemas}) ORDER BY 1, 2"
        ),
        "functions": database.rows(
            "SELECT oid::regprocedure::text, prosecdef, pg_get_functiondef(oid) FROM pg_proc"
            f" WHERE pronamespace::regnamespace::text IN {schemas} ORDER BY 1"
        ),
    }


def test_result_matches_the_contracts(empty: Database) -> None:
    with psycopg.connect(empty.admin_url) as conn:
        for name in ("app.sql", "ledger.sql"):
            conn.execute((CONTRACTS / name).read_bytes())
    expected = shape(empty)
    with psycopg.connect(empty.admin_url) as conn:
        conn.execute("DROP SCHEMA app, ledger CASCADE")
    assert empty.run().returncode == 0
    actual = shape(empty)
    assert {f"{row[0]}.{row[1]}" for row in expected["columns"]} == set(TABLES)
    assert [row[1] for row in expected["triggers"]] == [
        "transfer_request_guard",
        "transfer_guard",
        "transfer_is_executed",
    ]
    assert len(expected["functions"]) == 3
    assert actual == expected
    # 계약은 PostgreSQL 18의 것이다(contracts/db/ledger.sql의 첫 줄).
    assert empty.rows("SELECT current_setting('server_version_num')::int / 10000") == [(18,)]


def test_running_twice_changes_nothing(ready: Database) -> None:
    def contents() -> dict[str, list[tuple[Any, ...]]]:
        names = [*TABLES, "public.schema_migrations"]
        return {name: ready.rows(f"SELECT * FROM {name} ORDER BY 1") for name in names}

    before = contents()
    result = ready.run()
    assert result.returncode == 0
    assert json.loads(result.stdout)["applied"] == []
    assert contents() == before
    assert before["ledger.expenses"]


def test_running_again_restores_seed_grants_and_password(ready: Database) -> None:
    with psycopg.connect(ready.admin_url) as conn:
        conn.execute("UPDATE ledger.budgets SET allocated = 1")
        conn.execute("GRANT USAGE ON SCHEMA ledger TO runtime")
        conn.execute("GRANT SELECT ON ledger.budgets TO runtime")
        conn.execute("ALTER ROLE runtime SUPERUSER")
        conn.execute("GRANT ledger_reader, pg_read_all_data TO runtime")
    ready.passwords["runtime"] = secrets.token_hex(16)
    assert ready.run().returncode == 0
    assert ready.rows("SELECT count(*) FROM ledger.budgets WHERE allocated = 1") == [(0,)]
    assert ready.denied("runtime", "SELECT * FROM ledger.budgets")
    assert ready.denied("runtime", "SET ROLE ledger_reader")


def test_roles_have_no_special_powers(ready: Database) -> None:
    for role in ready.passwords:
        assert ready.rows(
            "SELECT current_user::text, rolsuper, rolcreatedb, rolcreaterole, rolreplication,"
            " rolbypassrls FROM pg_roles WHERE rolname = current_user",
            role,
        ) == [(role, False, False, False, False, False)]
    members = "SELECT 1 FROM pg_auth_members WHERE member::regrole::text = ANY(%s)"
    with psycopg.connect(ready.admin_url) as conn:
        assert conn.execute(members, (list(ROLES),)).fetchall() == []
    owners = ready.rows(
        "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname IN ('app', 'ledger')"
    )
    assert not {owner for (owner,) in owners} & set(ready.passwords)


def test_table_privileges(ready: Database) -> None:
    granted = ready.rows(
        "SELECT grantee, table_schema || '.' || table_name, string_agg(privilege_type, ' '"
        " ORDER BY privilege_type) FROM information_schema.role_table_grants"
        " WHERE grantee IN ('runtime', 'ledger_reader', 'ledger_intake', 'ledger_writer', 'PUBLIC')"
        " AND table_schema IN ('app', 'checkpoint', 'ledger', 'public') GROUP BY 1, 2 ORDER BY 1, 2"
    )
    ledger = [name for name in TABLES if name.startswith("ledger.")]
    assert granted == [
        ("ledger_intake", "ledger.transfer_requests", "SELECT"),
        *[("ledger_reader", name, "SELECT") for name in ledger],
        *[
            ("ledger_writer", name, "INSERT SELECT" if name == "ledger.transfers" else "SELECT")
            for name in ledger
        ],
        ("runtime", "app.context_packages", "INSERT SELECT"),
        ("runtime", "app.events", "INSERT SELECT"),
        ("runtime", "app.runs", "INSERT SELECT"),
        ("runtime", "app.sessions", "INSERT SELECT"),
    ]
    columns = ready.rows(
        "SELECT grantee, table_name, privilege_type, string_agg(column_name, ' ' ORDER BY"
        " column_name) FROM information_schema.column_privileges c"
        " WHERE grantee IN ('runtime', 'ledger_reader', 'ledger_intake', 'ledger_writer', 'PUBLIC')"
        " AND privilege_type IN ('INSERT', 'UPDATE') AND table_schema IN ('app', 'ledger')"
        # 표 전체에 준 권한은 위에서 보았다. 열에만 준 것을 본다.
        " AND NOT EXISTS (SELECT 1 FROM information_schema.role_table_grants t"
        "  WHERE (t.grantee, t.table_schema, t.table_name, t.privilege_type)"
        "   = (c.grantee, c.table_schema, c.table_name, c.privilege_type))"
        " GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    )
    intake = (
        "agent amount available_at_intake call_id contract_package contract_version"
        " expense_item from_department quarter request_id requested_by run_id session_id step_id"
        " to_department"
    )
    decision = (
        "decided_at decided_by decision_id failure_reason finished_at rejection_reason status"
    )
    assert columns == [
        ("ledger_intake", "transfer_requests", "INSERT", intake),
        ("ledger_writer", "transfer_requests", "UPDATE", decision),
        ("runtime", "runs", "UPDATE", "error_code finished_at status trace_id"),
    ]
    # 계약의 수: 접수의 열 15개, 결정의 열 7개(contracts/db/README.md의 "전용").
    assert (len(intake.split()), len(decision.split())) == (15, 7)


def test_runtime_stays_out_of_the_ledger(ready: Database) -> None:
    session, run = uuid4(), uuid4()
    with psycopg.connect(ready.url("runtime")) as conn:
        conn.execute(
            "INSERT INTO app.sessions (session_id, agent_id, created_by) VALUES (%s, 'a', 'u')",
            (session,),
        )
        conn.execute(
            "INSERT INTO app.runs (run_id, session_id, message, subject, requested_by)"
            " VALUES (%s, %s, 'm', 'u', 'u')",
            (run, session),
        )
        conn.execute(
            "INSERT INTO app.events (session_id, seq, run_id, type, data)"
            " VALUES (%s, 1, %s, 'message.user', '{}')",
            (session, run),
        )
        conn.execute("UPDATE app.runs SET status = 'completed', finished_at = now()")
    assert ready.denied("runtime", "UPDATE app.runs SET subject = 'x'")
    assert ready.denied("runtime", "UPDATE app.sessions SET agent_id = 'x'")
    assert ready.denied("runtime", "UPDATE app.events SET type = 'x'")
    assert ready.denied("runtime", "DELETE FROM app.events")
    assert ready.denied("runtime", "CREATE TABLE app.extra (id int)")
    assert ready.denied("runtime", "SET ROLE ledger_reader")
    for name in TABLES:
        if name.startswith("ledger."):
            assert ready.denied("runtime", f"SELECT * FROM {name}")


def test_ledger_reader_only_reads_the_ledger(ready: Database) -> None:
    with PostgresSaver.from_conn_string(checkpoint_url(ready)) as saver:
        saver.setup()
    assert ready.rows("SELECT count(*) FROM ledger.trips", "ledger_reader") != [(0,)]
    for name in TABLES:
        if name.startswith("app."):
            assert ready.denied("ledger_reader", f"SELECT * FROM {name}")
            continue
        for statement in (
            f"INSERT INTO {name} SELECT * FROM {name}",
            f"DELETE FROM {name}",
            f"TRUNCATE {name} CASCADE",
        ):
            assert ready.denied("ledger_reader", statement)
    assert ready.denied("ledger_reader", "UPDATE ledger.budgets SET allocated = 0")
    assert ready.denied("ledger_reader", "SELECT * FROM checkpoint.checkpoints")
    assert ready.denied("ledger_reader", "CREATE TABLE checkpoint.extra (id int)")


def checkpoint_url(database: Database) -> str:
    return make_conninfo(database.url("runtime"), options="-c search_path=checkpoint")


def test_checkpointer_creates_its_tables(ready: Database) -> None:
    for _ in range(2):  # 다시 뜬 하네스도 setup()을 부른다
        with PostgresSaver.from_conn_string(checkpoint_url(ready)) as saver:
            saver.setup()
        assert ready.run().returncode == 0  # 표가 생긴 뒤에 준비 명령을 다시 돌려도 된다
    tables = ready.rows(
        "SELECT schemaname, tablename, tableowner FROM pg_tables"
        " WHERE tablename LIKE 'checkpoint%' ORDER BY 2"
    )
    assert tables == [
        ("checkpoint", name, "runtime")
        for name in (
            "checkpoint_blobs",
            "checkpoint_migrations",
            "checkpoint_writes",
            "checkpoints",
        )
    ]


def test_ledger_matches_the_prd(ready: Database) -> None:
    """docs/prd/prd-v0.md 4.4절의 표. M2의 칸을 더해도 M1의 값은 그대로다."""
    balances = ready.rows(
        "SELECT department, allocated, spent, committed, allocated - spent - committed FROM ("
        " SELECT department, allocated, coalesce(sum(spent), 0)::bigint AS spent,"
        " sum(committed)::bigint AS committed"
        " FROM ledger.budgets JOIN ledger.trips USING (department, expense_item, quarter)"
        " LEFT JOIN (SELECT trip_id, sum(amount) AS spent FROM ledger.expenses GROUP BY 1) t"
        " USING (trip_id)"
        " WHERE expense_item = '국내출장비' AND quarter = '2026-Q4'"
        " AND department IN ('영업1팀', '영업2팀') GROUP BY 1, 2) b ORDER BY 1",
        "ledger_reader",
    )
    assert balances == [
        ("영업1팀", 6_000_000, 6_450_000, 300_000, -750_000),
        ("영업2팀", 6_000_000, 2_100_000, 0, 3_900_000),
    ]
    trips = ready.rows(
        "SELECT trip_id, min(date_part('month', spent_on))::int,"
        " sum(amount) FILTER (WHERE category = 'transport')::bigint,"
        " sum(amount) FILTER (WHERE category = 'lodging')::bigint, sum(nights)::bigint,"
        " sum(amount) FILTER (WHERE category = 'meal')::bigint, sum(amount)::bigint"
        " FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
        " WHERE department = '영업1팀' AND expense_item = '국내출장비' AND quarter = '2026-Q4'"
        " GROUP BY 1 ORDER BY 1",
        "ledger_reader",
    )
    assert trips == [
        ("TR-101", 10, 320_000, 200_000, 2, 130_000, 650_000),
        ("TR-102", 10, 460_000, 510_000, 3, 230_000, 1_200_000),
        ("TR-103", 11, 1_120_000, 1_100_000, 10, 480_000, 2_700_000),
        ("TR-104", 12, 780_000, 660_000, 6, 460_000, 1_900_000),
    ]
    violations = ready.rows(
        "SELECT trip_id, amount / nights, amount - unit_limit * nights"
        " FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
        " JOIN ledger.policies USING (expense_item, category)"
        " WHERE quarter = '2026-Q4' AND amount > unit_limit * nights",
        "ledger_reader",
    )
    assert violations == [("TR-102", 170_000, 150_000)]
    outside = ready.rows(
        "SELECT expense_id FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
        " WHERE to_char(spent_on, 'YYYY-\"Q\"Q') <> quarter"
    )
    assert outside == []


def test_ignoring_a_filter_changes_the_total(ready: Database) -> None:
    conditions = {
        "department": "department = '영업1팀'",
        "expense_item": "expense_item = '국내출장비'",
        "quarter": "quarter = '2026-Q4'",
    }
    for ignored in conditions:
        where = " AND ".join(c for name, c in conditions.items() if name != ignored)
        ((total,),) = ready.rows(
            "SELECT sum(amount)::bigint FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
            f" WHERE {where}"
        )
        assert total != 6_450_000


def assert_failed_quietly(
    database: Database, result: subprocess.CompletedProcess[str], *more: str
) -> list[dict[str, Any]]:
    assert result.returncode == 1
    assert result.stderr == ""
    admin_password = conninfo_to_dict(database.admin_url)["password"]
    for secret in (*database.passwords.values(), admin_password, *more):
        assert str(secret) not in result.stdout
    return [json.loads(line) for line in result.stdout.splitlines()]


def test_bad_settings_are_named_without_values(empty: Database) -> None:
    def problems(**changes: str) -> list[tuple[str, str, str]]:
        lines = assert_failed_quietly(empty, empty.run(**changes))
        return [(line["event"], line["variable"], line["reason"]) for line in lines]

    names = [f"{role.upper()}_DB_PASSWORD" for role in ROLES]
    assert problems(DATABASE_ADMIN_URL="", **dict.fromkeys(names, "")) == [
        ("config.invalid", "DATABASE_ADMIN_URL", "missing"),
        *[("config.invalid", name, "missing") for name in names],
    ]
    assert problems(DATABASE_ADMIN_URL=f"{empty.passwords['runtime']} nonsense") == [
        ("config.invalid", "DATABASE_ADMIN_URL", "malformed")
    ]
    assert problems(DATABASE_ADMIN_URL="postgresql://a:secret\udcff@h/d") == [
        ("config.invalid", "DATABASE_ADMIN_URL", "malformed")
    ]
    assert problems(LEDGER_READER_DB_PASSWORD=empty.passwords["runtime"]) == [
        ("config.invalid", "LEDGER_READER_DB_PASSWORD", "reused")
    ]
    # 다섯 역할의 비밀번호가 서로 다르다. 어느 둘이 같아도 멈춘다.
    admin_password = str(conninfo_to_dict(empty.admin_url)["password"])
    used = [admin_password, *(empty.passwords[role] for role in ROLES)]
    for index, name in enumerate(names):
        for earlier in used[: index + 1]:
            assert problems(**{name: earlier}) == [("config.invalid", name, "reused")]
    # 금고의 역할은 없어도 되지만, 있으면 앞의 다섯과 달라야 한다.
    for earlier in used:
        assert problems(LEDGER_ROTATOR_DB_PASSWORD=earlier) == [
            ("config.invalid", "LEDGER_ROTATOR_DB_PASSWORD", "reused")
        ]
    assert empty.rows("SELECT 1 FROM pg_roles WHERE rolname = 'runtime'") == []


def test_failures_do_not_show_secrets(ready: Database) -> None:
    wrong = make_conninfo(ready.admin_url, password="wrong-password")
    (line,) = assert_failed_quietly(ready, ready.run(DATABASE_ADMIN_URL=wrong), "wrong-password")
    assert (line["event"], line["error_type"]) == ("migrate.failed", "OperationalError")


def test_history_that_does_not_match_the_files_stops(ready: Database) -> None:
    for change, migration, reason in (
        ("UPDATE public.schema_migrations SET sha256 = 'x'", "0001_t010_app.sql", "changed"),
        (
            "INSERT INTO public.schema_migrations VALUES ('9999_new.sql', 'x')",
            "9999_new.sql",
            "unknown",
        ),
    ):
        with psycopg.connect(ready.admin_url) as conn:
            conn.execute(sql.SQL(change))
        (line,) = assert_failed_quietly(ready, ready.run())
        assert (line["migration"], line["reason"]) == (migration, reason)


def test_failure_leaves_nothing_behind(empty: Database) -> None:
    with psycopg.connect(empty.admin_url) as conn:
        conn.execute("CREATE SCHEMA ledger")
    (line,) = assert_failed_quietly(empty, empty.run())
    assert (line["migration"], line["reason"]) == ("0002_t010_ledger.sql", "failed")
    assert (line["error_type"], line["sqlstate"]) == ("DuplicateSchema", "42P06")
    assert (
        empty.rows("SELECT nspname FROM pg_namespace WHERE nspname IN ('app', 'checkpoint')") == []
    )


def test_server_log_does_not_get_the_passwords(empty: Database) -> None:
    logged: list[str] = []
    empty.passwords[ROTATOR] = secrets.token_hex(16)
    options = "-c log_statement=all -c client_min_messages=log"
    with psycopg.connect(empty.admin_url, options=options) as conn:
        conn.add_notice_handler(
            lambda note: logged.append(f"{note.message_primary} {note.message_detail}")
        )
        prepare(conn, empty.passwords)
    text = "\n".join(logged)
    assert "ALTER ROLE" in text
    for password in empty.passwords.values():
        assert password not in text


def prd_cells() -> list[tuple[str, str, str, int, int, int, bool]]:
    """docs/prd/prd-m2.md 4.6절의 칸: 부서, 비목, 분기, 편성, 집행, 약정, M1의 칸인지."""
    text = (ROOT / "docs/prd/prd-m2.md").read_text("utf-8")
    section = text.split("### 4.6 합성 자료")[1].split("### 4.7")[0]
    row = re.compile(
        r"\| (\S+) \| (\S+) \| (\d{4}-Q[1-4]) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+)"
        r" \| (-?[\d,]+) \| (M1 )?\|"
    )
    cells = []
    for line in section.splitlines():
        if found := row.fullmatch(line):
            department, item, quarter, *amounts, m1 = found.groups()
            allocated, spent, committed, available = (int(a.replace(",", "")) for a in amounts)
            assert allocated - spent - committed == available, line
            cells.append((department, item, quarter, allocated, spent, committed, bool(m1)))
    return cells


def test_ledger_matches_the_m2_prd(ready: Database) -> None:
    cells = prd_cells()
    assert (len(cells), sum(not m1 for *_, m1 in cells)) == (33, 27)
    # 지출과 약정을 따로 더한다. 한 번에 조인하면 지출이 여럿인 출장의 약정이 여러 번 더해진다.
    ledger = ready.rows(
        "SELECT department, expense_item, quarter, allocated,"
        " coalesce((SELECT sum(amount) FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
        "  WHERE (department, expense_item, quarter)"
        "   = (b.department, b.expense_item, b.quarter)), 0)::bigint,"
        " coalesce((SELECT sum(committed) FROM ledger.trips t"
        "  WHERE (t.department, t.expense_item, t.quarter)"
        "   = (b.department, b.expense_item, b.quarter)), 0)::bigint"
        " FROM ledger.budgets b",
        "ledger_reader",
    )
    assert sorted(ledger) == sorted(cell[:6] for cell in cells)
    # 칸이 없는 것이지 0원이 아니다(PRD 4.6절).
    assert not [cell for cell in ledger if cell[:2] == ("개발2팀", "해외출장비")]

    # PRD 4.7절의 Q1: 영업본부, 2026년 하반기, 출장비.
    q1 = [
        cell[3:]
        for cell in ledger
        if cell[0].startswith("영업") and cell[1].endswith("출장비") and cell[2] >= "2026-Q3"
    ]
    assert [sum(column) for column in zip(*q1, strict=True)] == [61_500_000, 38_750_000, 3_600_000]

    # 한도의 규정이 있는 국내출장비에서 새 자료는 한도를 넘지 않는다. 넘는 둘은 M1의 것이다.
    # 날짜는 그 칸의 분기 안에 있다.
    violations = ready.rows(
        "SELECT trip_id FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
        " JOIN ledger.policies USING (expense_item, category) WHERE amount > unit_limit * nights"
        " ORDER BY 1"
    )
    assert violations == [("TR-081",), ("TR-102",)]
    outside = ready.rows(
        "SELECT expense_id FROM ledger.expenses JOIN ledger.trips USING (trip_id)"
        " WHERE to_char(spent_on, 'YYYY-\"Q\"Q') <> quarter"
    )
    assert outside == []


def package(text: str) -> tuple[str, str]:
    """표준 꼴의 내용과 거기서 계산한 판. 판의 값을 시험에 박지 않는다."""
    document = {"id": "finance-budget", "terms": {"balance": {"label": text}}}
    content = json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(content.encode("utf-8")).hexdigest(), content


RECORD = (
    "INSERT INTO app.context_packages (version, package_id, content) VALUES (%s, %s, %s)"
    " ON CONFLICT (version) DO NOTHING"
)


def test_runtime_records_a_version_once_and_cannot_change_it(ready: Database) -> None:
    version, content = package("잔액")
    with psycopg.connect(ready.url("runtime")) as conn:
        for _ in range(2):  # 다시 뜬 하네스가 같은 판을 또 넣는다
            conn.execute(RECORD, (version, "finance-budget", content))
    assert ready.rows("SELECT version, package_id, content FROM app.context_packages") == [
        (version, "finance-budget", content)
    ]
    for statement in (
        "UPDATE app.context_packages SET content = 'x'",
        "UPDATE app.context_packages SET recorded_at = now()",
        "DELETE FROM app.context_packages",
        "TRUNCATE app.context_packages",
    ):
        assert ready.denied("runtime", statement)
    assert ready.denied("ledger_reader", "SELECT * FROM app.context_packages")
    with psycopg.connect(ready.url("runtime")) as conn:
        for bad in ((version.upper(), "finance-budget"), (version[:12], "finance-budget")):
            with pytest.raises(CheckViolation), conn.transaction():
                conn.execute(RECORD, (*bad, content))
        with pytest.raises(CheckViolation), conn.transaction():
            conn.execute(RECORD, (package("다른 내용")[0], "Finance Budget", content))


def test_restore_returns_the_recorded_content(ready: Database) -> None:
    version, content = package("잔액 (남은 예산)")
    other, _ = package("집행 잔액")
    with psycopg.connect(ready.url("runtime")) as conn:
        conn.execute(RECORD, (version, "finance-budget", content))
        # 내용을 바꿔 넣은 줄. 판은 다른 내용의 것이다.
        conn.execute(RECORD, (other, "finance-budget", content))

    found = ready.restore(version)
    assert found.returncode == 0, found.stderr
    assert found.stdout == content.encode("utf-8")
    assert sha256(found.stdout).hexdigest() == version
    assert found.stderr.decode("utf-8").startswith("finance-budget ")

    changed = ready.restore(other)
    assert (changed.returncode, changed.stdout) == (1, b"")
    assert version in changed.stderr.decode("utf-8")  # 지금 내용의 해시를 알린다

    # 틀린 내용이 먼저 차지한 판에는 맞는 내용을 넣어도 줄이 그대로다. 오류도 나지 않는다.
    # 표는 막지 않는다. 하네스가 넣은 뒤 다시 읽어 알아챈다(contracts/db/README.md).
    with psycopg.connect(ready.url("runtime")) as conn:
        conn.execute(RECORD, (other, "finance-budget", package("집행 잔액")[1]))
    assert ready.restore(other).returncode == 1

    missing = ready.restore(package("남긴 적 없는 내용")[0])
    assert (missing.returncode, missing.stdout) == (3, b"")


def test_restore_refuses_bad_input_without_showing_secrets(ready: Database) -> None:
    version, _ = package("잔액")
    for arguments in ((), (version[:12],), (version.upper(),), (version + "\n",), (version, "x")):
        result = ready.restore(*arguments)
        assert (result.returncode, result.stdout) == (2, b""), arguments
    assert ready.restore(version, DATABASE_URL="").returncode == 2

    wrong = make_conninfo(ready.admin_url, user="runtime", password="wrong-password")
    for url in (wrong, "postgresql://runtime:wrong-password@127.0.0.1:1/x", "wrong-password x"):
        result = ready.restore(version, DATABASE_URL=url)
        assert (result.returncode, result.stdout) == (4, b""), result.stderr
        assert b"wrong-password" not in result.stderr
        assert len(result.stderr.splitlines()) == 1

    # ledger_reader는 이 표를 읽지 못한다.
    result = ready.restore(version, DATABASE_URL=ready.url("ledger_reader"))
    assert (result.returncode, result.stdout) == (4, b"")
    assert ready.passwords["ledger_reader"].encode() not in result.stderr
