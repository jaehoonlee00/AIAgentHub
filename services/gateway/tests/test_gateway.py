"""실제 agentgateway로 토큰 확인, 행동 계약의 검사, 허용 규칙, 시간 제한, 감사 기록을 확인한다.

게이트웨이는 entrypoint.sh로 띄운다. 설정은 저장소의 것에서 주소 둘만 바꾼 사본이다.
바꾸는 것은 대상(MCP 서버)과 검사 서비스의 주소다.
듣는 포트는 설정에 적힌 9102를 그대로 쓴다. 검사 서비스는 통과와 거부를 고정해 답하는 가짜다.
진짜 검사 서비스의 판정은 services/gateway/contract-check/tests/가, 둘을 붙인 것은 종단 시험이 본다.
도는 동안 설정 파일이 바뀌는 경우만 여기서 진짜 검사 서비스를 붙여 본다.
"""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator, MutableMapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import grpc
import httpx
import jwt
import pytest
import uvicorn
from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc
from cryptography.hazmat.primitives.asymmetric import ec
from google.protobuf.json_format import MessageToDict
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
CHECK = "contract-check:9103"
PORT = 9102
READ_TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
METRIC = "query_budget_metric"
TRANSFER = "request_budget_transfer"
REQUESTS = "get_transfer_requests"
# 게이트웨이 뒤에 없는 도구다. 가짜 원장에는 두어, 거부된 호출이 닿지 않는 것을 본다(AC-08).
APPROVE = "approve_transfer_request"
REFERENCE = "contracts/gateway/reference-config.yaml"
# 실행 하나가 낼 수 있는 전용 신청의 수(ADR-T083-06). 기준 설정의 localRateLimit과 같다.
TRANSFERS_PER_RUN = 5
# 검사 서비스가 계약을 어긴 호출에 답하는 글의 꼴(contracts/gateway/README.md의 "거부의 글")
VIOLATION = "contract_violation budget_transfer.sufficient_balance below"
REJECTED = "mcp: mcpGuardrails rejected: "
UNCHECKED = "guardrail check failed"
NOT_ALLOWED = "control_denied not_allowed"
# 게이트웨이가 MCP 서버를 기다리는 시간(초). 응답 헤더까지, 그 뒤로는 MCP 메시지 사이마다 걸린다.
# contracts/common.md의 "시간 제한"
UPSTREAM_SECONDS = 25
# 파이썬 mcp SDK의 서버가 핑을 보내는 간격(초). 새 연결 방식에서는 첫 핑과 함께 응답 헤더가 온다.
SDK_PING_SECONDS = 15
# 부서 이름이 아래 글로 시작하면 뒤에 적힌 초만큼 미룬다.
SLOW = "느린 도구 "  # SDK의 서버 안에서 도구가 오래 걸린다. 원장의 조회가 느릴 때와 같다
SILENT = "말 없는 서버 "  # 응답 헤더도 보내지 않고 미룬다
STALLED = "멈춘 본문 "  # 헤더와 첫 조각을 보낸 뒤에 미룬다
Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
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
        # 도구 호출마다 받은 Authorization 헤더의 값들
        self.authorizations: list[list[str]] = []
        server = MCPServer("expense-ledger")
        for name in [*READ_TOOLS, METRIC, TRANSFER, REQUESTS, APPROVE]:
            server.add_tool(self.tool(name), name=name, description=name)
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.socket.getsockname()[1]}/mcp"
        config = uvicorn.Config(self.quiet(server.streamable_http_app()), log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, args=([self.socket],))

    def tool(self, name: str) -> Any:
        async def run(department: str) -> str:
            self.runs.append((name, department))
            if department == "오류":
                raise ToolError("시험용 오류")
            if department.startswith(SLOW):
                await asyncio.sleep(float(department.removeprefix(SLOW)))
            return f"{name}: {department}"

        return run

    def quiet(self, app: Any) -> Any:
        """응답 헤더를 보내는 때를 정할 수 있는 MCP 서버. SDK의 서버는 그때를 고를 수 없다.

        부서 이름이 SILENT나 STALLED로 시작하는 도구 호출에만 끼어든다. 나머지는 SDK가 받는다.
        """

        async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] != "http" or scope["method"] != "POST":
                await app(scope, receive, send)
                return
            body, more = b"", True
            while more:
                message = await receive()
                if message["type"] != "http.request":
                    return
                body += message.get("body", b"")
                more = message.get("more_body", False)
            name, department = called(body)
            if name:
                self.authorizations.append(
                    [v.decode() for k, v in scope["headers"] if k.lower() == b"authorization"]
                )
            kind = next((kind for kind in (SILENT, STALLED) if department.startswith(kind)), None)
            if kind is None:
                replayed = False

                async def replay() -> MutableMapping[str, Any]:
                    nonlocal replayed
                    if replayed:
                        return await receive()
                    replayed = True
                    return {"type": "http.request", "body": body, "more_body": False}

                await app(scope, replay, send)
                return

            self.runs.append((name, department))
            content = [{"type": "text", "text": f"{name}: {department}"}]
            result = {"content": content, "isError": False}
            reply = {"jsonrpc": "2.0", "id": json.loads(body)["id"], "result": result}
            answer = json.dumps(reply).encode()
            delay = float(department.removeprefix(kind))
            if kind == SILENT:
                await asyncio.sleep(delay)
                headers = [(b"content-type", b"application/json")]
                await send({"type": "http.response.start", "status": 200, "headers": headers})
                await send({"type": "http.response.body", "body": answer})
                return
            headers = [(b"content-type", b"text/event-stream"), (b"cache-control", b"no-cache")]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            await send({"type": "http.response.body", "body": b": start\n\n", "more_body": True})
            await asyncio.sleep(delay)
            await send({"type": "http.response.body", "body": b"data: " + answer + b"\n\n"})

        return wrapped

    def __enter__(self) -> "Ledger":
        self.thread.start()
        wait_until(lambda: self.server.started)
        return self

    def __exit__(self, *_: object) -> None:
        self.server.should_exit = True
        self.thread.join(10)


