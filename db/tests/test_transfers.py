"""전용 신청과 전용의 표를 진짜 역할로 써 본다. 약속은 contracts/db/README.md의 "전용"에 있다.

코드가 틀려도 DB가 막아야 하는 것을 역할마다 본다(docs/architecture/m3.md 6절과 10절).
"""

import os
import subprocess
import sys
import threading
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    LockNotAvailable,
    UniqueViolation,
)

from .conftest import Database

pytestmark = pytest.mark.integration

VERSION = "a" * 64
# docs/prd/prd-m3.md 4.6절의 T1. 영업2팀에서 영업3팀으로 500,000원.
T1 = {
    "requested_by": "fin-kim",
    "agent": "expense-agent",
    "from_department": "영업2팀",
    "to_department": "영업3팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 500_000,
    "available_at_intake": 3_900_000,
    "contract_package": "finance-budget",
    "contract_version": VERSION,
}
INTAKE_COLUMNS = ("request_id", "session_id", "step_id", "run_id", "call_id", *T1)
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
APPROVE = (
    "UPDATE ledger.transfer_requests SET status = 'approved', decided_by = %s,"
    " decided_at = now(), decision_id = gen_random_uuid()"
    " WHERE request_id = %s AND status = 'pending'"
)


def transfer(**values: str) -> Any:
    """신청의 값을 그대로 옮긴 전용의 줄. values는 다르게 적을 열과 그 식이다."""
    names = ("from_department", "to_department", "expense_item", "quarter", "amount")
    copied = ", ".join(values.get(name, name) for name in names)
    return (
        f"INSERT INTO ledger.transfers (request_id, {', '.join(names)}, available_before,"
        f" contract_version) SELECT request_id, {copied},"
        f" {values.get('available_before', '3900000')}, contract_version"
        " FROM ledger.transfer_requests WHERE request_id = %s"
    )


TRANSFER = transfer()
FINISH = (
    "UPDATE ledger.transfer_requests SET status = %s, failure_reason = %s, finished_at = now()"
    " WHERE request_id = %s"
)
STATUS = "SELECT status FROM ledger.transfer_requests WHERE request_id = %s"


def new_id(number: int) -> str:
    digits = ""
    for _ in range(8):
        number, digit = divmod(number, 32)
        digits = ALPHABET[digit] + digits
    return f"TRQ-{digits}"


def intake_row(number: int, **changes: Any) -> dict[str, Any]:
    ids = {name: uuid4() for name in ("session_id", "step_id", "run_id", "call_id")}
    return {"request_id": new_id(number), **ids, **T1, **changes}


def insert(columns: dict[str, Any]) -> tuple[sql.Composed, list[Any]]:
    statement = sql.SQL("INSERT INTO ledger.transfer_requests ({}) VALUES ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() * len(columns)),
    )
    return statement, list(columns.values())


def submit(database: Database, number: int, **changes: Any) -> str:
    """접수 역할로 신청 하나를 넣는다."""
    row = intake_row(number, **changes)
    with psycopg.connect(database.url("ledger_intake")) as conn:
        conn.execute(*insert(row))
    return row["request_id"]


def refused(
    database: Database, role: str | None, error: Any, statement: Any, *parameters: Any
) -> bool:
    """그 역할의 문장 하나가 그 오류로 거절된다. role이 None이면 관리 역할이다."""
    with psycopg.connect(database.url(role) if role else database.admin_url) as conn:
        try:
            conn.execute(statement, parameters or None)
            conn.commit()
        except error:
            return True
        finally:
            conn.rollback()
    return False


def status(database: Database, request: str) -> str:
    with psycopg.connect(database.admin_url) as conn:
        row = conn.execute(STATUS, (request,)).fetchone()
    assert row is not None
    return row[0]


def transfers(database: Database) -> int:
    return database.rows("SELECT count(*) FROM ledger.transfers")[0][0]


def approve(database: Database, request: str, by: str = "lead-park") -> None:
    with psycopg.connect(database.url("ledger_writer")) as conn:
        assert conn.execute(APPROVE, (by, request)).rowcount == 1


def execute(database: Database, request: str) -> None:
    """실행 서비스의 2번: 한 트랜잭션에서 전용의 줄을 넣고 신청을 executed로 바꾼다."""
    with psycopg.connect(database.url("ledger_writer")) as conn:
        conn.execute(TRANSFER, (request,))
        conn.execute(FINISH, ("executed", None, request))


