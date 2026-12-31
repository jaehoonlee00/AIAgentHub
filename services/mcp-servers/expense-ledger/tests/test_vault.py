"""가짜 금고와 진짜 PostgreSQL에서 두 서비스를 vault 방식으로 띄워 확인한다(AC-M3-28, 29, 30).

vault 픽스처는 conftest.py의 가짜 금고다. DB의 역할은 계약의 이름 그대로 만든다. 서버 전체에
하나뿐인 이름이라 이 파일이 끝나면 지운다.
"""

import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, LiteralString

import httpx
import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[4]
ROLES = {
    "ledger-reader": "ledger_reader",
    "ledger-intake": "ledger_intake",
    "ledger-writer": "ledger_writer",
}
TEAM = {"department": "영업2팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
T1 = {
    "from_department": "영업2팀",
    "to_department": "영업3팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 500_000,
}
UNREAD = "지출 원장을 조회하지 못했다. 자료가 없다는 뜻이 아니다."
NOT_ACCEPTED = "접수되지 않았다. 지출 원장에 닿지 못했다."
STATUS, TRANSFER, REQUESTS = "get_budget_status", "request_budget_transfer", "get_transfer_requests"
KEY = ec.generate_private_key(ec.SECP256R1())
LEDGER_TOKEN, WRITER_TOKEN = "s.LEDGER-TOKEN-1b7c", "s.WRITER-TOKEN-88d2"


def _grants() -> dict[str, str]:
    """db/가 세 접속 역할에 주는 권한 그대로. 역할마다의 문장."""
    text = (ROOT / "db/src/aiagenthub_db/grants.sql").read_text("utf-8")
    statements = [
        statement.strip()
        for statement in re.sub(r"--[^\n]*", "", text).split(";")
        if statement.strip().upper().startswith("GRANT")
    ]
    return {
        role: ";".join(s for s in statements if re.search(rf"\bTO\b.*\b{role}\b", s, re.S))
        for role in ROLES.values()
    }


class Ledger:
    """원장과 세 접속 역할. 비밀번호를 바꾸는 것이 금고의 교체다."""

    def __init__(self, admin: str, vault: Any) -> None:
        self.admin = admin
        self.vault = vault
        info = conninfo_to_dict(admin)
        self.target = f"postgresql://{info['host']}:{info['port']}/{info['dbname']}"
        self.used: list[str] = []  # 지금까지의 비밀번호. 어디에도 남으면 안 된다
        for path in ROLES:
            self.rotate(path)

    def rotate(self, path: str, tell_vault: bool = True) -> None:
        password = f"PW-{secrets.token_hex(16)}"
        self.used.append(password)
        self.run(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier(ROLES[path]), sql.Literal(password)
            )
        )
        if tell_vault:
            self.vault.passwords[path] = (ROLES[path], password)

    def run(self, statement: sql.Composed) -> None:
        with psycopg.connect(self.admin, autocommit=True) as conn:
            conn.execute(statement)

    def one(self, query: LiteralString, *values: Any) -> Any:
        with psycopg.connect(self.admin) as conn:
            row = conn.execute(query, values).fetchone()
        assert row is not None
        return row[0]

    def snapshot(self) -> Any:
        return self.one(
            "SELECT jsonb_build_array("
            "(SELECT jsonb_agg(b ORDER BY b) FROM ledger.budgets b),"
            "(SELECT jsonb_agg(t ORDER BY t) FROM ledger.transfers t),"
            "(SELECT jsonb_agg(r ORDER BY r) FROM ledger.transfer_requests r))"
        )

    def has_no_connections(self, *roles: str) -> bool:
        """그 역할들의 접속이 모두 닫혔는가. DB가 닫힌 것을 알아채기까지 잠깐 기다린다."""
        deadline = time.monotonic() + 5
        while self.one(
            "SELECT count(*) FROM pg_stat_activity WHERE usename = ANY(%s)", list(roles)
        ):
            if time.monotonic() > deadline:
                return False
            time.sleep(0.05)
        return True

    def submit(self) -> str:
        request_id = "TRQ-" + "".join(
            secrets.choice("0123456789ABCDEFGHJKMNPQRSTVWXYZ") for _ in "12345678"
        )
        with psycopg.connect(self.admin) as conn:
            conn.execute(
                "INSERT INTO ledger.transfer_requests (request_id, session_id, step_id, run_id,"
                " call_id, requested_by, agent, from_department, to_department, expense_item,"
                " quarter, amount, available_at_intake, contract_package, contract_version)"
                " VALUES (%s, %s, %s, %s, %s, 'fin-kim', 'expense-agent', %s, %s, %s, %s, %s,"
                " 3900000, 'finance-budget', %s)",
                (request_id, *(uuid.uuid4() for _ in range(4)), *T1.values(), "ab" * 32),
            )
        return request_id

    def request(self, request_id: str) -> tuple[str, int]:
        """신청의 상태와 그 신청으로 실행된 전용의 수."""
        status = self.one(
            "SELECT status FROM ledger.transfer_requests WHERE request_id = %s", request_id
        )
        count = self.one("SELECT count(*) FROM ledger.transfers WHERE request_id = %s", request_id)
        return status, count


