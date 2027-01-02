"""세션, 실행, 이벤트의 저장(contracts/db/app.sql).

세션의 이벤트는 실행을 맡은 이 프로세스만 쓴다. 그래서 seq는 마지막 번호에 1을 더한다.
"""

import math
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from aiagenthub_api.identity import Caller
from aiagenthub_api.problems import Problem

type Connection = AsyncConnection[DictRow]
type Pool = AsyncConnectionPool[Connection]

LISTED = 50  # 목록 하나의 상한(contracts/api/openapi.yaml의 SessionList)

# 세션마다 가장 최근 실행의 상태와 첫 질문을 붙인다.
# 세션은 첫 실행과 한 트랜잭션으로 만들어져 실행이 없는 세션은 없다.
_LIST = """
SELECT s.session_id, s.created_by, s.created_at, latest.status, latest.started_at AS last_run_at,
  (SELECT r.message FROM app.runs r WHERE r.session_id = s.session_id
   ORDER BY r.started_at LIMIT 1) AS first_message
FROM app.sessions s CROSS JOIN LATERAL
  (SELECT r.status, r.started_at FROM app.runs r WHERE r.session_id = s.session_id
   ORDER BY r.started_at DESC LIMIT 1) latest
"""
_NEWEST_FIRST = " ORDER BY latest.started_at DESC, s.session_id LIMIT %s"
_OWN = _LIST + "WHERE s.created_by = %s" + _NEWEST_FIRST
_OTHERS = (
    _LIST
    + "WHERE s.created_by <> %s AND latest.status IN ('interrupted', 'failed')"
    + _NEWEST_FIRST
)


@dataclass(frozen=True)
class Run:
    """시작한 실행 하나."""

    session_id: UUID
    run_id: UUID
    message_id: UUID  # 질문으로 시작한 실행의 run_id
    message: str
    agent_id: str
    subject: str


async def _check(conn: Connection) -> None:
    """끊긴 연결을 내주지 않게 한다. DB를 다시 띄워도 이 프로세스는 이어서 돈다."""
    await conn.execute("")


def open_pool(database_url: str) -> Pool:
    return AsyncConnectionPool(
        database_url,
        connection_class=AsyncConnection[DictRow],
        kwargs={"row_factory": dict_row, "connect_timeout": 5},
        min_size=1,
        max_size=10,
        timeout=10,
        check=_check,
        open=False,
    )


class Store:
    def __init__(self, pool: Pool) -> None:
        self._pool = pool

    async def ping(self) -> None:
        async with self._pool.connection(timeout=2) as conn:
            await conn.execute("SELECT 1")

    async def create_session(self, agent_id: str, user: str, message: str) -> Run:
        run_id = uuid4()
        run = Run(uuid4(), run_id, run_id, message, agent_id, user)
        async with self._pool.connection() as conn:
            await conn.execute(
                "INSERT INTO app.sessions (session_id, agent_id, created_by) VALUES (%s, %s, %s)",
                (run.session_id, agent_id, user),
            )
            await _insert_run(conn, run, requested_by=user)
        return run

    async def add_message(self, session_id: UUID, caller: Caller, message: str) -> Run:
        async with self._pool.connection() as conn:
            latest = await _lock_latest_run(conn, session_id, caller, owner_only=True)
            if latest["status"] != "completed":
                raise Problem("resume_required")
            run_id = uuid4()
            run = Run(session_id, run_id, run_id, message, latest["agent_id"], caller.name)
            await _insert_run(conn, run, requested_by=caller.name)
        return run

    async def resume(self, session_id: UUID, caller: Caller) -> Run:
        async with self._pool.connection() as conn:
            latest = await _lock_latest_run(conn, session_id, caller)
            if latest["status"] == "completed":
                raise Problem("nothing_to_resume")
            run = Run(
                session_id,
                uuid4(),
                latest["resumes_run_id"] or latest["run_id"],
                latest["message"],
                latest["agent_id"],
                latest["subject"],
            )
            await _insert_run(conn, run, requested_by=caller.name)
        return run

    async def append(self, run: Run, type: str, data: dict[str, Any]) -> None:
        """실행이 낸 이벤트 하나를 저장한다."""
        async with self._pool.connection() as conn:
            await _insert_event(conn, run.session_id, run.run_id, type, data)
            if type == "run.started":
                await conn.execute(
                    "UPDATE app.runs SET trace_id = %s WHERE run_id = %s",
                    (data["trace_id"], run.run_id),
                )

    async def finish(self, run: Run, status: str, error_code: str | None = None) -> None:
        async with self._pool.connection() as conn:
            await _finish(conn, run.session_id, run.run_id, status, error_code)

    async def interrupt_leftovers(self) -> list[tuple[UUID, UUID]]:
        """앞선 프로세스가 running으로 남긴 실행을 모두 중단으로 바꾼다."""
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT session_id, run_id FROM app.runs WHERE status = 'running'"
            )
            leftovers = [(row["session_id"], row["run_id"]) for row in await cursor.fetchall()]
            for session_id, run_id in leftovers:
                await _finish(conn, session_id, run_id, "interrupted", None)
        return leftovers

    async def sessions(self, caller: Caller) -> tuple[list[DictRow], list[DictRow] | None]:
        """자기가 만든 세션과, 운영자면 남의 중단되거나 실패한 세션. 운영자가 아니면 None이다.

        둘을 한 시점에서 읽는다. 누구의 것인지는 확인된 신원에서만 온다(ADR-T128-04).
        """
        async with self._pool.connection() as conn:
            await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            own = await (await conn.execute(_OWN, (caller.name, LISTED))).fetchall()
            if not caller.is_operator:
                return own, None
            return own, await (await conn.execute(_OTHERS, (caller.name, LISTED))).fetchall()

    async def session(
        self, session_id: UUID, caller: Caller
    ) -> tuple[DictRow, list[DictRow], list[DictRow]]:
        """세션과, 시작한 순서로 늘어놓은 실행, 성공한 도구 호출의 이벤트(저장한 순서).

        실행에는 마지막 답(answer)이 붙는다. 셋을 한 시점에서 읽는다.
        """
        async with self._pool.connection() as conn:
            await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            session = await _session(conn, session_id, caller)
            cursor = await conn.execute(
                "SELECT r.*, CASE WHEN r.status = 'completed' THEN"
                "  (SELECT e.data ->> 'text' FROM app.events e"
                "   WHERE e.session_id = r.session_id AND e.run_id = r.run_id"
                "   AND e.type = 'message.assistant' ORDER BY e.seq DESC LIMIT 1) END AS answer"
                " FROM app.runs r WHERE r.session_id = %s ORDER BY r.started_at",
                (session_id,),
            )
            runs = await cursor.fetchall()
            cursor = await conn.execute(
                "SELECT run_id, data FROM app.events WHERE session_id = %s"
                " AND type = 'tool.completed' AND data ->> 'status' = 'ok' ORDER BY seq",
                (session_id,),
            )
            return session, runs, await cursor.fetchall()

    async def require_session(self, session_id: UUID, caller: Caller) -> None:
        async with self._pool.connection() as conn:
            await _session(conn, session_id, caller)

    async def events_after(self, session_id: UUID, seq: int, limit: int = 200) -> list[DictRow]:
        async with self._pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT seq, run_id, type, at, data FROM app.events"
                " WHERE session_id = %s AND seq > %s ORDER BY seq LIMIT %s",
                (session_id, seq, limit),
            )
            return await cursor.fetchall()