# --- 인코딩과 판


def test_the_database_is_utf8_and_the_migration_refuses_another_encoding(empty: Database) -> None:
    """거절 사유의 제약은 글자의 코드를 본다. UTF-8이 아니면 맞지 않는다."""
    assert empty.rows("SHOW server_encoding") == [("UTF8",)]
    name = f"{empty.rows('SELECT current_database()')[0][0]}_latin1"
    identifier = sql.Identifier(name)
    with psycopg.connect(empty.admin_url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'LATIN1' LOCALE 'C'").format(
                identifier
            )
        )
        try:
            other = Database(make_conninfo(empty.admin_url, dbname=name), empty.passwords)
            result = other.run()
            assert result.returncode == 1
            assert '"migration": "0005_t086_ledger_transfers.sql"' in result.stdout
            assert '"sqlstate": "0A000"' in result.stdout
            assert other.rows("SELECT 1 FROM pg_namespace WHERE nspname = 'ledger'") == []
        finally:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(identifier))


# --- 접수 (ledger_intake)


def test_intake_inserts_only_the_intake_columns(ready: Database) -> None:
    request = submit(ready, 1)
    assert ready.rows(
        "SELECT status, decided_by, decided_at, decision_id, rejection_reason, failure_reason,"
        " finished_at, requested_at IS NOT NULL FROM ledger.transfer_requests",
        "ledger_intake",
    ) == [("pending", None, None, None, None, None, None, True)]

    # 접수하면서 상태나 결정, 접수한 때를 정하지 못한다.
    for extra in (
        {"status": "approved"},
        {"status": "pending"},
        {"decided_by": "lead-park"},
        {"requested_at": "2020-01-01T00:00:00Z"},
        {"finished_at": "2020-01-01T00:00:00Z"},
    ):
        assert ready.denied("ledger_intake", *insert(intake_row(2) | extra)), extra
    # 고치기, 지우기, 다른 표.
    for statement in (
        "UPDATE ledger.transfer_requests SET amount = 1",
        "UPDATE ledger.transfer_requests SET status = 'approved'",
        "DELETE FROM ledger.transfer_requests",
        "TRUNCATE ledger.transfer_requests CASCADE",
        "SELECT * FROM ledger.transfer_requests FOR UPDATE",
        "SELECT * FROM ledger.transfers",
        "SELECT * FROM ledger.budgets",
        "SELECT * FROM ledger.trips",
        "SELECT * FROM ledger.expenses",
        "SELECT * FROM ledger.policies",
        "SELECT * FROM app.runs",
        "UPDATE ledger.budgets SET allocated = 0",
        "CREATE TABLE ledger.extra (id int)",
        "SET ROLE ledger_writer",
    ):
        assert ready.denied("ledger_intake", statement), statement
    assert ready.denied("ledger_intake", TRANSFER, (request,))
    assert status(ready, request) == "pending"


def test_intake_is_refused_by_the_table(ready: Database) -> None:
    first = intake_row(1)
    with psycopg.connect(ready.url("ledger_intake")) as conn:
        conn.execute(*insert(first))

    def bad(error: type[Exception], number: int = 2, **changes: Any) -> bool:
        statement, values = insert(intake_row(number, **changes))
        return refused(ready, "ledger_intake", error, statement, *values)

    # 같은 세션의 같은 단계는 신청 하나다. 다른 세션의 같은 단계는 다른 신청이다.
    same_step = {"session_id": first["session_id"], "step_id": first["step_id"]}
    assert bad(UniqueViolation, **same_step)
    assert bad(UniqueViolation, number=1)  # 같은 신청 번호
    submit(ready, 3, step_id=first["step_id"])
    # 없는 칸, 같은 부서.
    assert bad(ForeignKeyViolation, from_department="없는팀")
    assert bad(ForeignKeyViolation, to_department="없는팀")
    assert bad(ForeignKeyViolation, quarter="2031-Q1")
    assert bad(ForeignKeyViolation, expense_item="해외출장비", from_department="개발2팀")
    assert bad(CheckViolation, to_department=T1["from_department"])
    # 값의 꼴.
    assert bad(CheckViolation, amount=0)
    assert bad(CheckViolation, amount=-1)
    assert bad(CheckViolation, requested_by="Fin Kim")
    assert bad(CheckViolation, agent="")
    assert bad(CheckViolation, contract_version="A" * 64)
    for request_id in ("TRQ-0000000I", "TRQ-0000000L", "TRQ-0000000O", "TRQ-0000000U"):
        assert bad(CheckViolation, request_id=request_id)
    for request_id in ("TRQ-000000a1", "TRQ-0000001", "TRQ-000000001", "TRQ-00000001\n"):
        assert bad(CheckViolation, request_id=request_id)
    assert ready.rows("SELECT count(*) FROM ledger.transfer_requests") == [(2,)]


