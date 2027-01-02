"""신청을 읽고, 결정을 적고, 전용을 원장에 한 번 반영한다.

트랜잭션과 잠금의 순서는 contracts/db/README.md의 "실행 서비스가 쓰는 방법"이 정했다.
누가 승인해도 되는지는 여기서 보지 않는다. 승인 창구가 정책에 물은 뒤에 부른다.
"""

import asyncio
import hashlib
import logging
from collections.abc import AsyncGenerator, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC
from typing import Any, LiteralString
from uuid import UUID

import psycopg
from aiagenthub_context import Package
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from expense_ledger import baseline, ledger
from expense_ledger.credentials import (
    Connections,
    CredentialsUnavailableError,
    Role,
    VaultConnections,
    one_request,
)
from expense_ledger.writer.config import Settings

logger = logging.getLogger("expense_ledger.writer.store")

WRITER = Role("database/static-creds/ledger-writer", "ledger_writer")
MAX_CONNECTIONS = 10

# contracts/common.md의 "M3에서 더하는 것"의 시간 제한. 승인 창구(15초)보다 안쪽이다.
LOCK_SECONDS = 5
STATEMENT_SECONDS = 10
MAX_LISTED = 200
# 한 번에 이어서 마치는 신청의 수. 남은 것은 다음 차례에 한다.
MAX_RESUMED = 200

# 답에 싣는 항목(contracts/approvals/openapi.yaml의 TransferRequest)에서 applied를 뺀 것
FIELDS = (
    "request_id",
    "status",
    "requested_by",
    "agent",
    "session_id",
    "run_id",
    "call_id",
    "from_department",
    "to_department",
    "expense_item",
    "quarter",
    "amount",
    "available_at_intake",
    "contract_package",
    "contract_version",
    "requested_at",
    "decided_by",
    "decided_at",
    "decision_id",
    "rejection_reason",
    "failure_reason",
    "finished_at",
)
_COLUMNS: LiteralString = (
    "r.request_id, r.status, r.requested_by, r.agent, r.session_id, r.run_id, r.call_id,"
    " r.from_department, r.to_department, r.expense_item, r.quarter, r.amount,"
    " r.available_at_intake, r.contract_package, r.contract_version, r.requested_at,"
    " r.decided_by, r.decided_at, r.decision_id, r.rejection_reason, r.failure_reason,"
    " r.finished_at"
)
# 반영됐는지는 상태의 글자가 아니라 전용의 줄로 본다.
_SELECT: LiteralString = (
    "SELECT " + _COLUMNS + ", EXISTS (SELECT 1 FROM ledger.transfers t"
    " WHERE t.request_id = r.request_id) AS applied FROM ledger.transfer_requests r"
)
_ONE: LiteralString = _SELECT + " WHERE r.request_id = %s"
_LISTED: LiteralString = (
    _SELECT + " WHERE r.from_department = ANY(%s) AND r.status = %s"
    " ORDER BY r.requested_at, r.request_id LIMIT %s"
)
_UNFINISHED: LiteralString = (
    _SELECT + " WHERE r.status = 'approved' ORDER BY r.decided_at, r.request_id LIMIT %s"
)
# 쓰기는 모두 조건부다. 바뀐 줄이 없으면 다른 요청이 먼저 바꾼 것이다.
_APPROVE: LiteralString = (
    "UPDATE ledger.transfer_requests r SET status = 'approved', decided_by = %s,"
    " decided_at = now(), decision_id = %s"
    " WHERE r.request_id = %s AND r.status = 'pending' RETURNING " + _COLUMNS
)
_REJECT: LiteralString = (
    "UPDATE ledger.transfer_requests r SET status = 'rejected', decided_by = %s,"
    " decided_at = now(), decision_id = %s, rejection_reason = %s"
    " WHERE r.request_id = %s AND r.status = 'pending' RETURNING " + _COLUMNS
)
_LOCK_CELL: LiteralString = "SELECT pg_advisory_xact_lock(%s)"
_LOCK_REQUEST: LiteralString = (
    "SELECT r.status FROM ledger.transfer_requests r WHERE r.request_id = %s FOR UPDATE"
)
_INSERT_TRANSFER: LiteralString = (
    "INSERT INTO ledger.transfers (request_id, from_department, to_department, expense_item,"
    " quarter, amount, available_before, contract_version)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
)
_EXECUTED: LiteralString = (
    "UPDATE ledger.transfer_requests r SET status = 'executed', finished_at = now()"
    " WHERE r.request_id = %s AND r.status = 'approved' RETURNING " + _COLUMNS
)
_FAILED: LiteralString = (
    "UPDATE ledger.transfer_requests r SET status = 'failed',"
    " failure_reason = 'insufficient_balance', finished_at = now()"
    " WHERE r.request_id = %s AND r.status = 'approved' RETURNING " + _COLUMNS
)
# 결정이 적힌 뒤에 있을 수 있는 상태. 승인은 그사이 재실행이 마쳤을 수 있다.
_AFTER = {"approve": ("approved", "executed", "failed"), "reject": ("rejected",)}
_DB_ERRORS = (psycopg.Error, OSError, TimeoutError)