@dataclass(frozen=True)
class Asked:
    """게이트웨이가 검사 서비스에 보낸 물음 하나."""

    method: str
    services: list[str]
    params: bytes | None
    metadata: dict[str, Any]
    headers: list[tuple[str, bytes]]


class Check(ext_mcp_pb2_grpc.ExtMcpServicer):
    """통과와 거부를 고정해 답하는 가짜 검사 서비스. 받은 물음을 적어 둔다.

    reject에 글을 넣으면 그 글로 거부하고, fail이 참이면 gRPC 오류로 답한다.
    """

    def __init__(self) -> None:
        self.asked: list[Asked] = []
        self.reject: str | None = None
        self.fail = False
        self.server: grpc.Server | None = None
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.address = f"127.0.0.1:{self.port}"

    def CheckRequest(  # noqa: N802 (gRPC가 정한 이름)
        self, request: Any, context: grpc.ServicerContext
    ) -> Any:
        self.asked.append(
            Asked(
                method=request.method,
                services=list(request.service_names),
                params=request.mcp_request if request.HasField("mcp_request") else None,
                metadata=MessageToDict(request.metadata_context),
                headers=[(header.key, header.value) for header in request.headers],
            )
        )
        if self.fail:
            context.abort(grpc.StatusCode.INTERNAL, "시험용 오류")
        if self.reject is None:
            return ext_mcp_pb2.McpRequestResult(**{"pass": ext_mcp_pb2.Pass()})
        error = ext_mcp_pb2.AuthorizationError(
            code=ext_mcp_pb2.AuthorizationError.PERMISSION_DENIED, reason=self.reject
        )
        return ext_mcp_pb2.McpRequestResult(error=error)

    def start(self) -> None:
        assert self.server is None
        # 포트를 나눠 쓰지 않는다. 내렸다 올릴 때 같은 포트를 다시 쓴다.
        self.server = grpc.server(ThreadPoolExecutor(4), options=[("grpc.so_reuseport", 0)])
        ext_mcp_pb2_grpc.add_ExtMcpServicer_to_server(self, self.server)
        assert self.server.add_insecure_port(self.address) == self.port
        self.server.start()

    def stop(self) -> None:
        if self.server is not None:
            self.server.stop(0).wait()
            self.server = None

    def reset(self) -> None:
        self.asked.clear()
        self.reject, self.fail = None, False
        if self.server is None:
            self.start()

    def tools(self) -> list[str]:
        """물음마다 도구의 이름. 게이트웨이는 JSON-RPC의 params를 보낸다."""
        return [json.loads(asked.params or b"{}").get("name") for asked in self.asked]


class Gateway:
    def __init__(self, directory: Path, config: str, target: str, check: str) -> None:
        self.directory = directory
        self.audit = directory / "audit.log"
        # config는 services/gateway 아래의 이름이거나 저장소 뿌리에서 본 경로다.
        text = (ROOT / config if "/" in config else GATEWAY / config).read_text(encoding="utf-8")
        assert text.count(TARGET) == 1 and text.count(CHECK) == 1
        # 읽기 전용으로 붙는 것과 같게, 게이트웨이가 설정을 고쳐 쓰지 않는지도 본다.
        self.config = text.replace(TARGET, target).replace(CHECK, check)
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
            and (
                line.get("audit.method") == "tools/call"
                or line.get("reason") in ("JwtAuth", "RateLimit")
            )
        ]

    def record(self, call_id: str) -> dict[str, Any]:
        """기록은 응답이 끝난 뒤에 쓰이므로 잠깐 기다린다. 한 건만 있어야 한다."""

        def find() -> list[dict[str, Any]]:
            return [line for line in self.records() if line.get("audit.call_id") == call_id]

        wait_until(find)
        [found] = find()
        AUDIT_SCHEMA.validate(found)
        return found


