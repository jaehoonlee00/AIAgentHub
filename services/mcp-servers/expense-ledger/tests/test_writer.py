"""실행 서비스를 프로세스로 띄우고 진짜 PostgreSQL에서 HTTP로 확인한다.

보는 것은 한 번만 실행되는지다(AC-M3-08, 09, 12, 13). 죽이는 자리는 TEST_WRITER_PAUSE로 정한다.
신청 줄은 접수 도구 대신 관리 역할로 넣는다. 접수는 test_server.py가 본다.
"""

import asyncio
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
import yaml
from aiagenthub_context import load_packages
from expense_ledger import baseline
from expense_ledger.writer import store
from jsonschema import Draft202012Validator
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[4]
PACKAGES = ROOT / "packages/context"
PACKAGE = load_packages(PACKAGES)["finance-budget"]
_BASELINE = baseline.of(PACKAGE)
assert _BASELINE is not None
METRIC = _BASELINE.metric
API = yaml.safe_load((ROOT / "contracts/approvals/openapi.yaml").read_text("utf-8"))

ITEM, QUARTER = "국내출장비", "2026-Q4"
SENDER, RECEIVER, OTHER = "영업2팀", "영업3팀", "영업1팀"
SENDER_CELL = (SENDER, ITEM, QUARTER)
# 보내는 칸에서 쓸 수 있는 금액. 6,000,000에서 지출 2,100,000을 뺀 값이다(시연의 T1과 같다).
AVAILABLE = 3_900_000
BASE = "/v1/transfer-requests"
JSON = {"Content-Type": "application/json"}
REASON = "사유의-글-7d1e 다음 분기에 다시"

# db/src/aiagenthub_db/grants.sql의 ledger_writer와 같은 권한
WRITER_GRANTS = (
    "GRANT USAGE ON SCHEMA ledger TO {role};"
    " GRANT SELECT ON ALL TABLES IN SCHEMA ledger TO {role};"
    " GRANT UPDATE (status, decided_by, decided_at, decision_id, rejection_reason,"
    " failure_reason, finished_at) ON ledger.transfer_requests TO {role};"
    " GRANT INSERT ON ledger.transfers TO {role}"
)
# contracts/db/README.md의 "권고 잠금의 키"에 적힌 SQL. 코드의 키와 같은지 시험이 본다.
LOCK_KEY_SQL = (
    "SELECT ('x' || encode(substring(sha256(convert_to('ledger.budgets', 'UTF8') || '\\x00'::bytea"
    " || convert_to(%s, 'UTF8') || '\\x00'::bytea || convert_to(%s, 'UTF8') || '\\x00'::bytea"
    " || convert_to(%s, 'UTF8')) from 1 for 8), 'hex'))::bit(64)::bigint"
)


def _resolved(node: Any) -> Any:
    """openapi.yaml 안의 $ref를 풀어 JSON 스키마 하나로 만든다."""
    if isinstance(node, dict):
        if "$ref" in node:
            name = node["$ref"].removeprefix("#/components/schemas/")
            rest = {key: _resolved(value) for key, value in node.items() if key != "$ref"}
            return {**_resolved(API["components"]["schemas"][name]), **rest}
        return {key: _resolved(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_resolved(item) for item in node]
    return node


STORED = Draft202012Validator(
    _resolved(API["components"]["schemas"]["TransferRequest"]),
    format_checker=Draft202012Validator.FORMAT_CHECKER,
)


class Database:
    """시험마다의 원장. 관리 역할로 신청을 넣고 결과를 읽는다."""

    def __init__(self, admin: str, writer: str, password: str) -> None:
        self.admin = admin
        self.writer = writer
        self.password = password

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self.admin, autocommit=True)

    def reset(self) -> None:
        # 떠 있는 실행 서비스가 두 표를 읽는 중이면 비우기와 잠금의 순서가 엇갈려
        # PostgreSQL이 한쪽을 끊을 수 있다. 끊긴 쪽이 여기면 다시 한다.
        for _ in range(5):
            try:
                with self.connect() as conn:
                    conn.execute("TRUNCATE ledger.transfers, ledger.transfer_requests")
            except psycopg.errors.DeadlockDetected:
                continue
            return
        raise AssertionError("원장을 비우지 못했다")

    def submit(
        self,
        amount: int = 500_000,
        sender: str = SENDER,
        receiver: str = RECEIVER,
        requested_by: str = "fin-kim",
    ) -> str:
        """승인 대기인 신청 하나. 접수 도구가 넣는 열 15개만 넣는다."""
        request_id = "TRQ-" + "".join(
            secrets.choice("0123456789ABCDEFGHJKMNPQRSTVWXYZ") for _ in "12345678"
        )
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO ledger.transfer_requests (request_id, session_id, step_id, run_id,"
                " call_id, requested_by, agent, from_department, to_department, expense_item,"
                " quarter, amount, available_at_intake, contract_package, contract_version)"
                " VALUES (%s, %s, %s, %s, %s, %s, 'expense-agent', %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    request_id,
                    uuid.uuid4(),
                    uuid.uuid4(),
                    uuid.uuid4(),
                    uuid.uuid4(),
                    requested_by,
                    sender,
                    receiver,
                    ITEM,
                    QUARTER,
                    amount,
                    AVAILABLE,
                    PACKAGE.id,
                    "ab" * 32,
                ),
            )
        return request_id

    def row(self, request_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            cursor = conn.cursor(row_factory=dict_row).execute(
                "SELECT * FROM ledger.transfer_requests WHERE request_id = %s", (request_id,)
            )
            found = cursor.fetchone()
        assert found is not None
        return found

    def transfers(self, request_id: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            cursor = conn.cursor(row_factory=dict_row).execute(
                "SELECT * FROM ledger.transfers WHERE %s::text IS NULL OR request_id = %s"
                " ORDER BY executed_at",
                (request_id, request_id),
            )
            return cursor.fetchall()

    async def available(self, cell: tuple[str, str, str] = SENDER_CELL) -> int:
        """계약의 기준 지표를 지금의 원장에서 계산한다. 접수와 실행이 쓰는 것과 같은 코드다."""
        async with await psycopg.AsyncConnection.connect(self.admin) as conn:
            return await baseline.read(conn, PACKAGE, METRIC, cell)

    def wait_for(self, request_id: str, status: str, seconds: float = 20) -> dict[str, Any]:
        deadline = time.monotonic() + seconds
        while True:
            row = self.row(request_id)
            if row["status"] == status:
                return row
            assert time.monotonic() < deadline, row["status"]
            time.sleep(0.1)


def _fill(conn: psycopg.Connection) -> None:
    conn.cursor().executemany(
        "INSERT INTO ledger.budgets VALUES (%s, %s, %s, %s)",
        [
            (SENDER, ITEM, QUARTER, 6_000_000),
            (RECEIVER, ITEM, QUARTER, 4_000_000),
            (OTHER, ITEM, QUARTER, 6_000_000),
        ],
    )
    conn.execute(
        "INSERT INTO ledger.trips VALUES ('TR-201', '대전 고객사 방문', %s, %s, %s, 0)",
        SENDER_CELL,
    )
    conn.execute(
        "INSERT INTO ledger.expenses VALUES"
        " ('TR-201-1', 'TR-201', '2026-11-04', 'transport', 2100000, NULL)"
    )


@pytest.fixture(scope="module")
def created() -> Iterator[Database]:
    admin = os.environ["TEST_DATABASE_ADMIN_URL"]
    name = f"writer_{secrets.token_hex(4)}"
    password = secrets.token_hex(16)
    identifier = sql.Identifier(name)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(identifier))
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(identifier, sql.Literal(password))
        )
    try:
        with psycopg.connect(make_conninfo(admin, dbname=name)) as conn:
            conn.execute((ROOT / "contracts/db/ledger.sql").read_bytes())
            _fill(conn)
            conn.execute(sql.SQL(WRITER_GRANTS).format(role=identifier))
        yield Database(
            make_conninfo(admin, dbname=name),
            make_conninfo(admin, dbname=name, user=name, password=password),
            password,
        )
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(identifier))
            conn.execute(sql.SQL("DROP ROLE {}").format(identifier))