@pytest.fixture(scope="module")
def created() -> Iterator[str]:
    admin = os.environ["TEST_DATABASE_ADMIN_URL"]
    name = f"vault_{secrets.token_hex(4)}"
    identifier = sql.Identifier(name)
    grants = _grants()
    assert all(grants.values())
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(identifier))
        for role in ROLES.values():
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role)))
    database = make_conninfo(admin, dbname=name)
    try:
        with psycopg.connect(database) as conn:
            conn.execute((ROOT / "contracts/db/ledger.sql").read_bytes())
            for seed in ("seed.sql", "seed_m2.sql"):
                conn.execute((ROOT / "db/src/aiagenthub_db" / seed).read_bytes())
            for statements in grants.values():
                conn.execute(statements.encode())
        yield database
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(identifier))
            for role in ROLES.values():
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


@pytest.fixture
def db(created: str, vault: Any) -> Ledger:
    with psycopg.connect(created) as conn:
        conn.execute("TRUNCATE ledger.transfers, ledger.transfer_requests")
    return Ledger(created, vault)


class Service:
    """vault 방식으로 띄운 서비스 하나. 환경에는 접속 주소도 비밀번호도 없다."""

    def __init__(self, module: str, db: Ledger, token_file: Path, directory: Path, **env: str):
        self.db = db
        self.output = directory / f"log-{secrets.token_hex(4)}"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        with open(self.output, "wb") as output:
            self.process = subprocess.Popen(
                [sys.executable, "-m", module, "--port", str(self.port)],
                cwd=directory,
                env={
                    "PATH": os.environ["PATH"],
                    "LEDGER_CREDENTIALS_SOURCE": "vault",
                    "VAULT_ADDR": db.vault.address,
                    "VAULT_TOKEN_FILE": str(token_file),
                    "LEDGER_DATABASE_TARGET": db.target,
                    "CONTEXT_PACKAGES_DIR": str(ROOT / "packages/context"),
                    "CONTEXT_PACKAGE": "finance-budget",
                    **env,
                },
                stdout=output,
                stderr=subprocess.STDOUT,
            )

    def __enter__(self) -> "Service":
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and self.process.poll() is None:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    return self
            time.sleep(0.05)
        self.process.kill()
        raise AssertionError(self.output.read_text("utf-8"))

    def __exit__(self, *_: object) -> None:
        running = self.process.poll() is None
        self.process.send_signal(signal.SIGTERM)
        try:
            self.process.wait(30)
        finally:
            self.process.kill()
        # 어느 시험에서나 서비스는 스스로 죽지 않고, 비밀은 어디에도 남지 않는다.
        assert running
        text = self.output.read_text("utf-8")
        for secret in (*self.db.used, LEDGER_TOKEN, WRITER_TOKEN, "eyJ"):
            assert secret not in text

    def events(self, event: str) -> list[dict[str, Any]]:
        lines = [json.loads(line) for line in self.output.read_text("utf-8").splitlines()]
        return [line for line in lines if line["event"] == event]

    def reasons(self) -> list[tuple[str, str]]:
        return [(line["role"], line["reason"]) for line in self.events("credentials.unavailable")]