type Request = dict[str, Any]


class UnavailableError(Exception):
    """DB에서 하지 못했다. 이 호출이 바꾼 것은 없다."""


class NoCredentialsError(UnavailableError):
    """금고에서 자격증명을 받지 못해 DB에 닿지 못했다. UnavailableError와 같은 보장이다.

    승인을 적은 뒤의 실행에서 나면 UnavailableError처럼 다뤄져 부른 쪽에 가지 않는다.
    """


class UnknownError(Exception):
    """커밋을 보낸 뒤 답을 받지 못했다. 반영됐는지 모른다."""


class NotFoundError(Exception):
    pass


class AlreadyDecidedError(Exception):
    """이미 반대로 끝난 신청이다."""


class SelfDecisionError(Exception):
    """결정하는 사람이 신청한 사람이다. DB의 제약도 같은 것을 거절한다."""


def lock_key(cell: ledger.Cell) -> int:
    """보내는 칸의 권고 잠금 키(contracts/db/README.md의 "권고 잠금의 키").

    집행이나 약정을 고치는 쓰기가 생기면 같은 키를 잡아야 한다.
    """
    parts = ("ledger.budgets", *cell)
    digest = hashlib.sha256(b"\x00".join(part.encode("utf-8") for part in parts)).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def shown(request: Request) -> dict[str, Any]:
    """답의 JSON. 시각에는 시간대가, UUID는 줄표가 든 소문자 꼴이 든다."""
    body: dict[str, Any] = {}
    for name in (*FIELDS, "applied"):
        value = request[name]
        if isinstance(value, UUID):
            value = str(value)
        elif name.endswith("_at") and value is not None:
            value = value.astimezone(UTC).isoformat()
        body[name] = value
    return body


async def _configure(conn: AsyncConnection) -> None:
    for name, seconds in (("lock_timeout", LOCK_SECONDS), ("statement_timeout", STATEMENT_SECONDS)):
        await conn.execute("SELECT set_config(%s, %s, false)", (name, f"{seconds}s"))
    await conn.commit()


def connections(settings: Settings) -> AbstractAsyncContextManager[Connections]:
    """쓰기 역할의 접속을 빌려주는 것. 자격증명이 오는 곳은 설정이 정한다."""
    if settings.vault is not None:
        return VaultConnections(settings.vault, WRITER, _configure, MAX_CONNECTIONS)
    assert settings.database_url is not None
    return open_pool(settings.database_url.get_secret_value())


def open_pool(database_url: str) -> AsyncConnectionPool:
    """쓰기 역할의 접속. 트랜잭션은 READ COMMITTED이고 스스로 커밋한다."""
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


