"""하네스의 상대편을 흉내 내는 가짜 모델과 가짜 MCP 서버(게이트웨이 자리)."""

import asyncio
import json
import os
import secrets
import shutil
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import psycopg.conninfo
import pytest
import uvicorn
from aiagenthub_harness import RunRequest
from jsonschema import Draft202012Validator
from jsonschema.validators import validator_for
from mcp.server.mcpserver import MCPServer
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from psycopg import sql

ROOT = Path(__file__).resolve().parents[3]
ARGUMENTS = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
ANSWER = "가용 잔액은 -1,200,000원입니다."
QUESTION = "영업1팀 국내출장비가 얼마나 남았어?"
SPAN = Draft202012Validator(
    json.loads(
        (ROOT / "contracts/telemetry/span-attributes.schema.json").read_text(encoding="utf-8")
    ),
    format_checker=validator_for({}).FORMAT_CHECKER,
)

type Reply = dict[str, Any] | tuple[int, Any] | None


def calls(*names: str) -> dict[str, Any]:
    """도구를 부르는 모델 응답. id는 실행이 달라도 겹치게 둔다."""
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_{index}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(ARGUMENTS)},
            }
            for index, name in enumerate(names)
        ],
    }


def answers(text: str = ANSWER) -> dict[str, Any]:
    return {"role": "assistant", "content": text}


def since_question(body: dict[str, Any]) -> list[dict[str, Any]]:
    """마지막 질문 뒤에 붙은 메시지."""
    messages = body["messages"]
    last = max(i for i, message in enumerate(messages) if message["role"] == "user")
    return messages[last + 1 :]


def one_by_one(body: dict[str, Any]) -> Reply:
    """도구 셋을 하나씩 부르고 답한다. 대화의 단계를 보고 정하므로 재개 뒤에도 맞게 돈다."""
    done = sum(message["role"] == "tool" for message in since_question(body))
    return calls(TOOLS[done]) if done < len(TOOLS) else answers()