def called(body: bytes) -> tuple[str, str]:
    """요청 본문이 도구 호출이면 (도구, 부서), 아니면 빈 글 둘."""
    request = json.loads(body) if body else None
    if not isinstance(request, dict) or request.get("method") != "tools/call":
        return "", ""
    params = request.get("params")
    arguments = params.get("arguments") if isinstance(params, dict) else None
    department = arguments.get("department") if isinstance(arguments, dict) else None
    if not isinstance(params, dict) or not isinstance(department, str):
        return "", ""
    return str(params.get("name")), department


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
    if reason in ("JwtAuth", "Authorization", "RateLimit"):
        return "거부", "실행 안 됨"
    if str(record.get("error", "")).startswith(REJECTED):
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
    token: str | None, call_id: str | None, trace_id: str, mode: Any, step_id: str | None = None
) -> AsyncGenerator[Client]:
    """하네스처럼 호출마다 새로 연결한다. 헤더는 연결의 모든 요청에 실린다."""
    headers = {"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if call_id is not None:
        headers["X-Tool-Call-Id"] = call_id
    if step_id is not None:
        headers["X-Tool-Step-Id"] = step_id
    async with create_mcp_http_client(headers=headers) as http:
        url = f"http://127.0.0.1:{PORT}/mcp"
        # 결과의 형식을 보려고 도구 목록을 따로 묻지 않게 한다. 거부가 그 단계에서 나면 안 된다.
        async with Client(
            streamable_http_client(url, http_client=http), validate_tool_results=False, mode=mode
        ) as client:
            yield client


class Call:
    def __init__(
        self,
        token: str | None,
        call_id: str | None = None,
        mode: str = "auto",
        step_id: str | None = None,
    ) -> None:
        self.token = token
        self.mode = mode
        self.call_id = call_id
        self.step_id = step_id
        self.trace_id = secrets.token_hex(16)
        self.result: Any = None
        self.error: BaseException | None = None

    async def send(self, tool: str, department: str = "영업1팀") -> "Call":
        try:
            async with connect(
                self.token, self.call_id, self.trace_id, self.mode, self.step_id
            ) as client:
                self.result = await client.call_tool(tool, {"department": department})
        except Exception as error:
            self.error = error
        return self


async def call(
    payload: dict[str, Any], tool: str, department: str = "영업1팀", step_id: str | None = None
) -> Call:
    return await Call(sign(payload), str(uuid.uuid4()), step_id=step_id).send(tool, department)


@pytest.fixture(scope="module")
def ledger() -> Iterator[Ledger]:
    with Ledger() as server:
        yield server


@pytest.fixture(scope="module")
def check_service() -> Iterator[Check]:
    service = Check()
    try:
        yield service
    finally:
        service.stop()


@pytest.fixture(autouse=True)
def no_leftover_runs(request: pytest.FixtureRequest) -> None:
    request.getfixturevalue("ledger").runs.clear()


@pytest.fixture
def check(check_service: Check) -> Check:
    """떠 있고 모든 물음에 통과로 답하는 검사 서비스. 시험이 답을 바꾸거나 내린다."""
    check_service.reset()
    return check_service


def serve(directory: Path, config: str, ledger: Ledger, check: Check) -> Iterator[Gateway]:
    gateway = Gateway(directory, config, ledger.url, check.address)
    gateway.start()
    try:
        yield gateway
    finally:
        gateway.stop()


@pytest.fixture
def production(tmp_path: Path, ledger: Ledger, check: Check) -> Iterator[Gateway]:
    yield from serve(tmp_path, "config.yaml", ledger, check)


@pytest.fixture
def reference(tmp_path: Path, ledger: Ledger, check: Check) -> Iterator[Gateway]:
    """기준 설정 그대로. 바꾸는 것은 다른 설정과 같이 주소 둘뿐이다."""
    yield from serve(tmp_path, REFERENCE, ledger, check)


@pytest.fixture
def testing(tmp_path: Path, ledger: Ledger, check: Check) -> Iterator[Gateway]:
    yield from serve(tmp_path, "config.test.yaml", ledger, check)


AGENT_TOOLS = [METRIC, *READ_TOOLS, TRANSFER, REQUESTS]


@pytest.mark.parametrize("config", ["reference", "production"])
async def test_expense_agent_reaches_its_tools_and_not_the_approval(
    request: pytest.FixtureRequest, ledger: Ledger, check: Check, config: str
) -> None:
    """시연 에이전트는 조회와 전용 신청을 부르고 승인은 부르지 못한다(AC-08의 새 대상).

    기준 설정 그대로와 운영 설정에서 같다. 승인 도구는 가짜 원장에 있어도 닿지 않는다.
    """
    gateway: Gateway = request.getfixturevalue(config)
    for tool in AGENT_TOOLS:
        payload = claims()
        done = await call(payload, tool)
        assert done.error is None and not done.result.is_error
        assert done.call_id is not None
        record = gateway.record(done.call_id)
        assert read(record) == ("허용", "성공")
        assert record["audit.user"] == payload["sub"]
        assert record["audit.agent"] == "expense-agent"
        assert record["audit.session_id"] == payload["sid"]
        assert record["audit.run_id"] == payload["run_id"]
        assert record["audit.tool"] == tool
        assert record["audit.arguments"] == {"department": "영업1팀"}
        assert record["trace.id"] == done.trace_id

    denied = await call(claims(), APPROVE)
    assert denied.error is not None and denied.call_id is not None
    record = gateway.record(denied.call_id)
    assert read(record) == ("거부", "실행 안 됨")
    assert record["reason"] == "Authorization" and record["http.status"] == 400
    assert record["error"] == f"mcp: authorization denied for tool: {APPROVE}"
    assert record["audit.tool"] == APPROVE and record["audit.agent"] == "expense-agent"
    assert record["trace.id"] == denied.trace_id
    # 검사 서비스에는 왔고(먼저 돈다) 통과로 답했다. 막은 것은 허용 규칙이다.
    assert check.tools() == [*AGENT_TOOLS, APPROVE]
    assert ledger.runs == [(tool, "영업1팀") for tool in AGENT_TOOLS]


async def test_expense_tester_reaches_all_tools(testing: Gateway, ledger: Ledger) -> None:
    for tool in [*READ_TOOLS, TRANSFER]:
        done = await call(claims("expense-tester"), tool)
        assert done.error is None and done.call_id is not None
        assert read(testing.record(done.call_id)) == ("허용", "성공")
    # 시험 설정에서도 업무 에이전트의 권한은 같다.
    denied = await call(claims(), APPROVE)
    assert denied.error is not None
    # 시험용 에이전트에게도 승인과 신청 조회는 열려 있지 않다.
    for tool in (APPROVE, REQUESTS, METRIC):
        assert (await call(claims("expense-tester"), tool)).error is not None, tool
    assert [name for name, _ in ledger.runs] == [*READ_TOOLS, TRANSFER]


async def test_old_handshake_has_the_same_boundary(production: Gateway, ledger: Ledger) -> None:
    """MCP는 연결을 여는 방식이 둘이다. 다른 시험은 클라이언트가 고르고, 여기서는 옛 방식을 쓴다."""
    results = {}
    for tool in (READ_TOOLS[0], TRANSFER, APPROVE):
        done = await Call(sign(claims()), str(uuid.uuid4()), mode="legacy").send(tool)
        assert done.call_id is not None
        results[tool] = read(production.record(done.call_id))
    assert results == {
        READ_TOOLS[0]: ("허용", "성공"),
        TRANSFER: ("허용", "성공"),
        APPROVE: ("거부", "실행 안 됨"),
    }
    assert ledger.runs == [(READ_TOOLS[0], "영업1팀"), (TRANSFER, "영업1팀")]


async def rate_limited(gateway: Gateway, done: Call) -> dict[str, Any]:
    """수를 넘겨 막힌 호출인지 보고 그 감사 기록을 준다. 기록에는 도구와 입력이 없다."""
    assert done.error is None and done.result.is_error and done.call_id is not None
    [content] = done.result.content
    assert content.text.startswith("rate limit exceeded")
    assert f"limit {TRANSFERS_PER_RUN}, remaining 0" in content.text
    record = gateway.record(done.call_id)
    assert record["reason"] == "RateLimit" and record["error"] == "mcp: rate limit exceeded"
    assert read(record) == ("거부", "실행 안 됨")
    # 무엇을 불렀는지는 기록에 없다(까닭은 확인하지 않았다). 신원과 접수 키는 있다.
    assert not record.keys() & {"audit.method", "audit.tool", "audit.arguments", "audit.is_error"}
    assert record["trace.id"] == done.trace_id
    return record


@pytest.mark.parametrize("config", ["reference", "production"])
async def test_transfers_of_one_run_are_limited(
    request: pytest.FixtureRequest, ledger: Ledger, check: Check, config: str
) -> None:
    """실행 하나가 내는 전용 신청은 다섯까지다. 조회와 다른 실행에는 걸리지 않는다."""
    gateway: Gateway = request.getfixturevalue(config)
    payload = claims()
    for _ in range(TRANSFERS_PER_RUN):
        done = await call(payload, TRANSFER)
        assert done.error is None and not done.result.is_error
    for _ in range(2):
        step_id = str(uuid.uuid4())
        over = await Call(sign(payload), str(uuid.uuid4()), step_id=step_id).send(TRANSFER)
        record = await rate_limited(gateway, over)
        assert record["audit.run_id"] == payload["run_id"]
        assert record["audit.user"] == payload["sub"] and record["audit.agent"] == "expense-agent"
        assert record["audit.step_id"] == step_id
    # 수를 넘긴 호출은 검사 서비스에 묻기 전에 끝난다. 원장에도 닿지 않는다.
    assert check.tools() == [TRANSFER] * TRANSFERS_PER_RUN
    assert ledger.runs == [(TRANSFER, "영업1팀")] * TRANSFERS_PER_RUN

    # 같은 실행의 조회는 그대로 된다. 신청의 조회도 그렇다.
    for tool in (READ_TOOLS[0], REQUESTS):
        done = await call(payload, tool)
        assert done.error is None and not done.result.is_error, tool
    # 실행이 같으면 세션이나 사용자가 달라도 같은 통이다. 실행 id는 진입 API가 서명한 값이다.
    same_run = {**claims(), "sub": "fin-kim", "run_id": payload["run_id"]}
    await rate_limited(gateway, await call(same_run, TRANSFER))
    # 다른 실행은 처음부터 센다.
    done = await call(claims(), TRANSFER)
    assert done.error is None and not done.result.is_error


async def test_refused_transfers_are_counted(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    """수를 세는 것이 검사보다 먼저다. 검사 서비스나 허용 규칙이 거부한 신청도 통에서 빠진다."""
    payload = claims()
    check.reject = "policy_denied over_limit"
    for _ in range(TRANSFERS_PER_RUN):
        done = await call(payload, TRANSFER)
        assert done.error is None and done.result.is_error and done.call_id is not None
        assert testing.record(done.call_id)["error"] == REJECTED + "policy_denied over_limit"
    check.reject = None
    # 통과할 신청도 이제 막힌다. 거부된 다섯이 통을 비웠다.
    await rate_limited(testing, await call(payload, TRANSFER))
    assert len(check.asked) == TRANSFERS_PER_RUN and ledger.runs == []

    # 허용되지 않은 에이전트의 신청도 센다. 여섯째는 허용 규칙까지 가지 않는다.
    check.asked.clear()
    baseline = claims("expense-baseline")
    for _ in range(TRANSFERS_PER_RUN):
        done = await call(baseline, TRANSFER)
        assert done.error is not None and done.call_id is not None
        assert testing.record(done.call_id)["reason"] == "Authorization"
    await rate_limited(testing, await call(baseline, TRANSFER))
    assert len(check.asked) == TRANSFERS_PER_RUN and ledger.runs == []


async def test_limit_starts_over_after_restart(production: Gateway, ledger: Ledger) -> None:
    """통은 게이트웨이의 메모리에 있다. 다시 띄우면 처음부터 센다(ADR-T083-06이 받아들인 것)."""
    payload = claims()
    for _ in range(TRANSFERS_PER_RUN):
        assert (await call(payload, TRANSFER)).error is None
    await rate_limited(production, await call(payload, TRANSFER))
    assert production.stop() == 0
    production.start()
    done = await call(payload, TRANSFER)
    assert done.error is None and not done.result.is_error
    assert len(ledger.runs) == TRANSFERS_PER_RUN + 1


async def test_failed_transfer_is_not_sent_again(production: Gateway, ledger: Ledger) -> None:
    """게이트웨이는 실패한 호출을 다시 보내지 않는다. 다시 보내면 신청이 둘이 될 수 있다."""
    done = await call(claims(), TRANSFER, department="오류")
    assert done.error is None and done.result.is_error and done.call_id is not None
    assert read(production.record(done.call_id)) == ("허용", "실패")
    # 응답 헤더를 보내지 않고 끊는 서버에도 한 번만 보낸다.
    slow = await call(claims(), TRANSFER, department=f"{SILENT}{UPSTREAM_SECONDS + 3}")
    assert slow.error is not None and slow.call_id is not None
    assert production.record(slow.call_id)["error"].endswith("upstream call timeout")
    assert [name for name, _ in ledger.runs] == [TRANSFER, TRANSFER]


@pytest.mark.parametrize("agent", ["expense-tester", "expense-baseline"])
async def test_test_agents_are_unknown_in_production(
    production: Gateway, ledger: Ledger, agent: str
) -> None:
    done = await call(claims(agent), READ_TOOLS[0])
    assert done.error is not None and done.call_id is not None
    assert read(production.record(done.call_id)) == ("거부", "실행 안 됨")
    assert ledger.runs == []


async def test_tool_error_is_recorded(production: Gateway, ledger: Ledger) -> None:
    done = await call(claims(), READ_TOOLS[0], department="오류")
    assert done.error is None and done.result.is_error and done.call_id is not None
    assert read(production.record(done.call_id)) == ("허용", "실패")
    assert ledger.runs == [(READ_TOOLS[0], "오류")]


async def test_upstream_wait_is_limited(production: Gateway, ledger: Ledger) -> None:
    """제한 바로 아래의 지연은 성공하고 위의 지연은 게이트웨이가 끊는다. 호출을 함께 보낸다."""
    limit, sdk_limit = UPSTREAM_SECONDS, SDK_PING_SECONDS + UPSTREAM_SECONDS
    # (연결 방식, 부서, 끊기는 때). 끊기는 때가 없으면 성공해야 한다.
    cases: list[tuple[str, str, int | None]] = [
        ("auto", f"{SILENT}{limit - 3}", None),
        ("auto", f"{SILENT}{limit + 3}", limit),
        ("auto", f"{STALLED}{limit - 3}", None),
        ("auto", f"{STALLED}{limit + 3}", limit),
        # SDK의 서버는 새 방식에서 첫 핑(15초)과 함께 헤더를 보낸다. 그때부터 다시 잰다.
        # 핑은 MCP 메시지가 아니라서 그 뒤의 핑은 시간을 늘리지 못한다.
        ("auto", f"{SLOW}{sdk_limit - 3}", None),
        ("auto", f"{SLOW}{sdk_limit + 3}", sdk_limit),
        # 옛 방식에서는 헤더를 바로 보낸다.
        ("legacy", f"{SLOW}{limit - 3}", None),
        ("legacy", f"{SLOW}{limit + 3}", limit),
    ]
    started = time.monotonic()
    calls = await asyncio.gather(
        *(
            Call(sign(claims()), str(uuid.uuid4()), mode=mode).send(READ_TOOLS[1], department)
            for mode, department, _ in cases
        )
    )
    # 가장 오래 걸린 호출도 하네스의 기본 제한(60초)보다 먼저 끝난다.
    assert sdk_limit <= time.monotonic() - started < sdk_limit + 10

    for (_, department, cut), done in zip(cases, calls, strict=True):
        assert done.call_id is not None, department
        record = production.record(done.call_id)
        assert record["audit.tool"] == READ_TOOLS[1], department
        assert record["trace.id"] == done.trace_id, department
        if cut is None:
            assert done.error is None and not done.result.is_error, department
            assert read(record) == ("허용", "성공"), department
            assert record["http.status"] == 200, department
            continue
        assert done.error is not None, department
        assert "audit.is_error" not in record, department
        # 위쪽은 넉넉히 둔다. 다음으로 가까운 끊기는 때와는 15초 떨어져 있다.
        assert cut <= seconds(record) < cut + 5, department
        if department.startswith(SILENT):
            # 응답 헤더를 기다리다 끊었다. 실패로 읽힌다.
            assert read(record) == ("허용", "실패"), department
            assert record["reason"] == "MCP" and record["http.status"] == 500, department
            assert record["error"].endswith("upstream call timeout"), department
        else:
            # 헤더를 받은 뒤 결과를 기다리다 끊었다. 사유 없이 오류만 남아 알 수 없음으로 읽힌다.
            assert read(record) == ("허용", "알 수 없음"), department
            assert "reason" not in record and record["http.status"] == 200, department
            assert record["error"].endswith("response idle timeout"), department

    # 끊긴 호출도 MCP 서버에는 닿았다. 실패로 전해져도 도구는 실행됐을 수 있다.
    assert sorted(ledger.runs) == sorted((READ_TOOLS[1], department) for _, department, _ in cases)


def seconds(record: dict[str, Any]) -> float:
    """감사 기록의 `duration`. "30002ms" 꼴이다."""
    duration = record["duration"]
    assert duration.endswith("ms")
    return int(duration.removesuffix("ms")) / 1000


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


def call_body(tool: str, arguments: str = '{"department": "영업1팀"}') -> bytes:
    """도구 호출의 요청 본문. 인자는 JSON의 글 그대로 싣는다."""
    name = json.dumps(tool)
    head = '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": '
    return (head + f'{{"name": {name}, "arguments": {arguments}}}}}').encode()


async def send_raw(
    body: bytes,
    payload: dict[str, Any],
    call_ids: list[str],
    trace_id: str,
    step_ids: tuple[str, ...] = (),
) -> httpx.Response:
    """MCP 클라이언트가 만들지 못하는 요청을 보낸다.

    옛 방식으로 세션을 열고 본문을 그대로 싣는다.
    """
    headers = [
        ("Authorization", f"Bearer {sign(payload)}"),
        ("Accept", "application/json, text/event-stream"),
        ("Content-Type", "application/json"),
        ("traceparent", f"00-{trace_id}-{secrets.token_hex(8)}-01"),
        *(("X-Tool-Call-Id", call_id) for call_id in call_ids),
        *(("X-Tool-Step-Id", step_id) for step_id in step_ids),
    ]
    version = "2025-06-18"
    client = {"name": "test", "version": "1"}
    opening = {"protocolVersion": version, "capabilities": {}, "clientInfo": client}
    url = f"http://127.0.0.1:{PORT}/mcp"
    async with httpx.AsyncClient(trust_env=False, timeout=15) as http:
        opened = await http.post(
            url,
            headers=headers,
            json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": opening},
        )
        assert opened.status_code == 200, opened.text
        headers += [
            ("Mcp-Session-Id", opened.headers["mcp-session-id"]),
            ("MCP-Protocol-Version", version),
        ]
        ready = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        assert (await http.post(url, headers=headers, json=ready)).status_code == 202
        return await http.post(url, headers=headers, content=body)


async def test_check_is_asked_before_every_tool_call(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    """통과면 MCP 서버에 닿는다. 검사 서비스가 받는 것은 계약(contracts/gateway/README.md)대로다."""
    payload = claims("expense-tester")
    step_id = str(uuid.uuid4())
    done = await Call(sign(payload), str(uuid.uuid4()), step_id=step_id).send(TRANSFER)
    assert done.error is None and not done.result.is_error and done.call_id is not None
    record = testing.record(done.call_id)
    assert read(record) == ("허용", "성공") and record["audit.step_id"] == step_id
    assert ledger.runs == [(TRANSFER, "영업1팀")]

    # 연결을 여는 요청과 도구 목록에는 묻지 않는다. 도구 호출 하나에 물음 하나다.
    [asked] = check.asked
    assert asked.method == "tools/call" and asked.services == ["expense-ledger"]
    # JSON-RPC의 params다. 객체이고 name이 글자열이다. 아니면 진짜 검사 서비스는 gRPC 오류로 답한다.
    assert asked.params is not None
    params = json.loads(asked.params)
    assert isinstance(params, dict) and params["name"] == TRANSFER
    assert params["arguments"] == {"department": "영업1팀"}
    # 새 연결 방식의 클라이언트는 _meta를 함께 싣는다. 그 밖의 키는 없다.
    assert params.keys() <= {"name", "arguments", "_meta"}
    assert asked.metadata == {
        "user": payload["sub"],
        "agent": "expense-tester",
        "session_id": payload["sid"],
        "run_id": payload["run_id"],
        "call_id": done.call_id,
        "step_id": step_id,
    }
    # 도구 토큰은 넘어오지 않는다. 헤더의 이름은 대소문자를 가리지 않고 본다.
    assert [key.lower() for key, _ in asked.headers] == ["traceparent"]
    assert asked.headers[0][1].decode().split("-")[1] == done.trace_id
    token = sign(payload).encode()
    sent = b"".join([asked.params, *(value for _, value in asked.headers)])
    assert token not in sent and b"Bearer" not in sent
    assert token.decode() not in json.dumps(asked.metadata)

    # 접수 키가 없는 호출은 그 키가 빠진 채로 온다. 감사 기록에도 없다. 게이트웨이는 막지 않는다.
    check.asked.clear()
    without = await call(payload, TRANSFER)
    assert without.error is None and without.call_id is not None
    assert "audit.step_id" not in testing.record(without.call_id)
    assert check.asked[0].metadata.keys() == {"user", "agent", "session_id", "run_id", "call_id"}


@pytest.mark.parametrize(
    "carried",
    [
        pytest.param({"roles": ["finance_officer"], "owns": ["영업2팀"]}, id="값이 있다"),
        pytest.param({"roles": [], "owns": []}, id="둘 다 비었다"),
        pytest.param({"roles": [], "owns": ["영업2팀"]}, id="하나만 비었다"),
        pytest.param({"roles": []}, id="하나만 있다"),
        pytest.param({"roles": "finance_officer", "owns": [1, None]}, id="형식이 틀렸다"),
    ],
)
async def test_the_roles_in_the_token_reach_the_check_unchanged(
    testing: Gateway, ledger: Ledger, check: Check, carried: dict[str, Any]
) -> None:
    """빈 목록과 없는 것이 갈려야 검사 서비스가 자료의 방식을 견준다. 형식은 검사 서비스가 본다."""
    payload = claims("expense-tester") | carried
    done = await call(payload, TRANSFER, step_id=str(uuid.uuid4()))
    assert done.error is None and done.call_id is not None
    [asked] = check.asked
    assert {key: asked.metadata[key] for key in ("roles", "owns") if key in asked.metadata} == (
        carried
    )
    # 감사 기록에는 역할과 부서를 남기지 않는다.
    line = json.dumps(testing.record(done.call_id), ensure_ascii=False)
    assert "finance_officer" not in line and "영업2팀" not in line


@pytest.mark.parametrize(
    ("config", "agent", "tool"),
    [("production", "expense-agent", READ_TOOLS[0]), ("testing", "expense-tester", TRANSFER)],
)
async def test_tool_token_is_passed_to_the_ledger_only(
    request: pytest.FixtureRequest, ledger: Ledger, check: Check, config: str, agent: str, tool: str
) -> None:
    """MCP 서버는 보낸 것과 같은 Authorization을 받는다. 검사 서비스에는 여전히 가지 않는다.

    원장 MCP 서버가 그 토큰을 다시 검증해 신청한 사람을 읽는다(ADR-T083-02).
    """
    gateway: Gateway = request.getfixturevalue(config)
    token = sign(claims(agent))
    ledger.authorizations.clear()  # 가짜 원장은 시험들이 함께 쓴다
    done = await Call(token, str(uuid.uuid4())).send(tool)
    assert done.error is None and not done.result.is_error and done.call_id is not None
    assert read(gateway.record(done.call_id)) == ("허용", "성공")
    assert ledger.authorizations == [[f"Bearer {token}"]]
    [asked] = check.asked
    assert [key.lower() for key, _ in asked.headers] == ["traceparent"]
    seen = b"".join([asked.params or b"", *(value for _, value in asked.headers)])
    assert token.encode() not in seen and b"Bearer" not in seen
    assert token not in json.dumps(asked.metadata)
    # 감사 기록에도 토큰은 없다.
    assert token not in json.dumps(gateway.records())

    # 토큰이 없거나 틀린 호출은 게이트웨이에서 끝난다. MCP 서버는 아무것도 받지 않는다.
    ledger.authorizations.clear()
    for bad in (None, sign(claims(agent), OTHER_KEY)):
        denied = await Call(bad, str(uuid.uuid4())).send(tool)
        assert denied.error is not None
    assert ledger.authorizations == []


async def test_rejected_call_does_not_reach_the_ledger(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    check.reject = VIOLATION
    done = await call(claims("expense-tester"), TRANSFER)
    # 부른 쪽은 검사 서비스의 글이 든 도구의 오류 결과를 받는다.
    assert done.error is None and done.result.is_error and done.call_id is not None
    assert [item.text for item in done.result.content] == [VIOLATION]
    record = testing.record(done.call_id)
    assert record["error"] == REJECTED + VIOLATION
    assert record["reason"] == "MCP" and record["http.status"] == 200
    assert "audit.is_error" not in record
    assert record["audit.tool"] == TRANSFER and record["audit.agent"] == "expense-tester"
    assert read(record) == ("거부", "실행 안 됨")
    assert ledger.runs == []

    # 답을 통과로 돌리면 같은 호출이 닿는다. 막은 것은 검사 서비스의 답이다.
    check.reject = None
    again = await call(claims("expense-tester"), TRANSFER)
    assert again.error is None and not again.result.is_error
    assert ledger.runs == [(TRANSFER, "영업1팀")]


@pytest.mark.parametrize("failure", ["내려감", "gRPC 오류"])
async def test_no_tool_runs_while_the_check_cannot_answer(
    production: Gateway, ledger: Ledger, check: Check, failure: str
) -> None:
    """failClosed. 계약이 없는 조회 도구도, 신원이 빠진 호출도 실행되지 않는다."""
    if failure == "내려감":
        check.stop()
    else:
        check.fail = True
    for tool in [METRIC, *READ_TOOLS]:
        done = await call(claims(), tool)
        # 도구의 오류 결과가 아니라 JSON-RPC 오류(-32603)로 돌아온다.
        assert done.error is not None and UNCHECKED in str(flat(done.error)), tool
        assert [getattr(error, "code", None) for error in flat(done.error)] == [-32603], tool
        assert done.call_id is not None
        record = production.record(done.call_id)
        assert record["error"] == REJECTED + UNCHECKED, tool
        assert record["reason"] == "MCP" and "audit.is_error" not in record
        assert read(record) == ("거부", "실행 안 됨"), tool
    # 검사는 신원을 보는 규칙보다 먼저 돈다. 신원이 빠진 호출도 같은 글로 막히고 기록이 계약에 맞다.
    payload = {key: value for key, value in claims().items() if key != "sid"}
    done = await call(payload, READ_TOOLS[0])
    assert done.error is not None and done.call_id is not None
    record = production.record(done.call_id)
    assert record["error"] == REJECTED + UNCHECKED and "audit.session_id" not in record
    assert ledger.runs == []

    # 검사 서비스가 돌아오면 게이트웨이를 다시 띄우지 않아도 호출이 닿는다.
    check.reset()
    done = await call(claims(), READ_TOOLS[0])
    assert done.error is None and not done.result.is_error
    assert ledger.runs == [(READ_TOOLS[0], "영업1팀")]


async def test_rules_changed_while_running_stop_every_tool_call(
    tmp_path: Path, ledger: Ledger
) -> None:
    """agentgateway는 설정 파일이 바뀌면 다시 띄우지 않아도 새 allow 규칙을 쓴다.

    검사 서비스의 규칙은 시작할 때 읽은 것이다. 그대로 답하면 새로 허용된 에이전트의
    계약 걸린 호출을 "게이트웨이가 거부할 호출"로 보고 넘겨, 검사 없이 실행된다.
    그래서 진짜 검사 서비스를 붙여, 파일이 바뀐 뒤에는 어떤 도구도 실행되지 않음을 본다.
    """
    port = free_port()
    gateway = Gateway(tmp_path, "config.test.yaml", ledger.url, f"127.0.0.1:{port}")
    config = tmp_path / "config.yaml"
    (tmp_path / "decisions").mkdir()
    checker = subprocess.Popen(
        [sys.executable, "-m", "aiagenthub_contract_check", "--port", str(port)],
        env={
            "PATH": os.environ["PATH"],
            "CONTEXT_PACKAGES_DIR": str(ROOT / "packages/context"),
            "CONTRACT_CHECK_GATEWAY_CONFIG": str(config),
            "CONTRACT_LOOKUP_URL": ledger.url,
            "CONTRACT_DECISION_LOG_PATH": str(tmp_path / "decisions" / "decisions.jsonl"),
            "CONTROLS_FILE": str(ROOT / "packages/policy/controls.yaml"),
            # 정책까지 가는 호출이 없다. 아무것도 듣지 않는 주소를 준다.
            "POLICY_URL": f"http://127.0.0.1:{free_port()}",
        },
        stdout=subprocess.DEVNULL,
    )
    try:
        wait_until(lambda: is_open(port) or checker.poll() is not None)
        assert checker.poll() is None, "검사 서비스가 시작하다 끝났다"
        gateway.start()

        # 바뀌기 전: 계약이 없는 조회는 닿고, expense-baseline의 이체는 검사 서비스가 스스로 막는다.
        # 통제 선언에 든 도구라 allow에 넘기지 않는다(M3).
        done = await call(claims("expense-baseline"), READ_TOOLS[0])
        assert done.error is None and not done.result.is_error
        denied = await call(claims("expense-baseline"), TRANSFER, step_id=str(uuid.uuid4()))
        assert denied.error is None and denied.result.is_error and denied.call_id is not None
        assert gateway.record(denied.call_id)["error"] == REJECTED + NOT_ALLOWED
        ledger.runs.clear()

        # 읽기 전용으로 붙인 파일도 호스트에서는 고쳐진다. 그 자리에서 이체를 허용한다.
        line = '"expense-baseline" && mcp.tool.name in ["get_budget_status"'
        assert gateway.config.count(line) == 1
        opened = line.replace("in [", f'in ["{TRANSFER}", ')
        config.write_text(gateway.config.replace(line, opened), encoding="utf-8")

        # 검사는 allow보다 먼저 돌아서, 고친 코드에서는 첫 호출부터 검사 서비스가 막는다.
        # 되풀이는 검사 서비스가 파일을 보지 않게 됐을 때를 위한 것이다. 그때는 게이트웨이가
        # 새 규칙을 읽는 순간(1.8.1에서 1초 안) 이체가 닿아 아래 단언이 깨진다.
        deadline = time.monotonic() + 15
        while True:
            done = await call(claims("expense-baseline"), TRANSFER, step_id=str(uuid.uuid4()))
            assert done.call_id is not None
            assert ledger.runs == []
            record = gateway.record(done.call_id)
            if record["error"] != REJECTED + NOT_ALLOWED:
                break
            assert time.monotonic() < deadline, "검사 서비스도 게이트웨이도 바뀐 설정을 보지 않았다"
            await asyncio.sleep(0.2)
        assert done.error is not None
        assert record["error"] == REJECTED + UNCHECKED and record["reason"] == "MCP"

        # 계약이 없는 도구도, 전부터 허용된 에이전트의 호출도 함께 막힌다.
        for agent, tool in [("expense-baseline", READ_TOOLS[0]), ("expense-tester", TRANSFER)]:
            done = await call(claims(agent), tool)
            assert done.error is not None and UNCHECKED in str(flat(done.error)), (agent, tool)
        assert ledger.runs == []
    finally:
        checker.terminate()
        checker.wait(15)
        if gateway.process is not None:
            gateway.stop()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def flat(error: BaseException) -> list[BaseException]:
    """MCP 클라이언트가 묶어 올린 예외를 편다."""
    if isinstance(error, BaseExceptionGroup):
        return [inner for item in error.exceptions for inner in flat(item)]
    return [error]


async def test_check_comes_before_the_rules_and_after_the_token(
    production: Gateway, ledger: Ledger, check: Check
) -> None:
    """허용되지 않은 호출과 신원이 빠진 호출도 검사 서비스에 온다. 통과로 답하면 규칙이 거부한다."""
    denied = await call(claims(), APPROVE)
    without_session = {key: value for key, value in claims().items() if key != "sid"}
    incomplete = await call(without_session, READ_TOOLS[0])
    for done in (denied, incomplete):
        assert done.error is not None and done.call_id is not None
        assert production.record(done.call_id)["reason"] == "Authorization"
    assert check.tools() == [APPROVE, READ_TOOLS[0]]
    # 토큰에 없는 값은 빈 값이 아니라 빠진 채로 온다.
    assert "session_id" not in check.asked[1].metadata
    assert check.asked[1].metadata.keys() == {"user", "agent", "run_id", "call_id"}

    # 서명이 틀린 토큰은 검사 서비스에 오지 않는다.
    check.asked.clear()
    forged = await Call(sign(claims(), OTHER_KEY), str(uuid.uuid4())).send(READ_TOOLS[0])
    assert forged.error is not None
    wait_until(lambda: by_trace(production, forged.trace_id))
    assert check.asked == [] and ledger.runs == []


async def test_check_and_ledger_see_the_same_arguments(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    """게이트웨이는 params를 읽어 다시 쓴다. 같은 키가 두 번 든 입력은 둘 다 뒤의 값으로 받는다."""
    call_id, trace_id = str(uuid.uuid4()), secrets.token_hex(16)
    body = call_body(TRANSFER, '{"department": "영업2팀", "department": "영업3팀"}')
    response = await send_raw(body, claims("expense-tester"), [call_id], trace_id)
    assert response.status_code == 200
    [asked] = check.asked
    # 검사 서비스에 오는 글에는 키가 하나뿐이다. 검사가 본 값과 실행되는 값이 같다.
    assert asked.params is not None and asked.params.count(b'"department"') == 1
    assert json.loads(asked.params)["arguments"] == {"department": "영업3팀"}
    assert ledger.runs == [(TRANSFER, "영업3팀")]
    assert testing.record(call_id)["audit.arguments"] == {"department": "영업3팀"}

    # 도구의 이름이 두 번 든 요청은 게이트웨이가 읽지 못한다. 묻지도 넘기지도 않는다.
    check.asked.clear()
    ledger.runs.clear()
    twice = b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": '
    twice += (
        f'"{TRANSFER}", "name": "{READ_TOOLS[0]}", "arguments": {{"department": "A"}}}}}}'.encode()
    )
    response = await send_raw(twice, claims("expense-tester"), [str(uuid.uuid4())], trace_id)
    assert response.status_code == 500
    assert check.asked == [] and ledger.runs == []


async def test_batched_calls_are_not_accepted(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    """JSON-RPC의 묶음 요청은 게이트웨이가 받지 않는다. 검사를 건너뛰는 길이 되지 않는다."""
    one = json.loads(call_body(READ_TOOLS[0]))
    body = json.dumps([one, {**one, "id": 2}]).encode()
    response = await send_raw(body, claims("expense-tester"), [str(uuid.uuid4())], "0" * 31 + "1")
    assert response.status_code == 400
    assert check.asked == [] and ledger.runs == []


async def test_two_call_id_headers_are_denied(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    """호출 id 헤더가 둘이면 검사 서비스와 require가 같은 값(목록)을 보고, require가 거부한다."""
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for call_ids in ([first, second], [first, first]):
        check.asked.clear()
        trace_id = secrets.token_hex(16)
        payload = claims("expense-tester")
        response = await send_raw(call_body(TRANSFER), payload, call_ids, trace_id)
        assert response.status_code == 400
        # 글자열이 아니라 목록으로 온다.
        # 진짜 검사 서비스는 형식이 틀린 값으로 보고 계산 없이 넘긴다.
        [asked] = check.asked
        assert asked.metadata["call_id"] == call_ids
        wait_until(lambda trace_id=trace_id: tool_calls(testing, trace_id))
        [record] = tool_calls(testing, trace_id)
        AUDIT_SCHEMA.validate(record)
        assert record["reason"] == "Authorization" and record["audit.call_id"] == call_ids
    assert ledger.runs == []


async def test_two_step_id_headers_reach_the_check_as_a_list(
    testing: Gateway, ledger: Ledger, check: Check
) -> None:
    """접수 키 헤더가 둘이면 검사 서비스에 목록으로 온다. 게이트웨이의 규칙은 이 값을 보지 않는다.

    진짜 검사 서비스는 글자열이 아닌 접수 키를 control_denied identity로 거부한다
    (contract-check/tests/test_controlled.py). 여기서는 그 답을 흉내 내 원장에 닿지 않는 것을 본다.
    """
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for step_ids in ((first, second), (first, first)):
        check.asked.clear()
        check.reject = "control_denied identity"
        call_id, trace_id = str(uuid.uuid4()), secrets.token_hex(16)
        payload = claims("expense-tester")
        response = await send_raw(call_body(TRANSFER), payload, [call_id], trace_id, step_ids)
        assert response.status_code == 200
        [asked] = check.asked
        assert asked.metadata["step_id"] == list(step_ids)
        record = testing.record(call_id)
        assert record["audit.step_id"] == list(step_ids)
        assert record["error"] == REJECTED + "control_denied identity"
        assert read(record) == ("거부", "실행 안 됨")
    assert ledger.runs == []


def tool_calls(gateway: Gateway, trace_id: str) -> list[dict[str, Any]]:
    return [
        line for line in by_trace(gateway, trace_id) if line.get("audit.method") == "tools/call"
    ]


async def test_expense_baseline_reads_only_in_the_test_config(
    testing: Gateway, ledger: Ledger
) -> None:
    """기준선 구성의 시험용 에이전트는 M1의 조회 도구 셋만 쓴다.

    시맨틱 조회와 전용 신청은 막힌다.
    """
    for tool in READ_TOOLS:
        done = await call(claims("expense-baseline"), tool)
        assert done.error is None and done.call_id is not None, tool
        assert read(testing.record(done.call_id)) == ("허용", "성공"), tool
    for tool in (METRIC, TRANSFER):
        done = await call(claims("expense-baseline"), tool)
        assert done.error is not None and done.call_id is not None, tool
        assert testing.record(done.call_id)["reason"] == "Authorization", tool
    assert [name for name, _ in ledger.runs] == READ_TOOLS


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