@pytest.fixture
def writer_token(vault: Any) -> Path:
    return vault.token_file(WRITER_TOKEN, "ledger-writer")


@pytest.fixture
def ledger_token(vault: Any) -> Path:
    return vault.token_file(LEDGER_TOKEN, "ledger-reader", "ledger-intake")


# 실행 서비스


def writer(db: Ledger, token: Path, directory: Path, **env: str) -> Service:
    return Service("expense_ledger.writer", db, token, directory, **env)


def ask(service: Service, method: str, path: str, **more: Any) -> httpx.Response:
    return httpx.request(method, service.url + path, timeout=30, trust_env=False, **more)


def approve(service: Service, request_id: str) -> httpx.Response:
    body = {"decided_by": "lead-park", "decision_id": str(uuid.uuid4())}
    return ask(service, "POST", f"/v1/transfer-requests/{request_id}/approve", json=body)


def refused(response: httpx.Response, code: str = "credentials_unavailable") -> None:
    assert response.status_code == 503, response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == code


def executed(response: httpx.Response) -> None:
    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["applied"]) == ("executed", True)


def test_ac_m3_29_without_the_vault_nothing_is_executed(
    db: Ledger, vault: Any, writer_token: Path, tmp_path: Path
) -> None:
    request_id = db.submit()
    before = db.snapshot()
    vault.stop()
    with writer(db, writer_token, tmp_path) as service:
        base = "/v1/transfer-requests"
        assert ask(service, "GET", "/healthz").status_code == 503
        refused(ask(service, "GET", f"{base}/{request_id}"))
        listing = {"from_department": "영업2팀", "status": "pending"}
        refused(ask(service, "GET", base, params=listing))
        refused(approve(service, request_id))
        rejection = {"decided_by": "lead-park", "decision_id": str(uuid.uuid4()), "reason": "사유"}
        refused(ask(service, "POST", f"{base}/{request_id}/reject", json=rejection))
        assert set(service.reasons()) == {("ledger_writer", "vault_unreachable")}
        assert db.snapshot() == before

        # 금고가 돌아오면 다시 띄우지 않아도 같은 승인이 한 번 실행된다.
        vault.start()
        assert ask(service, "GET", "/healthz").status_code == 200
        executed(approve(service, request_id))
    assert db.request(request_id) == ("executed", 1)


def test_ac_m3_29_reasons_are_told_apart_in_the_log(
    db: Ledger, vault: Any, writer_token: Path, ledger_token: Path, tmp_path: Path
) -> None:
    request_id = db.submit()
    before = db.snapshot()
    token = writer_token.read_text("utf-8")

    def denied() -> None:
        writer_token.write_text(ledger_token.read_text("utf-8"), encoding="utf-8")

    breaks = {
        "token_unreadable": lambda: writer_token.write_text("", encoding="utf-8"),
        # 원장 MCP 서버의 토큰으로는 쓰기 역할을 읽지 못한다.
        "vault_denied": denied,
        "vault_invalid": lambda: vault.passwords.update(
            {"ledger-writer": ("ledger_reader", vault.passwords["ledger-reader"][1])}
        ),
        "vault_unreachable": vault.stop,
    }
    good = vault.passwords["ledger-writer"]
    # 뜰 때의 재실행이 값을 먼저 받지 않게 금고를 내려 둔 채로 띄운다.
    vault.stop()
    with writer(db, writer_token, tmp_path) as service:
        refused(approve(service, request_id))
        for reason, broken in breaks.items():
            vault.start()
            broken()
            seen = len(service.reasons())
            refused(approve(service, request_id))
            assert service.reasons()[seen:] == [("ledger_writer", reason)]
            vault.stop()
            writer_token.write_text(token, encoding="utf-8")
            vault.passwords["ledger-writer"] = good
    assert db.snapshot() == before