class FakeModel:
    """Chat Completions 서버. reply가 응답을 정한다. 메시지, (상태, 본문), None(연결 끊기)."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.paths: list[str] = []
        self.reply: Callable[[dict[str, Any]], Reply] = one_by_one
        self.last_key = ""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                fake.paths.append(self.path)
                fake.last_key = self.headers["Authorization"].removeprefix("Bearer ")
                reply = fake.reply(body)
                if reply is None:
                    self.close_connection = True
                    return
                if isinstance(reply, dict):
                    finish = "tool_calls" if reply.get("tool_calls") else "stop"
                    finish = reply.get("finish_reason", finish)
                    choice = {"index": 0, "message": reply, "finish_reason": finish}
                    reply = (
                        200,
                        {
                            "id": "fake",
                            "object": "chat.completion",
                            "created": 0,
                            "model": body["model"],
                            "choices": [choice],
                            "usage": {
                                "prompt_tokens": 1,
                                "completion_tokens": 1,
                                "total_tokens": 2,
                            },
                        },
                    )
                status, content = reply
                data = (
                    content.encode() if isinstance(content, str) else json.dumps(content).encode()
                )
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                # openai 클라이언트의 재시도가 시험을 늦추지 않게 한다.
                self.send_header("retry-after-ms", "1")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@dataclass
class FakeGateway:
    """계약의 도구를 흉내 내는 MCP 서버. 받은 tools/call과 그 헤더를 남긴다."""

    url: str = ""
    received: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    behavior: dict[str, Callable[[], Any]] = field(default_factory=dict)
    reject: int | None = None  # 모든 요청에 돌려줄 HTTP 상태
    deny: bool = False  # agentgateway처럼 tools/call만 JSON-RPC 오류로 거부한다

    def count(self, tool: str) -> int:
        return sum(name == tool for name, _ in self.received)

    def app(self) -> Any:
        server = MCPServer("fake-ledger")

        def add(name: str) -> None:
            async def tool(department: str, expense_item: str, quarter: str) -> str:
                if name in self.behavior:
                    result = self.behavior[name]()
                    return await result if asyncio.iscoroutine(result) else result
                return f"{name}: {department} {expense_item} {quarter}"

            server.add_tool(tool, name=name, description=name)

        for name in [*TOOLS, "request_budget_transfer"]:
            add(name)
        inner = server.streamable_http_app()

        async def app(scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] != "http" or scope["method"] != "POST":
                return await inner(scope, receive, send)
            body, more = b"", True
            while more:
                message = await receive()
                body += message.get("body", b"")
                more = message.get("more_body", False)
            call = json.loads(body)
            denied = self.deny and call.get("method") == "tools/call"
            if self.reject is not None or denied:
                error = {"code": -32602, "message": "secret-detail"}
                content = {"jsonrpc": "2.0", "id": call.get("id"), "error": error}
                headers = [(b"content-type", b"application/json")]
                status = self.reject or 400
                await send({"type": "http.response.start", "status": status, "headers": headers})
                body = json.dumps(content).encode()
                return await send({"type": "http.response.body", "body": body})
            if call.get("method") == "tools/call":
                headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
                self.received.append((call["params"]["name"], headers))
            replayed = False

            async def replay() -> Any:
                nonlocal replayed
                if replayed:
                    return await receive()
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}

            await inner(scope, replay, send)

        return app


class CollectedSpan:
    def __init__(self, span: Any) -> None:
        self.name: str = span.name
        self.trace_id: str = span.trace_id.hex()
        self.span_id: str = span.span_id.hex()
        self.parent_id: str = span.parent_span_id.hex()
        self.failed: bool = span.status.code == span.status.STATUS_CODE_ERROR
        self.status_message: str = span.status.message
        self.duration: int = span.end_time_unix_nano - span.start_time_unix_nano
        self.events = list(span.events)
        self.attributes: dict[str, Any] = {
            item.key: getattr(item.value, item.value.WhichOneof("value"))
            for item in span.attributes
        }

    def json(self, name: str) -> Any:
        return json.loads(self.attributes[name])


class SpanCollector:
    """OTLP/HTTP로 트레이스를 받는 서버. 꺼내 볼 때마다 모든 스팬을 계약과 견준다."""

    def __init__(self) -> None:
        self.bodies: list[bytes] = []
        self.headers: list[dict[str, str]] = []
        self.delay = 0.0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                time.sleep(fake.delay)
                fake.headers.append({k.lower(): v for k, v in self.headers.items()})
                fake.bodies.append(body)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/traces"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def spans(self) -> list[CollectedSpan]:
        """받은 순서대로 준다."""
        found = []
        for body in list(self.bodies):
            for resource in ExportTraceServiceRequest.FromString(body).resource_spans:
                for scope in resource.scope_spans:
                    assert scope.scope.name == "aiagenthub_harness"
                    found += [CollectedSpan(span) for span in scope.spans]
        for span in found:
            SPAN.validate(span.attributes)
            assert not span.events  # 예외가 기록되지 않았다
        return found


@pytest.fixture
def collector(monkeypatch: pytest.MonkeyPatch) -> Iterator[SpanCollector]:
    fake = SpanCollector()
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", fake.url)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def model() -> Iterator[FakeModel]:
    fake = FakeModel()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
async def gateway() -> AsyncIterator[FakeGateway]:
    fake = FakeGateway()
    config = uvicorn.Config(
        fake.app(), host="127.0.0.1", port=0, log_config=None, timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    fake.url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/mcp"
    yield fake
    server.should_exit = True
    await serving


@pytest.fixture
def database() -> Iterator[str]:
    """빈 checkpoint 스키마와, contracts/db/README.md의 runtime처럼 권한을 줄인 역할."""
    admin_url = os.environ["TEST_DATABASE_ADMIN_URL"]
    name, password = f"harness_{uuid4().hex}", secrets.token_hex(8)
    role = sql.Identifier(name)
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(role))
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, password))
        info = psycopg.conninfo.conninfo_to_dict(admin_url)
        with psycopg.connect(admin_url, dbname=name, autocommit=True) as owner:
            owner.execute("CREATE SCHEMA checkpoint")
            owner.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA checkpoint TO {}").format(role))
        yield f"postgresql://{name}:{password}@{info['host']}:{info['port']}/{name}"
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(role))
        admin.execute(sql.SQL("DROP ROLE {}").format(role))


@pytest.fixture
def agent_dir(tmp_path: Path) -> Path:
    """고쳐도 되는 에이전트 정의의 사본."""
    target = tmp_path / "agent-defs"
    shutil.copytree(ROOT / "packages/agent-defs", target)
    return target


@pytest.fixture
def env(
    monkeypatch: pytest.MonkeyPatch,
    model: FakeModel,
    gateway: FakeGateway,
    database: str,
    agent_dir: Path,
) -> dict[str, str]:
    values = {
        "DATABASE_URL": database,
        "MODEL_BASE_URL": model.url,
        "MODEL_NAME": "fake-model",
        "MODEL_API_KEY": f"model-key-{secrets.token_hex(8)}",
        "MCP_GATEWAY_URL": gateway.url,
        "AGENT_DEFS_DIR": str(agent_dir),
        "TOOL_CONTRACTS_DIR": str(ROOT / "contracts/tools"),
        "TOOL_TIMEOUT_SECONDS": "20",
        "MODEL_TIMEOUT_SECONDS": "20",
        "LANGSMITH_TRACING": "false",
        "LANGSMITH_TRACING_V2": "false",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return values


@pytest.fixture
def ask() -> Callable[..., RunRequest]:
    """실행 요청을 만든다. 앞선 요청을 주면 그것을 재개하거나(message 없음) 이어서 묻는다."""

    def make(message: str | None = None, after: RunRequest | None = None) -> RunRequest:
        run_id = str(uuid4())
        resumed = after if message is None else None
        return RunRequest(
            session_id=after.session_id if after else str(uuid4()),
            run_id=run_id,
            message_id=resumed.message_id if resumed else run_id,
            message=resumed.message if resumed else message or QUESTION,
            agent_id="expense-agent",
            subject="user-1",
            tool_token=lambda: f"tool-token-{secrets.token_hex(8)}",
        )

    return make