# --- 결정과 실행 (ledger_writer)


def test_writer_approves_executes_and_rejects(ready: Database) -> None:
    executed, rejected, failed = (submit(ready, number) for number in (1, 2, 3))
    approve(ready, executed)
    execute(ready, executed)
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute(
            "UPDATE ledger.transfer_requests SET status = 'rejected', decided_by = 'lead-park',"
            " decided_at = now(), decision_id = gen_random_uuid(), rejection_reason = %s"
            " WHERE request_id = %s",
            ("다음 분기에 다시 신청하세요", rejected),
        )
    approve(ready, failed)
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute(FINISH, ("failed", "insufficient_balance", failed))
    assert ready.rows(
        "SELECT r.status, t.request_id IS NOT NULL, r.finished_at IS NOT NULL"
        " FROM ledger.transfer_requests r LEFT JOIN ledger.transfers t USING (request_id)"
        " ORDER BY r.request_id",
        "ledger_reader",
    ) == [("executed", True, True), ("rejected", False, False), ("failed", False, True)]

    # 끝난 신청은 어느 쪽으로도 바뀌지 않는다. 관리 역할로도 같다.
    for request in (executed, rejected, failed):
        for target in ("pending", "approved", "rejected", "executed", "failed"):
            change = "UPDATE ledger.transfer_requests SET status = %s WHERE request_id = %s"
            for role in ("ledger_writer", None):
                assert refused(ready, role, CheckViolation, change, target, request)
    # 같은 신청의 둘째 전용 줄.
    assert refused(ready, "ledger_writer", (UniqueViolation, CheckViolation), TRANSFER, executed)
    assert transfers(ready) == 1


def test_writer_changes_only_the_decision_columns(ready: Database) -> None:
    request = submit(ready, 1)
    approve(ready, request)
    execute(ready, request)
    for statement in (
        # 접수의 열
        "UPDATE ledger.transfer_requests SET amount = 1",
        "UPDATE ledger.transfer_requests SET requested_by = 'lead-park'",
        "UPDATE ledger.transfer_requests SET to_department = '영업1팀'",
        "UPDATE ledger.transfer_requests SET available_at_intake = 0",
        "UPDATE ledger.transfer_requests SET requested_at = now()",
        "UPDATE ledger.transfer_requests SET request_id = 'TRQ-00000009'",
        # 신청은 접수 도구만 넣는다
        "INSERT INTO ledger.transfer_requests SELECT * FROM ledger.transfer_requests",
        "DELETE FROM ledger.transfer_requests",
        "TRUNCATE ledger.transfer_requests CASCADE",
        # 전용의 줄은 넣기만 한다
        "UPDATE ledger.transfers SET amount = 1",
        "DELETE FROM ledger.transfers",
        "TRUNCATE ledger.transfers",
        # 편성, 출장, 집행, 규정
        "UPDATE ledger.budgets SET allocated = 0",
        "INSERT INTO ledger.budgets SELECT * FROM ledger.budgets",
        "DELETE FROM ledger.budgets",
        "UPDATE ledger.trips SET committed = 0",
        "UPDATE ledger.expenses SET amount = 0",
        "DELETE FROM ledger.expenses",
        "UPDATE ledger.policies SET unit_limit = 1",
        # 그 밖
        "SELECT * FROM app.runs",
        "CREATE TABLE ledger.extra (id int)",
        "ALTER TABLE ledger.transfers DISABLE TRIGGER ALL",
        "ALTER TABLE ledger.transfer_requests DISABLE TRIGGER transfer_request_guard",
        "DROP TRIGGER transfer_guard ON ledger.transfers",
        "CREATE OR REPLACE FUNCTION ledger.guard_transfer() RETURNS trigger LANGUAGE plpgsql"
        " AS 'BEGIN RETURN NEW; END'",
        "SET session_replication_role = replica",
        "SET ROLE ledger_intake",
    ):
        assert ready.denied("ledger_writer", statement), statement
    assert ready.rows("SELECT count(*) FROM ledger.budgets", "ledger_writer") == [(33,)]