@pytest.fixture
def db(created: Database) -> Database:
    created.reset()
    return created


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Writer:
    def __init__(self, directory: Path, database_url: str, **env: str) -> None:
        self.output = directory / f"log-{secrets.token_hex(4)}"
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        with open(self.output, "wb") as output:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "expense_ledger.writer", "--port", str(self.port)],
                cwd=directory,
                env={
                    "PATH": os.environ["PATH"],
                    "LEDGER_CREDENTIALS_SOURCE": "env",
                    "LEDGER_WRITER_DATABASE_URL": database_url,
                    "CONTEXT_PACKAGES_DIR": str(PACKAGES),
                    "CONTEXT_PACKAGE": PACKAGE.id,
                    **env,
                },
                stdout=output,
                stderr=subprocess.STDOUT,
            )

    def __enter__(self) -> "Writer":
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and self.process.poll() is None:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    return self
            time.sleep(0.05)
        self.process.kill()
        raise AssertionError(self.output.read_text("utf-8"))

    def __exit__(self, *_: object) -> None:
        self.kill()

    def kill(self) -> None:
        """정리할 틈을 주지 않고 죽인다."""
        self.process.kill()
        self.process.wait()

    def text(self) -> str:
        return self.output.read_text("utf-8")

    def lines(self) -> list[dict[str, Any]]:
        """모든 줄이 JSON이어야 한다."""
        return [json.loads(line) for line in self.text().splitlines()]

    def events(self, event: str) -> list[dict[str, Any]]:
        return [line for line in self.lines() if line["event"] == event]

    def wait_for_pause(self, point: str, seconds: float = 20) -> None:
        deadline = time.monotonic() + seconds
        while not any(line["point"] == point for line in self.events("test_pause.waiting")):
            assert time.monotonic() < deadline, self.text()
            time.sleep(0.05)


class _Shared:
    """여러 시험이 함께 쓰는 실행 서비스 하나. 혼자 돌아야 하는 시험 앞에서는 내린다."""

    def __init__(self, directory: Path, database_url: str) -> None:
        self._directory = directory
        self._database_url = database_url
        self._writer: Writer | None = None

    def running(self) -> Writer:
        if self._writer is None:
            self._writer = Writer(self._directory, self._database_url).__enter__()
        return self._writer

    def stop(self) -> None:
        if self._writer is not None:
            self._writer.kill()
            self._writer = None


@pytest.fixture(scope="module")
def _shared(created: Database, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Shared]:
    holder = _Shared(tmp_path_factory.mktemp("writer"), created.writer)
    yield holder
    holder.stop()


@pytest.fixture
def shared(_shared: _Shared) -> Writer:
    return _shared.running()


@pytest.fixture
def alone(_shared: _Shared) -> None:
    """이 시험이 띄우는 실행 서비스만 그 DB에 붙게 한다.

    함께 쓰는 것이 떠 있으면 그것의 재실행(30초마다)이 죽여 둔 신청을 먼저 마칠 수 있다.
    """
    _shared.stop()


@asynccontextmanager
async def http(writer: Writer, timeout: float = 30) -> AsyncGenerator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=writer.url, timeout=timeout, trust_env=False) as client:
        yield client