def test_ac_m3_30_rotation_needs_no_restart(
    db: Ledger, vault: Any, writer_token: Path, tmp_path: Path
) -> None:
    with writer(db, writer_token, tmp_path) as service:
        first = db.submit()
        executed(approve(service, first))
        assert ask(service, "GET", "/healthz").status_code == 200
        assert len(service.events("credentials.read")) == 1  # 가진 값으로 새 접속을 맺는다
        assert db.has_no_connections("ledger_writer")  # 접속의 수명은 요청 하나다

        # 가진 값이 맞는 동안은 금고가 없어도 돈다.
        vault.stop()
        second = db.submit()
        executed(approve(service, second))

        vault.start()
        db.rotate("ledger-writer")
        third = db.submit()
        executed(approve(service, third))
        assert len(service.events("credentials.read")) == 2
        assert service.reasons() == []

        # DB와 금고가 어긋났다. 금고에서는 받았으므로 DB에 닿지 못한 것이다.
        db.rotate("ledger-writer", tell_vault=False)
        refused(approve(service, db.submit()), "ledger_unavailable")
        assert len(service.events("credentials.read")) == 3

        # 버린 값으로 물러서지 않는다.
        vault.stop()
        refused(approve(service, db.submit()))
    for request_id in (first, second, third):
        assert db.request(request_id) == ("executed", 1)


def test_credentials_lost_after_the_approval_keep_the_approval(
    db: Ledger, vault: Any, writer_token: Path, tmp_path: Path
) -> None:
    """승인을 적은 뒤에 실행을 마치지 못한 것은 "바뀐 것이 없다"는 503이 아니다."""
    request_id = db.submit()
    pause = {"TEST_WRITER_PAUSE": "before_execute", "TEST_WRITER_PAUSE_SECONDS": "3"}
    with writer(db, writer_token, tmp_path, **pause) as service:
        with httpx.Client(timeout=30, trust_env=False) as client:
            body = {"decided_by": "lead-park", "decision_id": str(uuid.uuid4())}
            url = f"{service.url}/v1/transfer-requests/{request_id}/approve"
            with ThreadPoolExecutor(1) as threads:
                sending = threads.submit(client.post, url, json=body)
                deadline = time.monotonic() + 20
                while not service.events("test_pause.waiting"):
                    assert time.monotonic() < deadline
                    time.sleep(0.05)
                vault.stop()
                db.rotate("ledger-writer")
                response = sending.result()
        assert response.status_code == 200, response.text
        assert (response.json()["status"], response.json()["applied"]) == ("approved", False)
        assert ("ledger_writer", "vault_unreachable") in service.reasons()
        assert db.request(request_id) == ("approved", 0)
    vault.start()
    with writer(db, writer_token, tmp_path):
        deadline = time.monotonic() + 20
        while db.request(request_id) != ("executed", 1):
            assert time.monotonic() < deadline
            time.sleep(0.1)


# 원장 MCP 서버


def server(db: Ledger, token: Path, directory: Path) -> Service:
    public = ECAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    keys = directory / "jwks.json"
    keys.write_text(json.dumps({"keys": [{**public, "kid": "k1"}]}), encoding="utf-8")
    return Service("expense_ledger", db, token, directory, TOOL_TOKEN_JWKS_FILE=str(keys))