def test_the_database_refuses_what_the_code_must_not_do(ready: Database) -> None:
    request = submit(ready, 1)
    set_status = "UPDATE ledger.transfer_requests SET status = %s WHERE request_id = %s"

    def writer(error: Any, statement: str, *parameters: Any) -> bool:
        return refused(ready, "ledger_writer", error, statement, *parameters)

    # 승인 전의 전용 줄. pending에서 바로 executed나 failed.
    assert writer(CheckViolation, TRANSFER, request)
    assert writer(CheckViolation, FINISH, "executed", None, request)
    assert writer(CheckViolation, FINISH, "failed", "insufficient_balance", request)
    # 자기가 낸 신청의 승인과 거절.
    assert writer(CheckViolation, APPROVE, "fin-kim", request)
    assert writer(
        CheckViolation,
        "UPDATE ledger.transfer_requests SET status = 'rejected', decided_by = 'fin-kim',"
        " decided_at = now(), decision_id = gen_random_uuid(), rejection_reason = 'x'"
        " WHERE request_id = %s",
        request,
    )
    # 상태와 열이 어긋나는 것.
    assert writer(CheckViolation, set_status, "approved", request)  # 결정한 사람이 없다
    assert writer(CheckViolation, set_status, "rejected", request)
    assert writer(
        CheckViolation,
        "UPDATE ledger.transfer_requests SET decided_by = 'lead-park' WHERE request_id = %s",
        request,
    )
    assert status(ready, request) == "pending"

    approve(ready, request)
    # 승인한 사람과 때는 실행하면서 바뀌지 않는다.
    assert writer(
        CheckViolation,
        "UPDATE ledger.transfer_requests SET decided_by = 'lead-choi' WHERE request_id = %s",
        request,
    )
    assert writer(CheckViolation, set_status, "pending", request)
    assert writer(CheckViolation, set_status, "rejected", request)
    # 전용 줄 없는 executed. 사유 없는 failed, 모르는 사유.
    assert writer(CheckViolation, FINISH, "executed", None, request)
    assert writer(CheckViolation, FINISH, "failed", None, request)
    assert writer(CheckViolation, FINISH, "failed", "other", request)
    # 신청과 값이 다른 전용 줄.
    for different in (
        {"amount": "amount + 1"},
        {"to_department": "'영업1팀'"},
        {"from_department": "'영업1팀'"},
        {"quarter": "'2026-Q3'"},
    ):
        assert writer(ForeignKeyViolation, transfer(**different), request), different
    # 실행 서비스가 적은 잔액이 금액보다 작은 줄.
    assert writer(CheckViolation, transfer(available_before="499999"), request)
    assert status(ready, request) == "approved"
    assert transfers(ready) == 0

    # 관리 역할로도 접수의 열은 바뀌지 않는다.
    for assignment in ("amount = 1", "requested_by = 'lead-park'", "requested_at = now()"):
        change = f"UPDATE ledger.transfer_requests SET {assignment}"
        assert refused(ready, None, CheckViolation, change)


# --- 어느 검사가 막는지까지 본다
#
# 위의 시험은 거절의 종류만 본다. 표의 CHECK와 방아쇠의 검사가 같은 종류(check_violation)라,
# 문장이 다른 검사에 먼저 걸리면 보려던 검사가 없어져도 통과한다. 아래는 그 검사만 막는 문장을
# 넣고 오류의 글을 본다.

PATH = "transfer request status cannot change this way"
INTAKE_FIXED = "transfer request intake columns are immutable"
DECISION_FIXED = "transfer request decision is immutable"
DECIDED = "decided_by = 'lead-park', decided_at = now(), decision_id = gen_random_uuid()"
# 상태마다 표의 CHECK를 모두 지나는 열의 값. 이렇게 고치면 남는 검사는 방아쇠뿐이다.
WHOLE = {
    "pending": "decided_by = NULL, decided_at = NULL, decision_id = NULL,"
    " rejection_reason = NULL, failure_reason = NULL, finished_at = NULL",
    "approved": f"{DECIDED}, rejection_reason = NULL, failure_reason = NULL, finished_at = NULL",
    "rejected": f"{DECIDED}, rejection_reason = 'x', failure_reason = NULL, finished_at = NULL",
    "executed": f"{DECIDED}, rejection_reason = NULL, failure_reason = NULL, finished_at = now()",
    "failed": f"{DECIDED}, rejection_reason = NULL, failure_reason = 'insufficient_balance',"
    " finished_at = now()",
}
ALLOWED = {
    ("pending", "approved"),
    ("pending", "rejected"),
    ("approved", "executed"),
    ("approved", "failed"),
}