def decision(decided_by: Any = "lead-park", **more: Any) -> dict[str, Any]:
    return {"decided_by": decided_by, "decision_id": str(uuid.uuid4()), **more}


async def post(
    writer: Writer, request_id: str, action: str, body: Any, timeout: float = 30
) -> httpx.Response:
    async with http(writer, timeout) as client:
        return await client.post(f"{BASE}/{request_id}/{action}", json=body)


async def approve(writer: Writer, request_id: str, decided_by: str = "lead-park") -> httpx.Response:
    return await post(writer, request_id, "approve", decision(decided_by))


async def get(writer: Writer, path: str, **params: Any) -> httpx.Response:
    async with http(writer) as client:
        return await client.get(path, params=params)


def stored(response: httpx.Response) -> dict[str, Any]:
    """200의 본문. 계약의 TransferRequest에 맞아야 한다."""
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    STORED.validate(body)
    return body


def refused(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert (body["status"], body["code"]) == (status, code)
    assert {"type", "title"} <= body.keys()


# 읽기


async def test_reads_one_request_the_way_the_desk_expects(shared: Writer, db: Database) -> None:
    request_id = db.submit()
    body = stored(await get(shared, f"{BASE}/{request_id}"))
    row = db.row(request_id)
    assert body == {
        "request_id": request_id,
        "status": "pending",
        "requested_by": "fin-kim",
        "agent": "expense-agent",
        "session_id": str(row["session_id"]),
        "run_id": str(row["run_id"]),
        "call_id": str(row["call_id"]),
        "from_department": SENDER,
        "to_department": RECEIVER,
        "expense_item": ITEM,
        "quarter": QUARTER,
        "amount": 500_000,
        "available_at_intake": AVAILABLE,
        "contract_package": PACKAGE.id,
        "contract_version": "ab" * 32,
        "requested_at": body["requested_at"],
        "decided_by": None,
        "decided_at": None,
        "decision_id": None,
        "rejection_reason": None,
        "failure_reason": None,
        "finished_at": None,
        "applied": False,
    }
    # 승인 창구가 답을 받아들이는 바로 그 검사다(services/approvals의 ledger.py).
    from aiagenthub_approvals.ledger import TransferRequest

    TransferRequest.model_validate(body)
    executed = stored(await approve(shared, request_id))
    TransferRequest.model_validate(executed)


async def test_missing_and_malformed_requests(shared: Writer, db: Database) -> None:
    refused(await get(shared, f"{BASE}/TRQ-00000000"), 404, "request_not_found")
    for bad in ("TRQ-0000000", "TRQ-0000000I", "trq-00000000", "TRQ-00000000%0A", "1"):
        refused(await get(shared, f"{BASE}/{bad}"), 400, "invalid_request")
        refused(await post(shared, bad, "approve", decision()), 400, "invalid_request")
    refused(await post(shared, "TRQ-00000000", "approve", decision()), 404, "request_not_found")
    body = decision(reason="없는 신청")
    refused(await post(shared, "TRQ-00000000", "reject", body), 404, "request_not_found")
    refused(await get(shared, "/v1/nothing"), 404, "not_found")
    refused(await get(shared, f"{BASE}/TRQ-00000000/approve"), 405, "method_not_allowed")


async def test_lists_only_the_asked_departments_and_status(shared: Writer, db: Database) -> None:
    first = db.submit(amount=1)
    second = db.submit(amount=2)
    other = db.submit(amount=3, sender=OTHER, receiver=SENDER)
    rejected = db.submit(amount=4)
    refusal = decision(reason=REASON)
    stored(await post(shared, rejected, "reject", refusal))

    async def listed(*departments: str, status: str = "pending") -> list[str]:
        response = await get(shared, BASE, from_department=list(departments), status=status)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body.keys() == {"requests"}
        for item in body["requests"]:
            STORED.validate(item)
        return [item["request_id"] for item in body["requests"]]

    assert await listed(SENDER) == [first, second]  # 접수한 순서
    assert await listed(OTHER) == [other]
    assert await listed(SENDER, OTHER) == [first, second, other]
    assert await listed(SENDER, status="rejected") == [rejected]
    assert await listed(RECEIVER) == []
    assert await listed("없는 부서") == []

    refused(await get(shared, BASE, status="pending"), 400, "invalid_request")
    refused(await get(shared, BASE, from_department=SENDER), 400, "invalid_request")
    refused(await get(shared, BASE, from_department=SENDER, status="done"), 400, "invalid_request")
    both = {"from_department": SENDER, "status": ["pending", "rejected"]}
    refused(await get(shared, BASE, **both), 400, "invalid_request")
    refused(await get(shared, BASE, from_department="", status="pending"), 400, "invalid_request")
    long = {"from_department": "가" * 51, "status": "pending"}
    refused(await get(shared, BASE, **long), 400, "invalid_request")
    many = {"from_department": [SENDER] * 33, "status": "pending"}
    refused(await get(shared, BASE, **many), 400, "invalid_request")
    refused(await get(shared, BASE + "?from_department=%00&status=pending"), 400, "invalid_request")


async def test_health(shared: Writer) -> None:
    assert (await get(shared, "/healthz")).status_code == 200


# 승인과 실행


async def test_approval_executes_the_transfer_once(shared: Writer, db: Database) -> None:
    request_id = db.submit()
    sent = decision()
    body = stored(await post(shared, request_id, "approve", sent))
    assert (body["status"], body["applied"]) == ("executed", True)
    assert (body["decided_by"], body["decision_id"]) == ("lead-park", sent["decision_id"])
    assert body["failure_reason"] is None

    [transfer] = db.transfers()
    assert transfer["request_id"] == request_id
    assert (transfer["from_department"], transfer["to_department"]) == (SENDER, RECEIVER)
    assert transfer["amount"] == 500_000
    # 실행하기 직전에 다시 계산한 값과, 실행 서비스가 읽은 패키지의 판이다.
    assert transfer["available_before"] == AVAILABLE
    assert transfer["contract_version"] == PACKAGE.version
    assert await db.available() == AVAILABLE - 500_000
    # 끝난 때는 신청 줄의 값이고 전용 줄의 때와 같다(contracts/approvals/openapi.yaml).
    finished = datetime.fromisoformat(body["finished_at"])
    assert finished == db.row(request_id)["finished_at"] == transfer["executed_at"]
    assert stored(await get(shared, f"{BASE}/{request_id}")) == body

    # 같은 승인을 다시, 다른 사람의 승인도. 아무것도 바뀌지 않고 처음의 결정이 남는다(AC-M3-08).
    for again in (sent, decision("lead-choi")):
        repeated = stored(await post(shared, request_id, "approve", again))
        assert repeated == body
    assert len(db.transfers()) == 1
    assert await db.available() == AVAILABLE - 500_000


async def test_concurrent_approvals_execute_once(shared: Writer, db: Database) -> None:
    requests = [db.submit(amount=100_000) for _ in range(8)]
    sent = {request_id: [decision(), decision(), decision()] for request_id in requests}
    responses = await asyncio.gather(
        *(
            post(shared, request_id, "approve", body)
            for request_id, bodies in sent.items()
            for body in bodies
        )
    )
    bodies = [stored(response) for response in responses]
    assert {body["status"] for body in bodies} == {"executed"}
    assert all(body["applied"] for body in bodies)
    for request_id in requests:
        # 셋이 같은 결정을 돌려받는다. 받아들여진 결정은 보낸 것 가운데 하나다.
        answers = {body["decision_id"] for body in bodies if body["request_id"] == request_id}
        assert len(answers) == 1
        assert answers <= {body["decision_id"] for body in sent[request_id]}
        assert len(db.transfers(request_id)) == 1
    assert len(db.transfers()) == 8
    assert await db.available() == AVAILABLE - 800_000


@pytest.mark.parametrize("round_", range(5))
async def test_two_transfers_from_one_cell_cannot_overdraw(
    shared: Writer, db: Database, round_: int
) -> None:
    """같은 칸의 실행 둘을 동시에 돌린다. 하나만 되고 잔액이 0 아래로 가지 않는다(AC-M3-12)."""
    first = db.submit(amount=3_000_000)
    second = db.submit(amount=3_000_000, receiver=OTHER)
    bodies = [
        stored(response)
        for response in await asyncio.gather(approve(shared, first), approve(shared, second))
    ]
    assert sorted(body["status"] for body in bodies) == ["executed", "failed"]
    for body in bodies:
        executed = body["status"] == "executed"
        assert body["applied"] is executed
        assert body["failure_reason"] == (None if executed else "insufficient_balance")
        assert len(db.transfers(body["request_id"])) == (1 if executed else 0)
    assert await db.available() == AVAILABLE - 3_000_000
    # 뒤의 것은 앞의 것이 커밋한 전용을 보고 계산했다.
    [transfer] = db.transfers()
    assert transfer["available_before"] == AVAILABLE


async def test_many_transfers_from_one_cell_stop_at_zero(shared: Writer, db: Database) -> None:
    requests = [db.submit(amount=1_000_000) for _ in range(6)]
    bodies = [
        stored(response)
        for response in await asyncio.gather(*(approve(shared, each) for each in requests))
    ]
    assert sorted(body["status"] for body in bodies) == ["executed"] * 3 + ["failed"] * 3
    assert await db.available() == AVAILABLE - 3_000_000 >= 0
    assert sorted(row["available_before"] for row in db.transfers()) == [
        1_900_000,
        2_900_000,
        3_900_000,
    ]


async def test_exact_balance_goes_through_and_the_next_fails(shared: Writer, db: Database) -> None:
    exact = stored(await approve(shared, db.submit(amount=AVAILABLE)))
    assert exact["status"] == "executed"
    assert await db.available() == 0
    failed = stored(await approve(shared, db.submit(amount=1)))
    assert (failed["status"], failed["applied"]) == ("failed", False)
    assert failed["failure_reason"] == "insufficient_balance"
    finished = datetime.fromisoformat(failed["finished_at"])
    assert finished == db.row(failed["request_id"])["finished_at"]
    # 받은 칸은 늘었다. 거기서는 보낼 수 있다.
    back = stored(await approve(shared, db.submit(amount=1, sender=RECEIVER, receiver=SENDER)))
    assert back["status"] == "executed"
    # 끝난 신청의 승인은 지금의 신청을 그대로 돌려준다.
    assert stored(await approve(shared, failed["request_id"])) == failed


# 거절, 반대의 결정, 자기 결정


async def test_rejection_keeps_the_reason_and_first_decision(shared: Writer, db: Database) -> None:
    request_id = db.submit()
    sent = decision(reason=REASON)
    body = stored(await post(shared, request_id, "reject", sent))
    assert (body["status"], body["applied"]) == ("rejected", False)
    assert body["rejection_reason"] == REASON
    assert body["finished_at"] is None  # 실행한 적이 없다
    assert (body["decided_by"], body["decision_id"]) == ("lead-park", sent["decision_id"])

    again = stored(
        await post(shared, request_id, "reject", decision("lead-choi", reason="다른 글"))
    )
    assert again == body
    refused(await approve(shared, request_id), 409, "already_decided")
    assert db.row(request_id)["status"] == "rejected"
    assert db.transfers() == []
    assert await db.available() == AVAILABLE


async def test_finished_requests_cannot_be_rejected(shared: Writer, db: Database) -> None:
    executed = db.submit()
    stored(await approve(shared, executed))
    failed = db.submit(amount=AVAILABLE)
    assert stored(await approve(shared, failed))["status"] == "failed"
    for request_id in (executed, failed):
        before = db.row(request_id)
        response = await post(shared, request_id, "reject", decision(reason=REASON))
        refused(response, 409, "already_decided")
        assert db.row(request_id) == before
    assert len(db.transfers()) == 1


async def test_requester_cannot_decide_their_own_request(shared: Writer, db: Database) -> None:
    request_id = db.submit(requested_by="lead-park")
    refused(await approve(shared, request_id, "lead-park"), 403, "self_approval")
    response = await post(shared, request_id, "reject", decision("lead-park", reason=REASON))
    refused(response, 403, "self_approval")
    assert db.row(request_id)["status"] == "pending"
    assert db.transfers() == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        "글",
        {"decided_by": "lead-park"},
        {"decision_id": str(uuid.uuid4())},
        decision("Lead-Park"),
        decision("lead-park\n"),
        decision(""),
        decision(7),
        {"decided_by": "lead-park", "decision_id": "1"},
        {"decided_by": "lead-park", "decision_id": uuid.uuid4().hex},
        {"decided_by": "lead-park", "decision_id": str(uuid.uuid4()) + "\n"},
        {"decided_by": "lead-park", "decision_id": None},
    ],
)
async def test_malformed_decisions_change_nothing(shared: Writer, db: Database, body: Any) -> None:
    request_id = db.submit()
    refused(await post(shared, request_id, "approve", body), 400, "invalid_request")
    if isinstance(body, dict):
        body = {**body, "reason": REASON}
    refused(await post(shared, request_id, "reject", body), 400, "invalid_request")
    assert db.row(request_id)["status"] == "pending"


