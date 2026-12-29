"""실제 agentgateway로 토큰 확인, 허용 규칙, 감사 기록을 확인한다.

게이트웨이는 entrypoint.sh로 띄운다. 설정은 저장소의 것에서 대상 주소만 바꾼 사본이다.
듣는 포트는 설정에 적힌 9102를 그대로 쓴다.
"""

import json
import os
import secrets
import socket
import subprocess
import threading
import time
import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric import ec
from jsonschema import Draft202012Validator
from jwt.algorithms import ECAlgorithm
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared._httpx_utils import create_mcp_http_client

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
GATEWAY = ROOT / "services/gateway"
TARGET = "http://expense-ledger:9101/mcp"
PORT = 9102
READ_TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
TRANSFER = "request_budget_transfer"
AUDIT_SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts/gateway/audit-record.schema.json").read_text(encoding="utf-8")),
    format_checker=Draft202012Validator.FORMAT_CHECKER,
)
TOKEN_SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts/gateway/token.schema.json").read_text(encoding="utf-8"))
)
KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


class Ledger:
    """도구 이름만 같은 MCP 서버. 실행된 도구를 적어 둔다."""

    def __init__(self) -> None:
        self.runs: list[tuple[str, str]] = []
        server = MCPServer("expense-ledger")
        for name in [*READ_TOOLS, TRANSFER]:
            server.add_tool(self.tool(name), name=name, description=name)
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.socket.getsockname()[1]}/mcp"
        config = uvicorn.Config(server.streamable_http_app(), log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, args=([self.socket],))

    def tool(self, name: str) -> Any:
        def run(department: str) -> str:
            self.runs.append((name, department))
            if department == "오류":
                raise ToolError("시험용 오류")
            return f"{name}: {department}"

        return run

    def __enter__(self) -> "Ledger":
        self.thread.start()
        wait_until(lambda: self.server.started)
        return self

    def __exit__(self, *_: object) -> None:
        self.server.should_exit = True
        self.thread.join(10)


class Gateway:
    def __init__(self, directory: Path, config: str, target: str) -> None:
        self.directory = directory
        self.audit = directory / "audit.log"
        text = (GATEWAY / config).read_text(encoding="utf-8")
        assert text.count(TARGET) == 1
        # 읽기 전용으로 붙는 것과 같게, 게이트웨이가 설정을 고쳐 쓰지 않는지도 본다.
        self.config = text.replace(TARGET, target)
        (directory / "config.yaml").write_text(self.config, encoding="utf-8")
        public = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
        jwks = {"keys": [{**public, "kid": "k1", "use": "sig", "alg": "ES256"}]}
        (directory / "jwks.json").write_text(json.dumps(jwks), encoding="utf-8")
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        # 다른 것이 이 포트를 쓰고 있으면 그것을 시험하게 된다.
        assert not is_open(PORT), f"{PORT} 포트를 다른 프로세스가 쓰고 있다"
        self.process = process = subprocess.Popen(
            [GATEWAY / "entrypoint.sh"],
            cwd=self.directory,
            env={
                "PATH": os.environ["PATH"],
                "AGENTGATEWAY_BIN": os.environ["AGENTGATEWAY_BIN"],
                "SESSION_KEY": secrets.token_hex(32),
                "AUDIT_LOG_PATH": str(self.audit),
                # 남아 있는 변수가 포트를 열거나, 기록을 끄거나, 설정을 바꾸지 못하는지 본다.
                "ADMIN_ADDR": "127.0.0.1:15000",
                "STATS_ADDR": "127.0.0.1:15020",
                "READINESS_ADDR": "127.0.0.1:15021",
                "RUST_LOG": "off",
                "LOCAL_XDS_PATH": "/nonexistent.yaml",
            },
            stdout=subprocess.DEVNULL,
        )
        wait_until(lambda: is_open(PORT) or process.poll() is not None)
        assert process.poll() is None, "게이트웨이가 시작하다 끝났다"

    def stop(self) -> int:
        assert self.process is not None
        self.process.terminate()
        return self.process.wait(15)

    def records(self) -> list[dict[str, Any]]:
        """계약의 "고르기"대로 고른 감사 기록."""
        # 입력에 든 U+2028 같은 글자는 그대로 남는다. splitlines()는 거기서도 줄을 나눈다.
        lines = self.audit.read_text(encoding="utf-8").split("\n")
        return [
            line
            for line in map(json.loads, filter(None, lines))
            if line.get("scope") == "request"
            and (line.get("audit.method") == "tools/call" or line.get("reason") == "JwtAuth")
        ]

    def record(self, call_id: str) -> dict[str, Any]:
        """기록은 응답이 끝난 뒤에 쓰이므로 잠깐 기다린다. 한 건만 있어야 한다."""

        def find() -> list[dict[str, Any]]:
            return [line for line in self.records() if line.get("audit.call_id") == call_id]

        wait_until(find)
        [found] = find()
        AUDIT_SCHEMA.validate(found)
        return found