def whole(target: str) -> Any:
    return f"UPDATE ledger.transfer_requests SET status = '{target}', {WHOLE[target]}" + (
        " WHERE request_id = %s"
    )


def error_of(database: Database, role: str | None, *statements: tuple[Any, Any]) -> str:
    """한 트랜잭션으로 문장들을 돌리고 커밋한다. 거절한 오류의 글을, 다 됐으면 빈 글을 준다."""
    with psycopg.connect(database.url(role) if role else database.admin_url) as conn:
        try:
            for statement, parameters in statements:
                conn.execute(statement, parameters)
            conn.commit()
        except psycopg.Error as error:
            conn.rollback()
            return error.diag.message_primary or type(error).__name__
    return ""


def in_every_state(database: Database) -> dict[str, str]:
    """상태마다 신청 하나."""
    requests = {name: submit(database, number) for number, name in enumerate(WHOLE, start=1)}
    for name in ("approved", "executed", "failed"):
        approve(database, requests[name])
    execute(database, requests["executed"])
    with psycopg.connect(database.url("ledger_writer")) as conn:
        conn.execute(whole("rejected"), (requests["rejected"],))
        conn.execute(FINISH, ("failed", "insufficient_balance", requests["failed"]))
    assert {status(database, request) for request in requests.values()} == set(WHOLE)
    return requests


def test_status_follows_only_the_four_allowed_steps(ready: Database) -> None:
    requests = in_every_state(ready)
    # 열을 다 갖춘 변경이라 표의 CHECK는 지난다. 길 밖이면 방아쇠가 막는다. 같은 상태도 길 밖이다.
    for old, request in requests.items():
        for target in WHOLE:
            if (old, target) in ALLOWED:
                continue
            for role in ("ledger_writer", None):
                error = error_of(ready, role, (whole(target), (request,)))
                assert error == PATH, (old, target, role)
        assert status(ready, request) == old
    # 길 안의 넷은 된다. 위의 문장이 다른 까닭으로 거절된 것이 아니다.
    more = {name: submit(ready, number) for number, name in enumerate(WHOLE, start=11)}
    assert error_of(ready, "ledger_writer", (whole("rejected"), (more["rejected"],))) == ""
    for name in ("executed", "failed"):
        assert error_of(ready, "ledger_writer", (whole("approved"), (more[name],))) == ""
    assert (
        error_of(
            ready, "ledger_writer", (FINISH, ("failed", "insufficient_balance", more["failed"]))
        )
        == ""
    )
    done = [(TRANSFER, (more["executed"],)), (FINISH, ("executed", None, more["executed"]))]
    assert error_of(ready, "ledger_writer", *done) == ""
    assert [status(ready, more[name]) for name in ("rejected", "executed", "failed")] == [
        "rejected",
        "executed",
        "failed",
    ]


def test_the_decision_does_not_change_while_executing(ready: Database) -> None:
    request = submit(ready, 1)
    approve(ready, request)
    finish = "UPDATE ledger.transfer_requests SET status = %s, failure_reason = %s,"
    finish += " finished_at = now(), {} WHERE request_id = %s"
    for change in (
        "decided_by = 'lead-choi'",
        "decided_at = decided_at + interval '1 second'",
        "decision_id = gen_random_uuid()",
    ):
        # 길 안의 변경(approved -> executed, failed)에 결정의 열 하나를 함께 바꾼다.
        executing = [(TRANSFER, (request,)), (finish.format(change), ("executed", None, request))]
        failing = (finish.format(change), ("failed", "insufficient_balance", request))
        for role in ("ledger_writer", None):
            assert error_of(ready, role, *executing) == DECISION_FIXED, change
            assert error_of(ready, role, failing) == DECISION_FIXED, change
    assert (status(ready, request), transfers(ready)) == ("approved", 0)
    # 같은 값을 다시 적는 것은 된다.
    same = finish.format("decided_by = decided_by")
    done = [(TRANSFER, (request,)), (same, ("executed", None, request))]
    assert error_of(ready, "ledger_writer", *done) == ""