@pytest.mark.parametrize(
    "reason",
    [None, "", 7, "가" * 201, "두\n줄", "탭\t", "\u0000", "\u007f", "\u0085", "\u2028", "\u2029"],
)
async def test_rejection_needs_a_one_line_reason(shared: Writer, db: Database, reason: Any) -> None:
    request_id = db.submit()
    body = decision() if reason is None else decision(reason=reason)
    refused(await post(shared, request_id, "reject", body), 400, "invalid_request")
    assert db.row(request_id)["status"] == "pending"


async def test_reason_limits_count_characters(shared: Writer, db: Database) -> None:
    # 200자는 글자로 센다. 승인 창구만 거르는 글자(Cf)는 여기서 받는다(contracts/approvals).
    for reason in ("가" * 200, "😀" * 200, "보이지\u200b않는 글자"):
        request_id = db.submit(amount=1)
        body = stored(await post(shared, request_id, "reject", decision(reason=reason)))
        assert body["rejection_reason"] == reason


async def test_unreadable_bodies(shared: Writer, db: Database) -> None:
    request_id = db.submit()
    async with http(shared) as client:
        for content in (b"", b"{", b"\xff", b'{"decided_by": "\\ud800"}', b"[" * 100_000):
            response = await client.post(
                f"{BASE}/{request_id}/approve", content=content, headers=JSON
            )
            refused(response, 400, "invalid_request")
        surrogate = json.dumps(decision(reason="\ud800")).encode("ascii")
        response = await client.post(f"{BASE}/{request_id}/reject", content=surrogate, headers=JSON)
        refused(response, 400, "invalid_request")
        big = json.dumps(decision(padding="가" * 9000)).encode("utf-8")
        response = await client.post(f"{BASE}/{request_id}/approve", content=big, headers=JSON)
        refused(response, 400, "invalid_request")
    assert db.row(request_id)["status"] == "pending"


