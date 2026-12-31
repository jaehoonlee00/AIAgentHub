"""금고가 DB에 붙는 역할 ledger_rotator(ADR-T104-02). 진짜 역할로 접속해 확인한다."""

import json
import secrets
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.errors import InsufficientPrivilege

from .conftest import ROLES, ROTATOR, Database

pytestmark = pytest.mark.integration

ROTATED = ("ledger_intake", "ledger_reader", "ledger_writer")


@pytest.fixture
def rotating(empty: Database) -> Database:
    """변수를 주고 준비 명령을 돌린 DB."""
    empty.passwords[ROTATOR] = secrets.token_hex(16)
    result = empty.run()
    assert result.returncode == 0, result.stdout + result.stderr
    return empty


@pytest.fixture
def extra(empty: Database) -> Iterator[str]:
    """ledger_rotator가 만들 로그인 역할의 이름. 역할은 서버에 남으므로 끝나면 지운다."""
    name = f"extra_{secrets.token_hex(4)}"
    yield name
    with psycopg.connect(empty.admin_url) as conn:
        # 이 역할이 준 소속이 있으면 함께 거둔다.
        conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
        conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))


def set_password(conn: psycopg.Connection, role: str, password: str) -> None:
    conn.execute(
        sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password))
    )


def connects(database: Database, role: str, password: str) -> bool:
    try:
        psycopg.connect(make_conninfo(database.admin_url, user=role, password=password)).close()
    except psycopg.OperationalError:
        return False
    return True


def attributes(database: Database) -> list[tuple[Any, ...]]:
    return database.rows(
        "SELECT rolcanlogin, rolcreaterole, rolsuper, rolcreatedb, rolreplication, rolbypassrls,"
        " rolinherit FROM pg_roles WHERE rolname = 'ledger_rotator'"
    )


def memberships(database: Database) -> list[tuple[Any, ...]]:
    """ledger_rotator가 속한 역할: 이름, ADMIN, INHERIT, SET."""
    return database.rows(
        "SELECT roleid::regrole::text, admin_option, inherit_option, set_option"
        " FROM pg_auth_members WHERE member::regrole::text = 'ledger_rotator' ORDER BY 1"
    )


def can_read_budgets(database: Database, role: str) -> bool:
    ((allowed,),) = database.rows(
        sql.SQL("SELECT has_table_privilege({}, 'ledger.budgets', 'SELECT')").format(
            sql.Literal(role)
        )
    )
    return allowed


def holders(database: Database) -> list[tuple[Any, ...]]:
    """세 접속 역할에 속한 역할."""
    return database.rows(
        "SELECT DISTINCT member::regrole::text FROM pg_auth_members"
        " WHERE roleid::regrole::text IN ('ledger_reader', 'ledger_intake', 'ledger_writer')"
        " ORDER BY 1"
    )


EXPECTED_ATTRIBUTES = [(True, True, False, False, False, False, True)]
EXPECTED_MEMBERSHIPS = [(role, True, False, False) for role in ROTATED]


def test_no_variable_no_role(empty: Database) -> None:
    for value in ({}, {"LEDGER_ROTATOR_DB_PASSWORD": ""}):
        assert empty.run(**value).returncode == 0
        assert attributes(empty) == []


def test_role_only_has_the_admin_option_on_the_three(rotating: Database) -> None:
    for _ in range(2):  # 두 번 돌려도 같다
        assert attributes(rotating) == EXPECTED_ATTRIBUTES
        assert memberships(rotating) == EXPECTED_MEMBERSHIPS
        assert connects(rotating, ROTATOR, rotating.passwords[ROTATOR])
        result = rotating.run()
        assert result.returncode == 0
        assert json.loads(result.stdout)["applied"] == []


def test_rotates_the_three_passwords_and_its_own(rotating: Database) -> None:
    for role in (*ROTATED, ROTATOR):  # 자기 것은 금고의 rotate-root가 바꾼다
        new = secrets.token_hex(16)
        with psycopg.connect(rotating.url(ROTATOR)) as conn:
            set_password(conn, role, new)
        assert connects(rotating, role, new)
        assert not connects(rotating, role, rotating.passwords[role])
        rotating.passwords[role] = new