def test_intake_columns_do_not_change_for_any_role(ready: Database) -> None:
    """접수 역할과 쓰기 역할은 권한이 없다. 관리 역할을 막는 것은 방아쇠뿐이다."""
    request = submit(ready, 1)
    changes = {
        "request_id": "'TRQ-0000000Z'",
        "session_id": "gen_random_uuid()",
        "step_id": "gen_random_uuid()",
        "run_id": "gen_random_uuid()",
        "call_id": "gen_random_uuid()",
        "requested_by": "'fin-lee'",
        "agent": "'other-agent'",
        "from_department": "'영업1팀'",
        "to_department": "'영업1팀'",
        "expense_item": "'해외출장비'",
        "quarter": "'2026-Q3'",
        "amount": "amount + 1",
        "available_at_intake": "available_at_intake + 1",
        "contract_package": "'other'",
        "contract_version": "repeat('b', 64)",
        "requested_at": "requested_at + interval '1 second'",
    }
    # 계약의 접수 열 15개와 requested_at.
    assert set(changes) == {*INTAKE_COLUMNS, "requested_at"}
    for column, value in changes.items():
        # 길 안의 변경(pending -> approved)에 접수의 열 하나를 함께 바꾼다.
        approving = f"UPDATE ledger.transfer_requests SET status = 'approved', {DECIDED},"
        approving += f" {column} = {value} WHERE request_id = %s"
        assert error_of(ready, None, (approving, (request,))) == INTAKE_FIXED, column
        assert ready.denied("ledger_writer", approving, (request,)), column
    assert status(ready, request) == "pending"
    assert error_of(ready, None, (whole("approved"), (request,))) == ""


def test_one_request_has_one_transfer_row(ready: Database) -> None:
    """AC-M3-08의 마지막 막. 승인된 신청에 한 트랜잭션으로 줄 둘을 넣는다.

    둘째 줄을 넣을 때도 신청은 승인된 채라 방아쇠는 지난다. 막는 것은 기본 키뿐이다.
    """
    request = submit(ready, 1)
    approve(ready, request)
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute(TRANSFER, (request,))
        with pytest.raises(UniqueViolation) as caught:
            conn.execute(TRANSFER, (request,))
    assert caught.value.diag.constraint_name == "transfers_pkey"
    assert (status(ready, request), transfers(ready)) == ("approved", 0)


def test_rejection_reason_is_one_short_line(ready: Database) -> None:
    reject = (
        "UPDATE ledger.transfer_requests SET status = 'rejected', decided_by = 'lead-park',"
        " decided_at = now(), decision_id = gen_random_uuid(), rejection_reason = %s"
        " WHERE request_id = %s"
    )
    request = submit(ready, 1)
    for reason in (
        "",
        "가" * 201,
        "첫 줄\n둘째 줄",
        "탭\t",
        "\r",
        "\x01",
        "\x1f",
        "\x7f",
        "\u0085",
        "\u009f",
        "\u2028",
        "\u2029",
    ):
        assert refused(ready, "ledger_writer", CheckViolation, reject, reason, request), repr(
            reason
        )
    assert status(ready, request) == "pending"
    # 글자 200자다. 바이트가 아니다. 한글과 구두점, 경계 바로 밖의 글자는 된다.
    reason = ("가" * 196) + " ~\u00a0\u2027"
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute(reject, (reason, request))
    assert ready.rows("SELECT rejection_reason FROM ledger.transfer_requests") == [(reason,)]


# --- 전용의 줄과 신청의 상태가 어긋나지 않는다


