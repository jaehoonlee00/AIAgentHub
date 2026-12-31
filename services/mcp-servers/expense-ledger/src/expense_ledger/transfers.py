"""전용 신청의 접수와 상태 읽기. 표의 모양은 contracts/db/ledger.sql에 있다.

원장의 값은 여기서 바뀌지 않는다. 넣는 것은 신청 줄 하나뿐이다(contracts/tools/README.md).
"""

import secrets
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any, LiteralString

from psycopg import AsyncConnection, errors
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from expense_ledger.config import Settings
from expense_ledger.credentials import Connections, Role, VaultConnections
from expense_ledger.identity import Identity

INTAKE = Role("database/static-creds/ledger-intake", "ledger_intake")
MAX_CONNECTIONS = 5

# Crockford Base32. 숫자와 헷갈리는 I, L, O, U가 없다.
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ID_ATTEMPTS = 3
STATUS_LIMIT = 50
_VALUES = ("from_department", "to_department", "expense_item", "quarter", "amount")

# 넣는 열은 접수 역할이 넣을 수 있는 15개다. 접수한 때와 상태는 DB의 기본값이 정한다.
_INSERT: LiteralString = (
    "INSERT INTO ledger.transfer_requests (request_id, session_id, step_id, run_id, call_id,"
    " requested_by, agent, from_department, to_department, expense_item, quarter, amount,"
    " available_at_intake, contract_package, contract_version)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    " ON CONFLICT (session_id, step_id) DO NOTHING RETURNING request_id"
)
_EXISTING: LiteralString = (
    "SELECT request_id, requested_by, agent, from_department, to_department, expense_item,"
    " quarter, amount, status FROM ledger.transfer_requests"
    " WHERE session_id = %s AND step_id = %s"
)
# 가장 늦게 접수된 50건을 접수한 순서로. 반영됐는지는 상태의 글자가 아니라 전용의 줄로 본다.
_BY_SESSION: LiteralString = (
    "SELECT * FROM (SELECT r.request_id, r.status, r.from_department, r.to_department,"
    " r.expense_item, r.quarter, r.amount, r.requested_at, r.decided_at, r.rejection_reason,"
    " r.failure_reason, EXISTS (SELECT 1 FROM ledger.transfers t"
    " WHERE t.request_id = r.request_id) AS applied"
    " FROM ledger.transfer_requests r WHERE r.session_id = %s"
    " ORDER BY r.requested_at DESC, r.request_id DESC LIMIT %s) latest"
    " ORDER BY requested_at, request_id"
)


class KeyConflictError(Exception):
    """같은 세션의 같은 단계로 이미 접수된 줄이 지금의 호출과 다르다."""


class RefusedError(Exception):
    """DB가 줄을 받지 않았다. 없는 칸이 있거나 두 부서가 같다."""


@dataclass(frozen=True)
class Intake:
    """접수 하나에 드는 것. 신원은 토큰에서, 두 id는 헤더에서, 다섯 값은 도구의 입력에서 온다."""

    identity: Identity
    step_id: str
    call_id: str
    values: dict[str, Any]  # 다섯 값. amount는 정수다
    available: int
    package: str
    version: str


@dataclass(frozen=True)
class Accepted:
    request_id: str
    pending: bool  # 지금도 승인 대기인가. 새로 넣은 줄은 언제나 그렇다
    replayed: bool = False  # 같은 단계의 재호출이라 있던 줄로 답했다


async def _configure(conn: AsyncConnection) -> None:
    await conn.set_autocommit(True)  # 문장마다 바로 커밋한다


def connections(settings: Settings) -> AbstractAsyncContextManager[Connections]:
    """접수 역할의 접속을 빌려주는 것. 자격증명이 오는 곳은 설정이 정한다."""
    if settings.vault is not None:
        return VaultConnections(settings.vault, INTAKE, _configure, MAX_CONNECTIONS)
    assert settings.intake_database_url is not None
    return open_pool(settings.intake_database_url.get_secret_value())


def open_pool(database_url: str) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        database_url,
        kwargs={"connect_timeout": 5},
        min_size=1,
        max_size=MAX_CONNECTIONS,
        timeout=5,
        configure=_configure,
        check=AsyncConnectionPool.check_connection,
        open=False,
    )


def new_request_id() -> str:
    return "TRQ-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))


async def accept(conn: AsyncConnection, intake: Intake) -> Accepted:
    """신청 줄을 넣는다. 같은 (세션, 단계)의 줄이 있으면 넣지 않고 그 줄로 답한다."""
    who = intake.identity
    for _ in range(_ID_ATTEMPTS):
        request_id = new_request_id()
        row = (
            request_id,
            who.session_id,
            intake.step_id,
            who.run_id,
            intake.call_id,
            who.user,
            who.agent,
            *(intake.values[name] for name in _VALUES),
            intake.available,
            intake.package,
            intake.version,
        )
        try:
            cursor = await conn.execute(_INSERT, row)
        except errors.UniqueViolation:
            continue  # 신청 번호가 겹쳤다. 새 번호로 다시 넣는다
        except (errors.ForeignKeyViolation, errors.CheckViolation):
            raise RefusedError from None
        if await cursor.fetchone() is not None:
            return Accepted(request_id, pending=True)
        return await _existing(conn, intake)
    raise RuntimeError("신청 번호를 정하지 못했다")


async def _existing(conn: AsyncConnection, intake: Intake) -> Accepted:
    cursor = await conn.cursor(row_factory=dict_row).execute(
        _EXISTING, (intake.identity.session_id, intake.step_id)
    )
    found = await cursor.fetchone()
    if found is None:
        raise RuntimeError("있던 신청 줄을 읽지 못했다")
    same = (
        found["requested_by"] == intake.identity.user
        and found["agent"] == intake.identity.agent
        and all(found[name] == intake.values[name] for name in _VALUES)
    )
    if not same:
        raise KeyConflictError
    return Accepted(found["request_id"], pending=found["status"] == "pending", replayed=True)


async def of_session(pool: Connections, session_id: str) -> list[dict[str, Any]]:
    """그 세션에서 접수된 신청과 지금의 상태. 읽기 전용 접속의 한 시점에서 읽는다."""
    async with pool.connection() as conn:
        cursor = await conn.cursor(row_factory=dict_row).execute(
            _BY_SESSION, (session_id, STATUS_LIMIT)
        )
        rows = await cursor.fetchall()
    requests = []
    for row in rows:
        request = {
            "request_id": row["request_id"],
            "status": row["status"],
            **{name: row[name] for name in _VALUES},
            "requested_at": row["requested_at"].isoformat(),
            "applied": row["applied"],
        }
        if row["decided_at"] is not None:
            request["decided_at"] = row["decided_at"].isoformat()
        for reason in ("rejection_reason", "failure_reason"):
            if row[reason] is not None:
                request[reason] = row[reason]
        requests.append(request)
    return requests