async def _session(conn: Connection, session_id: UUID, caller: Caller) -> DictRow:
    """볼 수 없는 세션은 없는 세션과 같은 답이다. 있는지를 알려 주지 않는다."""
    cursor = await conn.execute("SELECT * FROM app.sessions WHERE session_id = %s", (session_id,))
    session = await cursor.fetchone()
    if session is None or not caller.can_see(session["created_by"]):
        raise Problem("session_not_found")
    return session


async def _lock_latest_run(
    conn: Connection, session_id: UUID, caller: Caller, *, owner_only: bool = False
) -> DictRow:
    """가장 최근 실행을 읽는다. 같은 세션에서 실행을 시작하려는 다른 요청은 기다리게 한다."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"app.sessions/{session_id}",)
    )
    session = await _session(conn, session_id, caller)
    if owner_only and not caller.can_write(session["created_by"]):
        raise Problem("not_session_owner")
    cursor = await conn.execute(
        "SELECT * FROM app.runs WHERE session_id = %s ORDER BY started_at DESC LIMIT 1",
        (session_id,),
    )
    latest = await cursor.fetchone()
    assert latest is not None  # 세션은 첫 실행과 한 트랜잭션으로 만든다
    if latest["status"] == "running":
        raise Problem("run_in_progress")
    return {**latest, "agent_id": session["agent_id"]}


async def _insert_run(conn: Connection, run: Run, *, requested_by: str) -> None:
    resumed = run.message_id != run.run_id
    try:
        await conn.execute(
            "INSERT INTO app.runs"
            " (run_id, session_id, resumes_run_id, message, subject, requested_by)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (
                run.run_id,
                run.session_id,
                run.message_id if resumed else None,
                run.message,
                run.subject,
                requested_by,
            ),
        )
    except UniqueViolation:
        # one_running_run_per_session. 잠금을 거치지 않은 쓰기가 있어도 DB가 막는다.
        raise Problem("run_in_progress") from None
    if not resumed:
        data = {"text": run.message, "user": run.subject}
        await _insert_event(conn, run.session_id, run.run_id, "message.user", data)


async def _insert_event(
    conn: Connection, session_id: UUID, run_id: UUID, type: str, data: dict[str, Any]
) -> None:
    await conn.execute(
        "INSERT INTO app.events (session_id, seq, run_id, type, data)"
        " SELECT %(session)s, coalesce(max(seq), 0) + 1, %(run)s, %(type)s, %(data)s"
        " FROM app.events WHERE session_id = %(session)s",
        {"session": session_id, "run": run_id, "type": type, "data": Jsonb(_storable(data))},
    )


async def _finish(
    conn: Connection, session_id: UUID, run_id: UUID, status: str, error_code: str | None
) -> None:
    cursor = await conn.execute(
        "UPDATE app.runs SET status = %s, error_code = %s, finished_at = clock_timestamp()"
        " WHERE run_id = %s AND status = 'running'",
        (status, error_code, run_id),
    )
    if cursor.rowcount != 1:
        raise RuntimeError("이미 끝난 실행이다")
    data = {} if error_code is None else {"error_code": error_code}
    await _insert_event(conn, session_id, run_id, f"run.{status}", data)


def _storable(value: Any) -> Any:
    """PostgreSQL의 jsonb가 받지 않는 값을 바꾼다.

    NUL과 짝 없는 서로게이트는 U+FFFD로, NaN과 무한대는 null로 바꾼다.
    모델이 만든 값에 섞일 수 있고, 그대로 두면 이벤트를 저장하지 못해 실행이 실패한다.
    """
    if isinstance(value, str):
        text = value.replace("\0", "\ufffd")
        return "".join("\ufffd" if "\ud800" <= c <= "\udfff" else c for c in text)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {_storable(k): _storable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_storable(v) for v in value]
    return value