def test_a_transfer_row_cannot_be_committed_without_executed(ready: Database) -> None:
    request = submit(ready, 1)
    approve(ready, request)
    # 줄만 넣고 끝내면 커밋이 거절된다. 줄도 남지 않는다.
    assert refused(ready, "ledger_writer", CheckViolation, TRANSFER, request)
    assert (status(ready, request), transfers(ready)) == ("approved", 0)

    # 줄을 넣은 뒤에는 failed로 바꾸지 못한다.
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute(TRANSFER, (request,))
        with pytest.raises(CheckViolation):
            conn.execute(FINISH, ("failed", "insufficient_balance", request))
    assert (status(ready, request), transfers(ready)) == ("approved", 0)

    # 미뤄 둔 확인을 당겨도 건너뛰어지지 않는다. 그 자리에서 거절될 뿐이다.
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
        with pytest.raises(CheckViolation):
            conn.execute(TRANSFER, (request,))
    with psycopg.connect(ready.url("ledger_writer")) as conn:
        conn.execute(TRANSFER, (request,))
        with pytest.raises(CheckViolation):
            conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    assert (status(ready, request), transfers(ready)) == ("approved", 0)

    execute(ready, request)
    assert (status(ready, request), transfers(ready)) == ("executed", 1)


def test_another_connection_cannot_fail_a_request_that_is_being_executed(ready: Database) -> None:
    """보안 검토가 두 접속으로 재현한 경우(T-083).

    첫 접속이 전용의 줄을 넣고 커밋하기 전에 둘째 접속이 같은 신청을 failed로 바꾼다.
    고치기 전에는 둘째가 먼저 커밋해, 전용의 줄이 있는데 failed인 신청이 남을 수 있었다.
    """
    request = submit(ready, 1)
    approve(ready, request)
    outcome: list[object] = []
    started = threading.Event()

    def second() -> None:
        with psycopg.connect(ready.url("ledger_writer")) as conn:
            started.set()
            try:
                changed = conn.execute(
                    FINISH + " AND status = 'approved'",
                    ("failed", "insufficient_balance", request),
                ).rowcount
                outcome.append(changed)
            except psycopg.Error as error:
                outcome.append(type(error))
                conn.rollback()

    with psycopg.connect(ready.url("ledger_writer")) as first:
        first.execute(TRANSFER, (request,))
        thread = threading.Thread(target=second)
        thread.start()
        assert started.wait(10)
        # 둘째는 첫 접속이 끝날 때까지 기다린다. 먼저 끝나지 못한다.
        thread.join(1.5)
        assert thread.is_alive() and outcome == []
        first.execute(FINISH, ("executed", None, request))
        first.commit()
        thread.join(10)
    assert not thread.is_alive()
    # 둘째는 실행된 신청을 보고 아무 줄도 바꾸지 못했다.
    assert outcome == [0]
    assert (status(ready, request), transfers(ready)) == ("executed", 1)


def test_a_transfer_row_waits_for_a_change_of_its_request(ready: Database) -> None:
    """반대 순서. 둘째 접속이 failed로 바꾸는 중이면 전용의 줄은 그 끝을 보고 거절된다."""
    request = submit(ready, 1)
    approve(ready, request)
    with psycopg.connect(ready.url("ledger_writer")) as failing:
        failing.execute(FINISH, ("failed", "insufficient_balance", request))
        with psycopg.connect(ready.url("ledger_writer")) as inserting:
            # 잠금을 기다린다. 커밋되지 않은 변경을 지나쳐 승인된 줄로 읽지 않는다.
            inserting.execute("SET lock_timeout = '500ms'")
            with pytest.raises(LockNotAvailable):
                inserting.execute(TRANSFER, (request,))
        failing.commit()
    assert refused(ready, "ledger_writer", CheckViolation, TRANSFER, request)
    assert (status(ready, request), transfers(ready)) == ("failed", 0)


# --- 편성에 보이는 값과 되돌리기

# 원장 MCP 서버가 편성을 읽는 문장을 흉내 낸 것이다. 그 문장은 서버의 시험이 본다.
# 여기서는 되돌린 뒤에 전용이 값에 남지 않는 것을 보는 데만 쓴다.
ALLOCATED = (
    "SELECT department, allocated"
    " + coalesce((SELECT sum(amount) FROM ledger.transfers t WHERE (t.to_department,"
    " t.expense_item, t.quarter) = (b.department, b.expense_item, b.quarter)), 0)::bigint"
    " - coalesce((SELECT sum(amount) FROM ledger.transfers t WHERE (t.from_department,"
    " t.expense_item, t.quarter) = (b.department, b.expense_item, b.quarter)), 0)::bigint"
    " FROM ledger.budgets b WHERE expense_item = '국내출장비' AND quarter = '2026-Q4'"
    " AND department IN ('영업2팀', '영업3팀') ORDER BY 1"
)