def is_open(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def wait_until(ready: Any, seconds: float = 15) -> None:
    deadline = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < deadline, "기다리던 상태가 되지 않았다"
        time.sleep(0.05)


def read(record: dict[str, Any]) -> tuple[str, str]:
    """계약의 "읽기" 표. (허용 여부, 성공 여부)"""
    reason = record.get("reason")
    if reason in ("JwtAuth", "Authorization"):
        return "거부", "실행 안 됨"
    if reason == "DownstreamDisconnect":
        return "허용", "알 수 없음"
    if reason is not None:
        return "허용", "실패"
    return "허용", {True: "실패", False: "성공"}.get(record.get("audit.is_error"), "알 수 없음")


def claims(agent: str = "expense-agent") -> dict[str, Any]:
    now = int(time.time())
    result = {
        "iss": "aiagenthub-api",
        "aud": "mcp-gateway",
        "sub": "finance-01",
        "act": {"sub": agent},
        "sid": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 300,
    }
    TOKEN_SCHEMA.validate(result)
    return result


def sign(payload: dict[str, Any], key: Any = KEY, algorithm: str = "ES256") -> str:
    return jwt.encode(payload, key, algorithm=algorithm, headers={"kid": "k1"})


@asynccontextmanager
async def connect(
    token: str | None, call_id: str | None, trace_id: str, mode: Any
) -> AsyncGenerator[Client]:
    """하네스처럼 호출마다 새로 연결한다. 헤더는 연결의 모든 요청에 실린다."""
    headers = {"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if call_id is not None:
        headers["X-Tool-Call-Id"] = call_id
    async with create_mcp_http_client(headers=headers) as http:
        url = f"http://127.0.0.1:{PORT}/mcp"
        # 결과의 형식을 보려고 도구 목록을 따로 묻지 않게 한다. 거부가 그 단계에서 나면 안 된다.
        async with Client(
            streamable_http_client(url, http_client=http), validate_tool_results=False, mode=mode
        ) as client:
            yield client


class Call:
    def __init__(self, token: str | None, call_id: str | None = None, mode: str = "auto") -> None:
        self.token = token
        self.mode = mode
        self.call_id = call_id
        self.trace_id = secrets.token_hex(16)
        self.result: Any = None
        self.error: BaseException | None = None

    async def send(self, tool: str, department: str = "영업1팀") -> "Call":
        try:
            async with connect(self.token, self.call_id, self.trace_id, self.mode) as client:
                self.result = await client.call_tool(tool, {"department": department})
        except Exception as error:
            self.error = error
        return self


async def call(payload: dict[str, Any], tool: str, department: str = "영업1팀") -> Call:
    return await Call(sign(payload), str(uuid.uuid4())).send(tool, department)


@pytest.fixture(scope="module")
def ledger() -> Iterator[Ledger]:
    with Ledger() as server:
        yield server


@pytest.fixture(autouse=True)
def no_leftover_runs(request: pytest.FixtureRequest) -> None:
    request.getfixturevalue("ledger").runs.clear()


def serve(directory: Path, config: str, ledger: Ledger) -> Iterator[Gateway]:
    gateway = Gateway(directory, config, ledger.url)
    gateway.start()
    try:
        yield gateway
    finally:
        gateway.stop()


@pytest.fixture
def production(tmp_path: Path, ledger: Ledger) -> Iterator[Gateway]:
    yield from serve(tmp_path, "config.yaml", ledger)


@pytest.fixture
def testing(tmp_path: Path, ledger: Ledger) -> Iterator[Gateway]:
    yield from serve(tmp_path, "config.test.yaml", ledger)


async def test_expense_agent_can_only_read(production: Gateway, ledger: Ledger) -> None:
    for tool in READ_TOOLS:
        payload = claims()
        done = await call(payload, tool)
        assert done.error is None and not done.result.is_error
        assert done.call_id is not None
        record = production.record(done.call_id)
        assert read(record) == ("허용", "성공")
        assert record["audit.user"] == payload["sub"]
        assert record["audit.agent"] == "expense-agent"
        assert record["audit.session_id"] == payload["sid"]
        assert record["audit.run_id"] == payload["run_id"]
        assert record["audit.tool"] == tool
        assert record["audit.arguments"] == {"department": "영업1팀"}
        assert record["trace.id"] == done.trace_id

    denied = await call(claims(), TRANSFER)
    assert denied.error is not None and denied.call_id is not None
    record = production.record(denied.call_id)
    assert read(record) == ("거부", "실행 안 됨")
    assert record["audit.tool"] == TRANSFER and record["error"]
    assert record["trace.id"] == denied.trace_id
    assert ledger.runs == [(tool, "영업1팀") for tool in READ_TOOLS]


async def test_expense_tester_reaches_all_tools(testing: Gateway, ledger: Ledger) -> None:
    for tool in [*READ_TOOLS, TRANSFER]:
        done = await call(claims("expense-tester"), tool)
        assert done.error is None and done.call_id is not None
        assert read(testing.record(done.call_id)) == ("허용", "성공")
    # 시험 설정에서도 업무 에이전트의 권한은 같다.
    denied = await call(claims(), TRANSFER)
    assert denied.error is not None
    assert [name for name, _ in ledger.runs] == [*READ_TOOLS, TRANSFER]


async def test_old_handshake_has_the_same_boundary(production: Gateway, ledger: Ledger) -> None:
    """MCP는 연결을 여는 방식이 둘이다. 다른 시험은 클라이언트가 고르고, 여기서는 옛 방식을 쓴다."""
    results = {}
    for tool in (READ_TOOLS[0], TRANSFER):
        done = await Call(sign(claims()), str(uuid.uuid4()), mode="legacy").send(tool)
        assert done.call_id is not None
        results[tool] = read(production.record(done.call_id))
    assert results == {READ_TOOLS[0]: ("허용", "성공"), TRANSFER: ("거부", "실행 안 됨")}
    assert ledger.runs == [(READ_TOOLS[0], "영업1팀")]


async def test_expense_tester_is_unknown_in_production(production: Gateway, ledger: Ledger) -> None:
    done = await call(claims("expense-tester"), READ_TOOLS[0])
    assert done.error is not None and done.call_id is not None
    assert read(production.record(done.call_id)) == ("거부", "실행 안 됨")
    assert ledger.runs == []


async def test_tool_error_is_recorded(production: Gateway, ledger: Ledger) -> None:
    done = await call(claims(), READ_TOOLS[0], department="오류")
    assert done.error is None and done.result.is_error and done.call_id is not None
    assert read(production.record(done.call_id)) == ("허용", "실패")
    assert ledger.runs == [(READ_TOOLS[0], "오류")]


async def test_line_separators_in_input_stay_in_one_record(production: Gateway) -> None:
    department = '영업\u2028팀\n{"scope":"request"}'
    done = await call(claims(), READ_TOOLS[0], department)
    assert done.error is None and done.call_id is not None
    assert production.record(done.call_id)["audit.arguments"] == {"department": department}


async def test_incomplete_identity_is_denied(production: Gateway, ledger: Ledger) -> None:
    broken: dict[str, dict[str, Any]] = {
        "사용자 없음": {"sub": None},
        "사용자 형식": {"sub": "Finance 01"},
        "사용자 줄바꿈": {"sub": "finance-01\n"},
        "에이전트 없음": {"act": None},
        "에이전트 빈 객체": {"act": {}},
        "등록되지 않은 에이전트": {"act": {"sub": "other-agent"}},
        "세션 없음": {"sid": None},
        "세션 형식": {"sid": "1"},
        "실행 없음": {"run_id": None},
        "실행 형식": {"run_id": "1"},
    }
    for name, change in broken.items():
        payload = {key: value for key, value in {**claims(), **change}.items() if value is not None}
        done = await call(payload, READ_TOOLS[0])
        assert done.error is not None and done.call_id is not None, name
        record = production.record(done.call_id)
        assert read(record) == ("거부", "실행 안 됨"), name
        assert record["audit.tool"] == READ_TOOLS[0], name
        assert record["audit.arguments"] == {"department": "영업1팀"}, name

    # 호출 id가 없으면 기록을 트레이스 id로 찾는다.
    for call_id in (None, "not-a-uuid"):
        done = await Call(sign(claims()), call_id).send(READ_TOOLS[0])
        assert done.error is not None
        wait_until(lambda done=done: by_trace(production, done.trace_id))
        [record] = by_trace(production, done.trace_id)
        AUDIT_SCHEMA.validate(record)
        assert read(record) == ("거부", "실행 안 됨")
    assert ledger.runs == []


def by_trace(gateway: Gateway, trace_id: str) -> list[dict[str, Any]]:
    return [record for record in gateway.records() if record.get("trace.id") == trace_id]


async def test_invalid_tokens_are_denied(production: Gateway, ledger: Ledger) -> None:
    now = int(time.time())
    valid = claims()
    # 허용 오차가 있어도 확실히 지난 시각으로 한다.
    expired = {**valid, "iat": now - 7200, "exp": now - 3600}
    without_exp = {key: value for key, value in valid.items() if key != "exp"}
    tokens: dict[str, str | None] = {
        "토큰 없음": None,
        "토큰이 아닌 글": "not-a-token",
        "만료": sign(expired),
        "만료 시각 없음": sign(without_exp),
        "다른 키의 서명": sign(valid, OTHER_KEY),
        "서명 없음": sign(valid, None, "none"),
        "다른 발급자": sign({**valid, "iss": "other"}),
        "다른 대상": sign({**valid, "aud": "other"}),
    }
    for name, token in tokens.items():
        done = await Call(token, str(uuid.uuid4())).send(READ_TOOLS[0])
        assert done.error is not None, name
        wait_until(lambda done=done: by_trace(production, done.trace_id))
        for record in by_trace(production, done.trace_id):
            AUDIT_SCHEMA.validate(record)
            assert record["reason"] == "JwtAuth", name
            assert read(record) == ("거부", "실행 안 됨"), name
    assert ledger.runs == []
    # MCP 클라이언트는 연결 단계에서 막히므로, 도구 호출을 바로 보내는 경우도 본다.
    trace_id = secrets.token_hex(16)
    body = {"name": READ_TOOLS[0], "arguments": {"department": "영업1팀"}}
    response = httpx.post(
        f"http://127.0.0.1:{PORT}/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": body},
        headers={
            "Accept": "application/json, text/event-stream",
            "X-Tool-Call-Id": str(uuid.uuid4()),
            "traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01",
        },
        trust_env=False,
    )
    assert response.status_code == 401
    wait_until(lambda: by_trace(production, trace_id))
    assert ledger.runs == []
    # 같은 게이트웨이에서 정상 호출은 성공한다. 모두 막힌 것이 아니다.
    done = await call(valid, READ_TOOLS[0])
    assert done.error is None


async def test_records_survive_restart(production: Gateway) -> None:
    before = await call(claims(), READ_TOOLS[0])
    assert before.call_id is not None
    first = production.record(before.call_id)
    assert production.stop() == 0

    production.start()
    after = await call(claims(), READ_TOOLS[0])
    assert after.call_id is not None
    production.record(after.call_id)
    assert production.record(before.call_id) == first


def test_only_the_mcp_port_is_open(production: Gateway) -> None:
    assert is_open(PORT)
    for port in (15000, 15020, 15021):
        assert not is_open(port), port
    # 세션 키를 만들어 설정에 써 넣지 않았다.
    assert (production.directory / "config.yaml").read_text(encoding="utf-8") == production.config