def headers() -> dict[str, str]:
    """단계 2의 도구 토큰. 두 선택 클레임이 들어 있다."""
    now = int(time.time())
    claims = {
        "iss": "aiagenthub-api",
        "aud": "mcp-gateway",
        "sub": "fin-kim",
        "act": {"sub": "expense-agent"},
        "sid": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "roles": ["finance_officer"],
        "owns": [],
        "iat": now,
        "exp": now + 300,
    }
    token = jwt.encode(claims, KEY, algorithm="ES256", headers={"kid": "k1"})
    ids = {"X-Tool-Call-Id": str(uuid.uuid4()), "X-Tool-Step-Id": str(uuid.uuid4())}
    return {"Authorization": f"Bearer {token}", **ids}


async def call(service: Service, tool: str, arguments: dict[str, Any]) -> Any:
    async with (
        create_mcp_http_client(headers=headers()) as http,
        Client(
            streamable_http_client(f"{service.url}/mcp", http_client=http),
            validate_tool_results=False,
        ) as client,
    ):
        return await client.call_tool(tool, arguments)


async def fails(service: Service, tool: str, arguments: dict[str, Any], text: str) -> None:
    seen = len(service.events("tool.failed"))
    result = await call(service, tool, arguments)
    assert result.is_error and result.structured_content is None
    assert result.content[0].text == text
    [failed] = service.events("tool.failed")[seen:]
    assert (failed["level"], failed["tool"]) == ("error", tool)
    assert failed["reason"] == "credentials_unavailable"


async def test_tools_without_the_vault_answer_as_without_the_database(
    db: Ledger, vault: Any, ledger_token: Path, tmp_path: Path
) -> None:
    before = db.snapshot()
    vault.stop()
    with server(db, ledger_token, tmp_path) as service:
        await fails(service, STATUS, TEAM, UNREAD)
        await fails(service, REQUESTS, {}, UNREAD)
        await fails(service, TRANSFER, T1, NOT_ACCEPTED)
        assert set(service.reasons()) == {("ledger_reader", "vault_unreachable")}

        # 읽기 역할만 받는다. 접수 역할의 값을 받지 못하면 줄을 넣지 않는다.
        vault.start()
        vault.tokens[LEDGER_TOKEN] = {"ledger-reader"}
        assert not (await call(service, STATUS, TEAM)).is_error
        await fails(service, TRANSFER, T1, NOT_ACCEPTED)
        assert service.reasons()[-1] == ("ledger_intake", "vault_denied")
        assert db.snapshot() == before

        vault.tokens[LEDGER_TOKEN] = {"ledger-reader", "ledger-intake"}
        result = await call(service, TRANSFER, T1)
        assert not result.is_error, result.content
    assert db.one("SELECT count(*) FROM ledger.transfer_requests") == 1


async def test_tools_follow_a_rotation_without_a_restart(
    db: Ledger, vault: Any, ledger_token: Path, tmp_path: Path
) -> None:
    with server(db, ledger_token, tmp_path) as service:
        assert vault.reads == []  # 뜰 때는 읽지 않는다
        for expected in (2, 4):
            for tool, arguments in ((TRANSFER, T1), (STATUS, TEAM), (REQUESTS, {})):
                result = await call(service, tool, arguments)
                assert not result.is_error, result.content
            # 역할마다 한 번씩만 읽는다.
            assert len(service.events("credentials.read")) == expected
            db.rotate("ledger-reader")
            db.rotate("ledger-intake")
        assert service.events("tool.failed") == []
        assert db.has_no_connections("ledger_reader", "ledger_intake")


async def test_the_database_failure_keeps_its_own_reason(
    db: Ledger, vault: Any, ledger_token: Path, tmp_path: Path
) -> None:
    db.rotate("ledger-reader", tell_vault=False)
    with server(db, ledger_token, tmp_path) as service:
        result = await call(service, STATUS, TEAM)
        assert result.is_error and result.content[0].text == UNREAD
        [failed] = service.events("tool.failed")
        assert failed["error_type"] and "reason" not in failed
        assert len(vault.reads) == 2  # 요청 하나가 역할 하나를 읽는 것은 두 번까지다