def _rolled_back(error: BaseException) -> bool:
    """커밋에 DB가 거절로 답했는가. 제약 위반(23), 직렬화 실패(40001), 교착(40P01)은
    반영되지 않은 것이 확실하다.

    그 밖의 오류(끊김, 서버가 내려감, 40003)는 커밋이 끝난 뒤에 났을 수 있어 모르는 것으로 둔다.
    """
    if not isinstance(error, psycopg.Error):
        return False
    sqlstate = error.sqlstate or ""
    return sqlstate[:2] == "23" or sqlstate in ("40001", "40P01")


class _Transaction:
    def __init__(self, conn: AsyncConnection) -> None:
        self.conn = conn
        self.state = "open"

    async def commit(self) -> None:
        self.state = "committing"
        await self.conn.commit()
        self.state = "committed"


class Transfers:
    def __init__(self, pool: Connections, settings: Settings, package: Package) -> None:
        found = baseline.of(package)
        if found is None:
            raise ValueError("패키지의 계약에 기준 지표의 조항이 없다")
        self._pool = pool
        self._settings = settings
        self._package = package  # 시작할 때 읽은 것. 도는 동안 바뀌지 않는다
        self._metric = found.metric

    @asynccontextmanager
    async def _writing(self, step: str) -> AsyncGenerator[_Transaction]:
        """트랜잭션 하나. 안에서 commit을 부르지 않고 나오면 되돌린다.

        커밋을 보내기 전의 실패는 UnavailableError다. 바뀐 것이 없다.
        커밋을 보낸 뒤의 실패는 DB가 거절한 것이 확실할 때만 그렇고, 아니면 UnknownError다.
        """
        transaction = None
        try:
            async with self._pool.connection() as conn:
                transaction = _Transaction(conn)
                yield transaction
                if transaction.state == "open":
                    await conn.rollback()
        except CredentialsUnavailableError:
            # 접속을 맺기 전이다. 까닭은 credentials.unavailable에 남았다.
            raise NoCredentialsError from None
        except _DB_ERRORS as error:
            state = "open" if transaction is None else transaction.state
            if state == "committed":
                return  # 커밋 뒤의 정리에서 났다. 결과는 이미 정해졌다
            sqlstate = error.sqlstate if isinstance(error, psycopg.Error) else None
            fields = {"step": step, "error_type": type(error).__name__, "sqlstate": sqlstate}
            if state == "committing" and not _rolled_back(error):
                logger.error("writer.commit_unknown", extra=fields)
                raise UnknownError from None
            logger.warning("writer.database_failed", extra=fields)
            raise UnavailableError from None

    async def _pause(self, point: str) -> None:
        if self._settings.pause == point:
            logger.warning("test_pause.waiting", extra={"point": point})
            await asyncio.sleep(self._settings.pause_seconds)

    async def reachable(self) -> bool:
        try:
            async with self._writing("health") as transaction:
                await transaction.conn.execute("SELECT 1")
        except (UnavailableError, UnknownError):
            return False
        return True

    async def read(self, request_id: str) -> Request | None:
        async with self._writing("read") as transaction:
            cursor = transaction.conn.cursor(row_factory=dict_row)
            return await (await cursor.execute(_ONE, (request_id,))).fetchone()

    async def listing(self, departments: Sequence[str], status: str) -> list[Request]:
        """보내는 부서가 departments 가운데 하나이고 상태가 status인 신청. 접수한 순서다."""
        async with self._writing("list") as transaction:
            cursor = transaction.conn.cursor(row_factory=dict_row)
            await cursor.execute(_LISTED, (list(departments), status, MAX_LISTED))
            return await cursor.fetchall()

    async def approve(self, request_id: str, decided_by: str, decision_id: UUID) -> Request:
        """승인을 적고 이어서 실행한다. 돌려주는 것은 지금의 신청이다.

        승인을 이 호출이 적었으면 그 뒤로는 UnavailableError를 내지 않는다.
        그 오류는 "바뀐 것이 없다"는 뜻으로 부른 쪽에 가기 때문이다.
        """
        with one_request():
            return await self._approve(request_id, decided_by, decision_id)

    async def _approve(self, request_id: str, decided_by: str, decision_id: UUID) -> Request:
        request = await self._existing(request_id)
        recorded = False
        if request["status"] == "pending":
            if request["requested_by"] == decided_by:
                raise SelfDecisionError
            values = (decided_by, decision_id, request_id)
            request, recorded = await self._record("approve", _APPROVE, values)
            if recorded:
                logger.info(
                    "writer.approved",
                    extra={"request_id": request_id, "decision_id": str(decision_id)},
                )
        if request["status"] == "rejected":
            raise AlreadyDecidedError
        if request["status"] == "approved":
            request = await self._finish(request, recorded)
        return request

    async def reject(
        self, request_id: str, decided_by: str, decision_id: UUID, reason: str
    ) -> Request:
        with one_request():
            return await self._reject(request_id, decided_by, decision_id, reason)

    async def _reject(
        self, request_id: str, decided_by: str, decision_id: UUID, reason: str
    ) -> Request:
        request = await self._existing(request_id)
        if request["status"] == "pending":
            if request["requested_by"] == decided_by:
                raise SelfDecisionError
            values = (decided_by, decision_id, reason, request_id)
            request, recorded = await self._record("reject", _REJECT, values)
            if recorded:
                logger.info(
                    "writer.rejected",
                    extra={"request_id": request_id, "decision_id": str(decision_id)},
                )
        if request["status"] != "rejected":
            raise AlreadyDecidedError
        return request

    async def _existing(self, request_id: str) -> Request:
        request = await self.read(request_id)
        if request is None:
            raise NotFoundError
        return request

    async def _record(
        self, step: str, statement: LiteralString, values: tuple[Any, ...]
    ) -> tuple[Request, bool]:
        """결정을 적는 트랜잭션 하나. 지금의 신청과, 이 호출이 적었는지를 돌려준다."""
        decision_id, request_id = values[1], values[-1]
        changed = None
        try:
            async with self._writing(step) as transaction:
                cursor = transaction.conn.cursor(row_factory=dict_row)
                changed = await (await cursor.execute(statement, values)).fetchone()
                if changed is not None:
                    await transaction.commit()
        except UnknownError:
            # 커밋됐는지 모른다. 신청을 다시 읽어 답한다. 아직 pending으로 보이면
            # 커밋이 끝나지 않은 것일 수도 있으므로 "바뀐 것이 없다"고 답하지 않는다.
            current = await self._reread(request_id)
            if current is None or current["status"] == "pending":
                raise
            # 결정마다 id가 새 값이다. 적힌 결정의 id가 이 호출의 것이고 상태도 이 단계에서
            # 나오는 것이면 그 커밋은 됐고 이 호출이 적은 것이다. 그 뒤로는 "바뀐 것이 없다"고
            # 답하지 않는다. id만 보면 같은 id로 온 반대 결정을 이 호출의 것으로 친다.
            recorded = current["decision_id"] == decision_id and current["status"] in _AFTER[step]
            return current, recorded
        if changed is not None:
            # 결정 전의 신청에는 전용의 줄이 없다. DB가 그렇게 지킨다.
            return changed | {"applied": False}, True
        # 바뀐 줄이 없다. 그사이 다른 요청이 결정했다.
        return await self._existing(request_id), False

    async def _reread(self, request_id: str) -> Request | None:
        """모르는 일이 있은 뒤에 읽는다. 읽지 못해도 UnavailableError로 답하지 않게 한다."""
        try:
            return await self.read(request_id)
        except UnavailableError:
            raise UnknownError from None

    async def _finish(self, request: Request, recorded: bool) -> Request:
        """approved인 신청의 실행을 마치고 지금의 신청을 돌려준다."""
        request_id = request["request_id"]
        try:
            done = await self.execute(request)
        except UnknownError:
            current = await self._reread(request_id)
            if current is None or current["status"] == "approved":
                raise  # 커밋이 아직 끝나지 않은 것일 수 있다
            return current
        except UnavailableError:
            # 실행을 마치지 못했다. 승인은 남아 있고 다음 재실행이 마친다.
            try:
                return await self._existing(request_id)
            except UnavailableError:
                if not recorded:
                    raise  # 이 호출이 바꾼 것이 없다
                # 방금 적은 승인이다. 실행하는 트랜잭션은 되돌려졌다.
                return request
        if done is not None:
            return done
        # 다른 실행(같은 승인의 재요청이나 재실행)이 먼저 마쳤다.
        try:
            return await self._existing(request_id)
        except UnavailableError:
            if recorded:
                raise UnknownError from None
            raise

    async def execute(self, request: Request) -> Request | None:
        """승인된 전용을 원장에 반영한다. 바뀐 신청을 돌려준다.

        잠근 뒤에 보니 approved가 아니면 아무것도 하지 않고 None을 돌려준다.
        커밋이 성공한 뒤에만 실행됐다고 답한다.
        """
        request_id = request["request_id"]
        cell = (request["from_department"], request["expense_item"], request["quarter"])
        amount = request["amount"]
        await self._pause("before_execute")
        async with self._writing("execute") as transaction:
            conn = transaction.conn
            # 보내는 칸의 잠금이 신청 줄의 잠금보다 먼저다. 순서를 바꾸면 교착이 된다.
            await conn.execute(_LOCK_CELL, (lock_key(cell),))
            locked = await (await conn.execute(_LOCK_REQUEST, (request_id,))).fetchone()
            if locked is None or locked[0] != "approved":
                return None
            # 잠근 뒤의 새 문장이라 앞선 실행이 커밋한 전용이 보인다.
            try:
                available = await baseline.read(conn, self._package, self._metric, cell)
            except baseline.NoBaselineError as error:
                logger.error(
                    "writer.baseline_failed",
                    extra={"request_id": request_id, "error_type": type(error).__name__},
                )
                raise UnavailableError from None
            applied = available >= amount
            if applied:
                row = (
                    request_id,
                    request["from_department"],
                    request["to_department"],
                    request["expense_item"],
                    request["quarter"],
                    amount,
                    available,
                    self._package.version,
                )
                await conn.execute(_INSERT_TRANSFER, row)
            cursor = conn.cursor(row_factory=dict_row)
            statement = _EXECUTED if applied else _FAILED
            changed = await (await cursor.execute(statement, (request_id,))).fetchone()
            if changed is None:
                raise RuntimeError("잠근 신청 줄이 바뀌지 않았다")
            await self._pause("before_commit")
            await transaction.commit()
        logger.info(
            "writer.executed" if applied else "writer.execution_failed",
            extra={"request_id": request_id},
        )
        await self._pause("after_commit")
        return changed | {"applied": applied}

    async def resume(self) -> None:
        """approved로 남은 신청의 실행을 마친다. 사람이 다시 승인하지 않는다."""
        try:
            async with self._writing("resume") as transaction:
                cursor = transaction.conn.cursor(row_factory=dict_row)
                unfinished = await (await cursor.execute(_UNFINISHED, (MAX_RESUMED,))).fetchall()
        except UnavailableError:
            return
        for request in unfinished:
            logger.info("writer.resuming", extra={"request_id": request["request_id"]})
            try:
                await self.execute(request)
            except (UnavailableError, UnknownError):
                continue  # 다음 차례에 다시 본다
            except Exception as error:
                # 신청 하나의 뜻밖의 실패가 뒤의 신청을 막지 않게 한다. 예외의 글은 남기지 않는다.
                extra = {"request_id": request["request_id"], "error_type": type(error).__name__}
                logger.error("writer.resume_failed", extra=extra)