# 죽었다 살아날 때 (AC-M3-09, 13)


async def _approve_and_lose_the_answer(writer: Writer, request_id: str) -> str:
    """승인을 보내고 답을 기다리지 않는다. 보낸 결정의 id를 돌려준다."""
    sent = decision()
    with pytest.raises(httpx.TimeoutException):
        await post(writer, request_id, "approve", sent, timeout=1)
    return sent["decision_id"]


async def test_killed_after_approval_before_the_transfer(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_execute", "TEST_WRITER_PAUSE_SECONDS": "60"}
    with Writer(tmp_path, db.writer, **pause) as writer:
        decision_id = await _approve_and_lose_the_answer(writer, request_id)
        writer.wait_for_pause("before_execute")
        # 승인은 남았고 원장은 그대로다. 읽으면 그렇게 보인다.
        seen = stored(await get(writer, f"{BASE}/{request_id}"))
        assert (seen["status"], seen["applied"]) == ("approved", False)
        assert seen["finished_at"] is None
        assert seen["decision_id"] == decision_id
        writer.kill()
    assert db.row(request_id)["status"] == "approved"
    assert db.transfers() == []

    # 다시 띄우면 사람이 다시 승인하지 않아도 한 번 실행된다.
    with Writer(tmp_path, db.writer) as writer:
        row = db.wait_for(request_id, "executed")
        assert str(row["decision_id"]) == decision_id
        assert len(db.transfers(request_id)) == 1
        assert [line["request_id"] for line in writer.events("writer.resuming")] == [request_id]
        # 이 뒤의 거절은 409이고, 같은 승인은 지금의 신청을 받는다.
        response = await post(writer, request_id, "reject", decision(reason=REASON))
        refused(response, 409, "already_decided")
        body = stored(await approve(writer, request_id))
        assert (body["status"], body["applied"], body["decision_id"]) == (
            "executed",
            True,
            decision_id,
        )
    assert len(db.transfers()) == 1
    assert await db.available() == AVAILABLE - 500_000


async def test_killed_after_the_transfer_before_commit(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_commit", "TEST_WRITER_PAUSE_SECONDS": "60"}
    with Writer(tmp_path, db.writer, **pause) as writer:
        await _approve_and_lose_the_answer(writer, request_id)
        writer.wait_for_pause("before_commit")
        # 전용의 줄을 넣었지만 커밋하지 않았다. 밖에서는 반영되지 않은 것으로 보인다.
        seen = stored(await get(writer, f"{BASE}/{request_id}"))
        assert (seen["status"], seen["applied"]) == ("approved", False)
        assert await db.available() == AVAILABLE
        writer.kill()
    assert db.row(request_id)["status"] == "approved"
    assert db.transfers() == []

    with Writer(tmp_path, db.writer):
        db.wait_for(request_id, "executed")
    assert len(db.transfers()) == 1
    assert await db.available() == AVAILABLE - 500_000


async def test_killed_after_commit_before_the_answer(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "after_commit", "TEST_WRITER_PAUSE_SECONDS": "60"}
    with Writer(tmp_path, db.writer, **pause) as writer:
        decision_id = await _approve_and_lose_the_answer(writer, request_id)
        writer.wait_for_pause("after_commit")
        writer.kill()
    # 답은 못 받았지만 반영됐다. 신청 줄이 그것을 말한다.
    assert db.row(request_id)["status"] == "executed"
    assert len(db.transfers()) == 1

    with Writer(tmp_path, db.writer) as writer:
        # 같은 승인을 다시 보내면 지금의 상태를 200으로 받고 두 번 실행되지 않는다.
        body = stored(await approve(writer, request_id))
        assert (body["status"], body["applied"], body["decision_id"]) == (
            "executed",
            True,
            decision_id,
        )
        assert writer.events("writer.resuming") == []
    assert len(db.transfers()) == 1
    assert await db.available() == AVAILABLE - 500_000


async def test_caller_hanging_up_does_not_stop_the_work(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_commit", "TEST_WRITER_PAUSE_SECONDS": "3"}
    with Writer(tmp_path, db.writer, **pause) as writer:
        await _approve_and_lose_the_answer(writer, request_id)
        writer.wait_for_pause("before_commit")
        # 부른 쪽은 이미 끊었다. 다시 띄우지 않아도 하던 실행을 마친다.
        # 이 서버는 부른 쪽이 끊어도 처리기를 취소하지 않는다. 따로 도는 작업이 더 지키는 것은
        # 멈출 때의 기다림이고 그것은 아래 시험이 본다.
        db.wait_for(request_id, "executed", seconds=10)
        assert writer.events("writer.resuming") == []
    assert len(db.transfers()) == 1


async def test_stopping_waits_for_the_work_in_hand(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_commit", "TEST_WRITER_PAUSE_SECONDS": "5"}
    with Writer(tmp_path, db.writer, **pause) as writer:
        await _approve_and_lose_the_answer(writer, request_id)
        writer.wait_for_pause("before_commit")
        writer.process.send_signal(signal.SIGTERM)
        assert writer.process.wait(timeout=20) == 0
        assert writer.events("writer.stopped_unfinished") == []
    assert db.row(request_id)["status"] == "executed"
    assert len(db.transfers()) == 1


async def test_waiting_for_the_cell_lock_leaves_the_approval(
    db: Database, tmp_path: Path, alone: None
) -> None:
    """보내는 칸의 잠금을 5초 안에 얻지 못하면 승인만 남기고 답한다. 재실행이 마친다."""
    request_id = db.submit()
    with Writer(tmp_path, db.writer) as writer, db.connect() as holder:
        # 문서에 적힌 SQL로 만든 키가 코드의 키와 같다.
        found = holder.execute(LOCK_KEY_SQL, SENDER_CELL).fetchone()
        assert found is not None
        key = found[0]
        assert key == store.lock_key(SENDER_CELL)
        holder.execute("SELECT pg_advisory_lock(%s)", (key,))
        started = time.monotonic()
        body = stored(await approve(writer, request_id))
        assert 4 < time.monotonic() - started < 9
        assert (body["status"], body["applied"]) == ("approved", False)
        assert db.transfers() == []
        # 승인은 받아들여졌다. 이 뒤의 거절은 409다.
        response = await post(writer, request_id, "reject", decision(reason=REASON))
        refused(response, 409, "already_decided")
        # 다른 칸에서 보내는 실행은 기다리지 않는다.
        elsewhere = db.submit(sender=OTHER, receiver=SENDER)
        assert stored(await approve(writer, elsewhere))["status"] == "executed"

        holder.execute("SELECT pg_advisory_unlock(%s)", (key,))
        # 도는 동안에도 30초마다 남은 실행을 마친다. 사람이 다시 보내지 않는다.
        db.wait_for(request_id, "executed", seconds=45)
        assert [line["request_id"] for line in writer.events("writer.resuming")] == [request_id]
    assert len(db.transfers(request_id)) == 1


# DB에 닿지 못할 때, 커밋의 성패를 모를 때


class Proxy:
    """실행 서비스와 PostgreSQL 사이에서 바이트를 넘긴다. 정한 때에 끊는다.

    drop은 ("before" 또는 "after", 몇 번째 COMMIT)이다. before면 COMMIT을 DB에 넘기지 않고,
    after면 넘기고 답을 받은 뒤 그 답을 실행 서비스에 주지 않고 끊는다.
    """

    def __init__(self, target: str) -> None:
        info = conninfo_to_dict(target)
        self._target = (str(info["host"]), int(str(info["port"])))
        self.port = free_port()
        self.down = False
        self.drop: tuple[str, int] | None = None
        self.dropped = 0
        self._commits = 0
        self._server: asyncio.Server | None = None

    def url(self, original: str) -> str:
        # 암호화하면 COMMIT이 보이지 않는다. 시험의 DB는 평문이다.
        return make_conninfo(original, host="127.0.0.1", port=self.port, sslmode="disable")

    def arm(self, when: str, nth: int = 1) -> None:
        self._commits = 0
        self.drop = (when, nth)

    async def __aenter__(self) -> "Proxy":
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", self.port)
        return self

    async def __aexit__(self, *_: object) -> None:
        assert self._server is not None
        self._server.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self.down:
            writer.close()
            return
        up_reader, up_writer = await asyncio.open_connection(*self._target)
        cut = asyncio.Event()

        async def to_database() -> None:
            configured = False
            while data := await reader.read(65536):
                if self.down:
                    break
                commits = b"COMMIT\x00" in data
                if commits and not configured:
                    # 접속마다 첫 커밋은 풀이 시간 제한을 정하는 것이다. 세지 않는다.
                    configured = True
                elif commits and self.drop is not None:
                    self._commits += 1
                    when, nth = self.drop
                    if self._commits == nth:
                        self.drop = None
                        self.dropped += 1
                        cut.set()  # 이 뒤로 DB의 답은 실행 서비스에 가지 않는다
                        if when == "after":
                            up_writer.write(data)
                            await up_writer.drain()
                            await asyncio.sleep(0.5)  # DB가 커밋을 끝낼 틈
                        break
                up_writer.write(data)
                await up_writer.drain()

        async def to_writer() -> None:
            while data := await up_reader.read(65536):
                if cut.is_set():
                    break
                writer.write(data)
                await writer.drain()

        tasks = [asyncio.create_task(to_database()), asyncio.create_task(to_writer())]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in tasks:
            task.cancel()
        for end in (writer, up_writer):
            end.close()


async def _started_through(proxy: Proxy, db: Database, directory: Path) -> Writer:
    writer = Writer(directory, proxy.url(db.writer)).__enter__()
    deadline = time.monotonic() + 20
    while (await get(writer, "/healthz")).status_code != 200:  # 접속 하나가 준비될 때까지
        assert time.monotonic() < deadline
        await asyncio.sleep(0.1)
    return writer


async def test_unreachable_database_changes_nothing(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    async with Proxy(db.writer) as proxy:
        writer = await _started_through(proxy, db, tmp_path)
        try:
            proxy.down = True
            refused(await get(writer, f"{BASE}/{request_id}"), 503, "ledger_unavailable")
            listing = await get(writer, BASE, from_department=SENDER, status="pending")
            refused(listing, 503, "ledger_unavailable")
            refused(await approve(writer, request_id), 503, "ledger_unavailable")
            response = await post(writer, request_id, "reject", decision(reason=REASON))
            refused(response, 503, "ledger_unavailable")
            assert (await get(writer, "/healthz")).status_code == 503
            assert db.row(request_id)["status"] == "pending"
            assert db.transfers() == []

            # DB가 돌아오면 다시 띄우지 않아도 이어서 돈다.
            proxy.down = False
            deadline = time.monotonic() + 30
            while (response := await approve(writer, request_id)).status_code != 200:
                assert time.monotonic() < deadline, response.text
                await asyncio.sleep(0.5)
            assert stored(response)["status"] == "executed"
            # 접속 정보와 사유의 글은 로그에 없다.
            assert db.password not in writer.text()
            assert "사유의-글" not in writer.text()
            assert {line["service"] for line in writer.lines()} == {"expense-ledger-writer"}
        finally:
            writer.kill()


async def test_starts_without_the_database(tmp_path: Path) -> None:
    unreachable = f"postgresql://nobody:nothing@127.0.0.1:{free_port()}/nowhere"
    with Writer(tmp_path, unreachable) as writer:
        assert (await get(writer, "/healthz")).status_code == 503
        refused(await get(writer, f"{BASE}/TRQ-00000000"), 503, "ledger_unavailable")
        refused(await approve(writer, "TRQ-00000000"), 503, "ledger_unavailable")
        assert "nothing" not in writer.text()


@pytest.mark.parametrize("action", ["approve", "reject"])
async def test_lost_commit_of_a_decision_is_not_reported_as_unchanged(
    db: Database, tmp_path: Path, alone: None, action: str
) -> None:
    """결정을 적는 커밋이 DB에 닿기 전에 끊겼다. 실행 서비스는 닿았는지 모른다.

    "바뀐 것이 없다"는 503 ledger_unavailable로 답하지 않는다. 승인 창구가 execution_unknown을 준다.
    """
    request_id = db.submit()
    async with Proxy(db.writer) as proxy:
        writer = await _started_through(proxy, db, tmp_path)
        try:
            proxy.arm("before")
            response = await post(writer, request_id, action, decision(reason=REASON))
            assert proxy.dropped == 1
            refused(response, 500, "internal_error")
            [unknown] = writer.events("writer.commit_unknown")
            assert unknown["step"] == action
            assert db.row(request_id)["status"] == "pending"
            # 같은 결정을 다시 보내면 받아들여진다.
            again = stored(await post(writer, request_id, action, decision(reason=REASON)))
            assert again["status"] == ("executed" if action == "approve" else "rejected")
        finally:
            writer.kill()
    assert len(db.transfers()) == (1 if action == "approve" else 0)


@pytest.mark.parametrize("action", ["approve", "reject"])
async def test_decision_committed_but_the_answer_lost_is_read_back(
    db: Database, tmp_path: Path, alone: None, action: str
) -> None:
    """결정을 적는 커밋은 됐는데 DB의 답이 오지 않았다. 신청을 다시 읽어 답한다."""
    request_id = db.submit()
    async with Proxy(db.writer) as proxy:
        writer = await _started_through(proxy, db, tmp_path)
        try:
            proxy.arm("after")
            sent = decision(reason=REASON)
            body = stored(await post(writer, request_id, action, sent))
            assert proxy.dropped == 1
            assert [line["step"] for line in writer.events("writer.commit_unknown")] == [action]
            assert body["decision_id"] == sent["decision_id"]
            if action == "approve":
                assert (body["status"], body["applied"]) == ("executed", True)
            else:
                assert (body["status"], body["rejection_reason"]) == ("rejected", REASON)
        finally:
            writer.kill()
    assert len(db.transfers()) == (1 if action == "approve" else 0)


async def test_lost_commit_of_the_execution(db: Database, tmp_path: Path, alone: None) -> None:
    """실행의 커밋이 닿기 전에 끊겼다. 승인은 이미 적혔으므로 503으로 답하지 않는다."""
    request_id = db.submit()
    async with Proxy(db.writer) as proxy:
        writer = await _started_through(proxy, db, tmp_path)
        try:
            proxy.arm("before", nth=2)  # 첫 커밋은 승인, 둘째가 실행이다
            response = await approve(writer, request_id)
            assert proxy.dropped == 1
            refused(response, 500, "internal_error")
            assert db.row(request_id)["status"] == "approved"
            assert db.transfers() == []
            # 같은 승인을 다시 보내면 남은 실행을 마친다. 한 번만 반영된다.
            body = stored(await approve(writer, request_id))
            assert (body["status"], body["applied"]) == ("executed", True)
        finally:
            writer.kill()
    assert len(db.transfers()) == 1


async def test_execution_committed_but_the_answer_lost(
    db: Database, tmp_path: Path, alone: None
) -> None:
    request_id = db.submit()
    async with Proxy(db.writer) as proxy:
        writer = await _started_through(proxy, db, tmp_path)
        try:
            proxy.arm("after", nth=2)
            body = stored(await approve(writer, request_id))
            assert proxy.dropped == 1
            # 커밋이 됐는지 몰랐지만 다시 읽어 원장의 실제로 답했다.
            assert (body["status"], body["applied"]) == ("executed", True)
            assert [line["step"] for line in writer.events("writer.commit_unknown")] == ["execute"]
        finally:
            writer.kill()
    assert len(db.transfers()) == 1
    assert await db.available() == AVAILABLE - 500_000


async def test_database_lost_during_execution_keeps_the_approval(
    db: Database, tmp_path: Path, alone: None
) -> None:
    """승인을 적은 뒤 실행하는 동안 DB가 끊겼다. 200과 approved로 답하고 재실행이 마친다."""
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_execute", "TEST_WRITER_PAUSE_SECONDS": "2"}
    async with Proxy(db.writer) as proxy:
        writer = Writer(tmp_path, proxy.url(db.writer), **pause).__enter__()
        try:
            sending = asyncio.create_task(approve(writer, request_id))
            await asyncio.to_thread(writer.wait_for_pause, "before_execute")
            proxy.down = True
            body = stored(await sending)
            assert (body["status"], body["applied"]) == ("approved", False)
            assert db.row(request_id)["status"] == "approved"
            assert db.transfers() == []
        finally:
            writer.kill()
        proxy.down = False
        with Writer(tmp_path, db.writer):
            db.wait_for(request_id, "executed")
    assert len(db.transfers()) == 1


async def test_approval_committed_unknown_then_database_lost_is_not_unchanged(
    db: Database, tmp_path: Path, alone: None
) -> None:
    """승인의 커밋은 됐는데 답을 잃었고, 이어서 실행과 다시 읽기까지 DB에 닿지 못했다.

    이 요청이 승인을 적었다. "바뀐 것이 없다"는 503으로 답하지 않는다(PR 105의 검토가 찾은 길).
    """
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_execute", "TEST_WRITER_PAUSE_SECONDS": "2"}
    async with Proxy(db.writer) as proxy:
        writer = Writer(tmp_path, proxy.url(db.writer), **pause).__enter__()
        try:
            deadline = time.monotonic() + 20
            while (await get(writer, "/healthz")).status_code != 200:
                assert time.monotonic() < deadline
                await asyncio.sleep(0.1)
            proxy.arm("after")
            sent = decision()
            sending = asyncio.create_task(post(writer, request_id, "approve", sent))
            await asyncio.to_thread(writer.wait_for_pause, "before_execute")
            proxy.down = True
            body = stored(await sending)
            assert proxy.dropped == 1
            assert [line["step"] for line in writer.events("writer.commit_unknown")] == ["approve"]
            assert (body["status"], body["applied"]) == ("approved", False)
            assert body["decision_id"] == sent["decision_id"]
            row = db.row(request_id)
            assert (row["status"], str(row["decision_id"])) == ("approved", sent["decision_id"])
        finally:
            writer.kill()
    assert db.transfers() == []


async def test_decisions_must_be_json(shared: Writer, db: Database) -> None:
    request_id = db.submit()
    content = json.dumps(decision(reason=REASON)).encode("utf-8")
    async with http(shared) as client:
        for kind in ("text/plain", "application/x-www-form-urlencoded", "", "application/jsonx"):
            for action in ("approve", "reject"):
                response = await client.post(
                    f"{BASE}/{request_id}/{action}", content=content, headers={"Content-Type": kind}
                )
                refused(response, 400, "invalid_request")
        assert db.row(request_id)["status"] == "pending"
        typed = {"Content-Type": "Application/JSON; charset=utf-8"}
        response = await client.post(f"{BASE}/{request_id}/reject", content=content, headers=typed)
        assert stored(response)["status"] == "rejected"