def test_everything_else_is_refused(rotating: Database) -> None:
    admin = sql.Identifier(rotating.rows("SELECT current_user::text")[0][0])
    for statement in (
        sql.SQL("ALTER ROLE {} PASSWORD 'x'").format(admin),
        "ALTER ROLE runtime PASSWORD 'x'",
        *(f"SET ROLE {role}" for role in ROLES),
        "ALTER ROLE ledger_writer SUPERUSER",
        "ALTER ROLE ledger_rotator SUPERUSER",
        "CREATE ROLE ledger_rotator_extra SUPERUSER",
        "GRANT runtime TO ledger_rotator",
        "GRANT pg_read_all_data TO ledger_rotator",
        "CREATE TABLE ledger.extra (id int)",
        "CREATE TABLE public.extra (id int)",
        "SELECT * FROM public.schema_migrations",
    ):
        assert rotating.denied(ROTATOR, statement), statement
    tables = rotating.rows(
        "SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('app', 'ledger')"
    )
    assert len(tables) == 10
    for (table,) in tables:
        for statement in (f"SELECT * FROM {table}", f"DELETE FROM {table}"):
            assert rotating.denied(ROTATOR, statement), statement


def test_running_again_restores_the_password_and_powers(rotating: Database) -> None:
    """금고를 새로 띄워 rotate-root로 바꾼 값을 잃은 때의 길이다."""
    first = rotating.passwords[ROTATOR]
    lost = secrets.token_hex(16)
    with psycopg.connect(rotating.url(ROTATOR)) as conn:
        set_password(conn, ROTATOR, lost)
    with psycopg.connect(rotating.admin_url) as conn:
        conn.execute("GRANT USAGE ON SCHEMA ledger TO ledger_rotator")
        conn.execute("GRANT SELECT ON ledger.budgets TO ledger_rotator WITH GRANT OPTION")
        # 슈퍼유저이면 준 쪽이 표의 소유자로 남으므로 먼저 준다.
        conn.execute("SET ROLE ledger_rotator")
        conn.execute("GRANT SELECT ON ledger.budgets TO runtime")
        conn.execute("RESET ROLE")
        conn.execute("ALTER ROLE ledger_rotator SUPERUSER CREATEDB REPLICATION BYPASSRLS")
        conn.execute("GRANT pg_read_all_data TO ledger_rotator")
    assert rotating.run().returncode == 0
    assert not can_read_budgets(rotating, "runtime")
    assert connects(rotating, ROTATOR, first)
    assert not connects(rotating, ROTATOR, lost)
    assert attributes(rotating) == EXPECTED_ATTRIBUTES
    assert memberships(rotating) == EXPECTED_MEMBERSHIPS
    assert rotating.denied(ROTATOR, "SELECT * FROM ledger.budgets")


@pytest.mark.parametrize("keep", [True, False])
def test_running_again_takes_back_what_the_role_gave(
    rotating: Database, extra: str, keep: bool
) -> None:
    """ADMIN 옵션이 있으면 소속을 줄 수 있다. 막지 못하는 것이고(ADR-T104-02의 받아들인 위험)

    다시 돌리면 자기와 새 역할에 준 것이 모두 거둬진다.
    """
    name = sql.Identifier(extra)
    with psycopg.connect(rotating.url(ROTATOR)) as conn:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(name))
        conn.execute(sql.SQL("GRANT ledger_writer TO {} WITH ADMIN TRUE").format(name))
        conn.execute("GRANT ledger_writer TO ledger_rotator WITH SET TRUE")
        conn.execute("SET ROLE ledger_writer")
        conn.execute("RESET ROLE")
    assert holders(rotating) == [(extra,), (ROTATOR,)]
    if not keep:
        del rotating.passwords[ROTATOR]
    assert rotating.run().returncode == 0
    assert holders(rotating) == ([(ROTATOR,)] if keep else [])
    assert memberships(rotating) == (EXPECTED_MEMBERSHIPS if keep else [])