def snapshot(database: Database) -> dict[str, list[tuple[Any, ...]]]:
    tables = ("budgets", "trips", "expenses", "policies", "transfer_requests", "transfers")
    return {name: database.rows(f"SELECT * FROM ledger.{name} ORDER BY 1, 2") for name in tables}


def test_reset_returns_the_ledger_to_the_start(ready: Database) -> None:
    start = snapshot(ready)
    assert start["transfer_requests"] == start["transfers"] == []
    first, second, _waiting = (submit(ready, number) for number in (1, 2, 3))
    for request in (first, second):
        approve(ready, request)
        execute(ready, request)
    # 실행된 전용만 편성에 보인다. 기다리는 신청은 보이지 않는다. 두 번이면 PRD의 틀린 값이다.
    assert ready.rows(ALLOCATED, "ledger_reader") == [
        ("영업2팀", 5_000_000),
        ("영업3팀", 5_000_000),
    ]
    # 처음의 편성은 그 자리에서 바뀌지 않는다.
    assert snapshot(ready)["budgets"] == start["budgets"]

    for role in ("ledger_reader", "ledger_intake", "ledger_writer", "runtime"):
        assert ready.denied(role, "TRUNCATE ledger.transfers, ledger.transfer_requests")
    result = ready.reset()
    assert (result.returncode, result.stdout) == (0, ""), result.stderr
    assert snapshot(ready) == start
    assert ready.rows(ALLOCATED, "ledger_reader") == [
        ("영업2팀", 6_000_000),
        ("영업3팀", 4_000_000),
    ]
    # 비어 있을 때 다시 불러도 된다. 되돌린 뒤 준비 명령과 새 신청도 된다.
    assert ready.reset().returncode == 0
    assert ready.run().returncode == 0
    submit(ready, 1)


def test_reset_needs_the_admin_role_and_shows_no_secrets(ready: Database) -> None:
    request = submit(ready, 1)

    def run(url: str, *arguments: str) -> tuple[int, str]:
        env = {"PATH": os.environ["PATH"], "DATABASE_ADMIN_URL": url}
        command = [sys.executable, "-m", "aiagenthub_db.reset_transfers", *arguments]
        done = subprocess.run(command, env=env, capture_output=True, text=True)
        assert done.stdout == ""
        assert len(done.stderr.splitlines()) == 1
        for password in ready.passwords.values():
            assert password not in done.stderr
        assert "wrong-password" not in done.stderr
        return done.returncode, done.stderr

    assert run("")[0] == 2
    assert run(ready.admin_url, "--all")[0] == 2
    for role in ("ledger_writer", "ledger_intake", "ledger_reader", "runtime"):
        code, text = run(ready.url(role))
        assert (code, "InsufficientPrivilege" in text) == (4, True), role
    wrong = make_conninfo(ready.admin_url, password="wrong-password")
    assert run(wrong)[0] == 4
    assert run("wrong-password nonsense")[0] == 4
    assert status(ready, request) == "pending"


def test_roles_cannot_use_each_others_tables(ready: Database) -> None:
    request = submit(ready, 1)
    # 읽기 역할은 새 표 둘도 읽고, 쓰지 못한다.
    assert ready.rows("SELECT request_id FROM ledger.transfer_requests", "ledger_reader") == [
        (request,)
    ]
    assert ready.rows("SELECT count(*) FROM ledger.transfers", "ledger_reader") == [(0,)]
    assert ready.denied("ledger_reader", *insert(intake_row(2)))
    assert ready.denied("ledger_reader", APPROVE, ("lead-park", request))
    assert ready.denied("ledger_reader", TRANSFER, (request,))
    assert ready.denied("ledger_reader", "SELECT * FROM ledger.transfer_requests FOR UPDATE")
    # runtime은 원장의 어느 표에도 닿지 못한다.
    assert ready.denied("runtime", "SELECT * FROM ledger.transfer_requests")
    assert ready.denied("runtime", *insert(intake_row(2)))
    assert ready.denied("runtime", APPROVE, ("lead-park", request))
    for role in ("ledger_intake", "ledger_writer"):
        assert ready.denied("runtime", f"SET ROLE {role}")
        assert ready.denied(role, "SELECT * FROM app.sessions")
    # 쓰기 역할은 신청을 넣지 못한다. 접수 역할은 결정하지 못한다.
    assert ready.denied("ledger_writer", *insert(intake_row(2)))
    assert ready.denied("ledger_intake", APPROVE, ("lead-park", request))
