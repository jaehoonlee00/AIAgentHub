"""빈 DB에 준비 명령을 돌리고 진짜 역할로 접속해 확인한다."""

import json
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from aiagenthub_db.prepare import prepare
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.errors import InsufficientPrivilege

pytestmark = pytest.mark.integration

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts/db"
TABLES = [
    "app.events",
    "app.runs",
    "app.sessions",
    "ledger.budgets",
    "ledger.expenses",
    "ledger.policies",
    "ledger.trips",
]


@dataclass
class Database:
    admin_url: str = field(repr=False)
    passwords: dict[str, str] = field(
        default_factory=lambda: {r: secrets.token_hex(16) for r in ("runtime", "ledger_reader")},
        repr=False,
    )

    def run(self, **changes: str) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.environ["PATH"],
            "DATABASE_ADMIN_URL": self.admin_url,
            "RUNTIME_DB_PASSWORD": self.passwords["runtime"],
            "LEDGER_READER_DB_PASSWORD": self.passwords["ledger_reader"],
            **changes,
        }
        return subprocess.run(
            [sys.executable, "-m", "aiagenthub_db"], env=env, capture_output=True, text=True
        )

    def url(self, role: str) -> str:
        return make_conninfo(self.admin_url, user=role, password=self.passwords[role])

    def rows(self, query: Any, role: str | None = None) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.url(role) if role else self.admin_url) as conn:
            return conn.execute(query).fetchall()

    def denied(self, role: str, statement: Any) -> bool:
        with psycopg.connect(self.url(role)) as conn:
            try:
                conn.execute(statement)
            except InsufficientPrivilege:
                return True
            finally:
                conn.rollback()
        return False


@pytest.fixture
def empty() -> Iterator[Database]:
    server = os.environ["TEST_DATABASE_ADMIN_URL"]
    name = f"db_{secrets.token_hex(4)}"
    with psycopg.connect(server, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield Database(make_conninfo(server, dbname=name))
        finally:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            # 역할은 DB가 아니라 서버에 속한다. 다른 시험에 남기지 않는다.
            conn.execute("DROP ROLE IF EXISTS runtime, ledger_reader")


@pytest.fixture
def ready(empty: Database) -> Database:
    result = empty.run()
    assert result.returncode == 0, result.stdout + result.stderr
    return empty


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
    assert actual == expected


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
    members = "SELECT 1 FROM pg_auth_members WHERE member::regrole::text"
    assert ready.rows(f"{members} IN ('runtime', 'ledger_reader')") == []
    owners = ready.rows(
        "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname IN ('app', 'ledger')"
    )
    assert not {owner for (owner,) in owners} & set(ready.passwords)


def test_table_privileges(ready: Database) -> None:
    granted = ready.rows(
        "SELECT grantee, table_schema || '.' || table_name, string_agg(privilege_type, ' '"
        " ORDER BY privilege_type) FROM information_schema.role_table_grants"
        " WHERE grantee IN ('runtime', 'ledger_reader', 'PUBLIC')"
        " AND table_schema IN ('app', 'checkpoint', 'ledger', 'public') GROUP BY 1, 2 ORDER BY 1, 2"
    )
    assert granted == [
        *[("ledger_reader", name, "SELECT") for name in TABLES if name.startswith("ledger.")],
        ("runtime", "app.events", "INSERT SELECT"),
        ("runtime", "app.runs", "INSERT SELECT"),
        ("runtime", "app.sessions", "INSERT SELECT"),
    ]
    columns = ready.rows(
        "SELECT table_name, column_name FROM information_schema.column_privileges"
        " WHERE grantee = 'runtime' AND privilege_type = 'UPDATE'"
        " AND table_schema IN ('app', 'ledger') ORDER BY 2"
    )
    assert columns == [
        ("runs", name) for name in ("error_code", "finished_at", "status", "trace_id")
    ]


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
    """docs/prd/prd-v0.md 4.4절의 표."""
    balances = ready.rows(
        "SELECT department, allocated, spent, committed, allocated - spent - committed FROM ("
        " SELECT department, allocated, coalesce(sum(spent), 0)::bigint AS spent,"
        " sum(committed)::bigint AS committed"
        " FROM ledger.budgets JOIN ledger.trips USING (department, expense_item, quarter)"
        " LEFT JOIN (SELECT trip_id, sum(amount) AS spent FROM ledger.expenses GROUP BY 1) t"
        " USING (trip_id)"
        " WHERE expense_item = '국내출장비' AND quarter = '2026-Q4' GROUP BY 1, 2) b ORDER BY 1",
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

    assert problems(
        DATABASE_ADMIN_URL="", RUNTIME_DB_PASSWORD="", LEDGER_READER_DB_PASSWORD=""
    ) == [
        ("config.invalid", "DATABASE_ADMIN_URL", "missing"),
        ("config.invalid", "RUNTIME_DB_PASSWORD", "missing"),
        ("config.invalid", "LEDGER_READER_DB_PASSWORD", "missing"),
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