def test_running_again_undoes_what_blocks_the_three(rotating: Database) -> None:
    database = sql.Identifier(rotating.rows("SELECT current_database()::text")[0][0])
    with psycopg.connect(rotating.url(ROTATOR)) as conn:
        conn.execute("ALTER ROLE ledger_reader VALID UNTIL '2000-01-01'")
        conn.execute("ALTER ROLE ledger_intake CONNECTION LIMIT 0")
        conn.execute("ALTER ROLE ledger_writer SET search_path = 'x'")
        conn.execute(
            sql.SQL("ALTER ROLE ledger_writer IN DATABASE {} SET statement_timeout = 1").format(
                database
            )
        )
    for role in ("ledger_reader", "ledger_intake"):
        assert not connects(rotating, role, rotating.passwords[role])
    assert rotating.run().returncode == 0
    for role in ROTATED:
        assert connects(rotating, role, rotating.passwords[role])
    settings = "SELECT current_setting('search_path'), current_setting('statement_timeout')"
    assert rotating.rows(settings, "ledger_writer") == rotating.rows(settings)


def test_a_renamed_role_keeps_its_privileges(rotating: Database, extra: str) -> None:
    """되돌리지 못하는 것이다. contracts/db/README.md에 적은 그대로인지 본다."""
    password = secrets.token_hex(16)
    with psycopg.connect(rotating.url(ROTATOR)) as conn:
        conn.execute(sql.SQL("ALTER ROLE ledger_writer RENAME TO {}").format(sql.Identifier(extra)))
        set_password(conn, extra, password)
    del rotating.passwords[ROTATOR]
    assert rotating.run().returncode == 0
    assert connects(rotating, "ledger_writer", rotating.passwords["ledger_writer"])
    assert connects(rotating, extra, password)
    assert can_read_budgets(rotating, extra)


def test_without_the_variable_a_leftover_role_is_closed(rotating: Database) -> None:
    password = rotating.passwords.pop(ROTATOR)
    with psycopg.connect(rotating.admin_url) as conn:
        conn.execute("GRANT SELECT ON ledger.budgets TO ledger_rotator")
    with psycopg.connect(
        make_conninfo(rotating.admin_url, user=ROTATOR, password=password), autocommit=True
    ) as still_open:
        for _ in range(2):
            assert rotating.run().returncode == 0
            assert attributes(rotating) == [(False, False, False, False, False, False, True)]
            assert memberships(rotating) == []
        assert not connects(rotating, ROTATOR, password)
        assert not can_read_budgets(rotating, ROTATOR)
        # 열려 있던 접속도 힘을 잃는다. 미리 바꿔 탄 접속은 예외다.
        with pytest.raises(InsufficientPrivilege):
            set_password(still_open, "ledger_writer", "x")
    assert rotating.rows("SELECT rolpassword FROM pg_authid WHERE rolname = 'ledger_rotator'") == [
        (None,)
    ]
    for role in ROLES:
        assert connects(rotating, role, rotating.passwords[role])

    # 변수를 다시 주면 처음처럼 열린다.
    rotating.passwords[ROTATOR] = password
    assert rotating.run().returncode == 0
    assert attributes(rotating) == EXPECTED_ATTRIBUTES
    assert memberships(rotating) == EXPECTED_MEMBERSHIPS
    assert connects(rotating, ROTATOR, password)


def test_failures_do_not_show_the_password(rotating: Database) -> None:
    password = rotating.passwords[ROTATOR]
    with psycopg.connect(rotating.admin_url) as conn:
        conn.execute("DROP SCHEMA checkpoint")  # 권한을 주는 문장이 실패한다
    failed = rotating.run()
    reused = rotating.run(LEDGER_WRITER_DB_PASSWORD=password)
    wrong = rotating.run(DATABASE_ADMIN_URL=make_conninfo(rotating.admin_url, password="wrong"))
    assert json.loads(failed.stdout)["event"] == "migrate.failed"
    assert json.loads(reused.stdout) | {"time": ""} == {
        "time": "",
        "level": "error",
        "service": "migrate",
        "event": "config.invalid",
        "variable": "LEDGER_ROTATOR_DB_PASSWORD",
        "reason": "reused",
    }
    assert json.loads(wrong.stdout)["event"] == "migrate.failed"
    secrets_used = (password, str(conninfo_to_dict(rotating.admin_url)["password"]))
    for result in (failed, reused, wrong):
        assert result.returncode == 1
        assert result.stderr == ""
        assert not any(secret in result.stdout for secret in secrets_used)
