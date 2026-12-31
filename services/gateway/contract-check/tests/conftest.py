"""검사 서비스의 시험이 함께 쓰는 것.

조회 도구(query_budget_metric)를 흉내 내는 MCP 서버, 정해진 답을 주는 가짜 OPA, 임시 패키지,
gRPC로 묻는 도우미가 있다. 게이트웨이, 진짜 원장 MCP 서버, 진짜 OPA 없이 돈다.
"""

import asyncio
import http.server
import json
import shutil
import socket
import threading
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path
from typing import Any

import grpc
import pytest
import uvicorn
from aiagenthub_context import Package, default_bindings, load_packages
from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc
from aiagenthub_contract_check.controls import Control, parse_controls
from aiagenthub_contract_check.lookup import LedgerLookup
from aiagenthub_contract_check.policy import OpaPolicy
from aiagenthub_contract_check.record import DecisionLog
from aiagenthub_contract_check.rules import load_allow_rules
from aiagenthub_contract_check.service import ContractChecker
from jsonschema import Draft202012Validator
from mcp.server.lowlevel import Server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
)

ROOT = Path(__file__).resolve().parents[4]
PACKAGE_ID = "finance-budget"
PACKAGE_FILE = ROOT / "packages/context" / PACKAGE_ID / "package.yaml"
LOOKUP_TOOL = "query_budget_metric"
TRANSFER = "request_budget_transfer"
CONTROLS_FILE = ROOT / "packages/policy/controls.yaml"
# 정책 자료의 판처럼 생긴 값. 가짜 OPA가 판정마다 돌려준다.
DATA_VERSION = "b17ab522cdc281da8768f38cf9bf25c2c2797b4f9ac10b972cbdf8ab73fd4f29"
POLICY_PATH = "/v1/data/aiagenthub/transfer/request"

# 시험 설정(services/gateway/config.test.yaml)과 같은 모양이다.
# 전용 신청은 시험용 에이전트에게만 열려 있다.
# 기준 설정의 require를 그대로 옮긴 것이다. 줄이 길다.
# ruff: noqa: E501
GATEWAY_CONFIG = """\
mcp:
  policies:
    mcpAuthorization:
      rules:
      - require: >-
          type(jwt.sub) == string && jwt.sub.matches("^[a-z0-9][a-z0-9._-]{0,63}$") &&
          type(jwt.act.sub) == string && jwt.act.sub.matches("^[a-z0-9][a-z0-9._-]{0,63}$") &&
          type(jwt.sid) == string && jwt.sid.matches("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$") &&
          type(jwt.run_id) == string && jwt.run_id.matches("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$") &&
          request.headers["x-tool-call-id"].matches("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
      - allow: 'jwt.act.sub == "expense-agent" && mcp.tool.name in ["query_budget_metric"]'
      - allow: 'jwt.act.sub == "expense-tester" && mcp.tool.name in ["request_budget_transfer"]'
"""

# docs/prd/prd-m2.md 4.6절의 칸 가운데 시험에 쓰는 것. (편성, 집행, 약정). 지어낸 금액이다.
CELLS: dict[tuple[str, str, str], tuple[int, int, int]] = {
    ("영업2팀", "국내출장비", "2026-Q4"): (6_000_000, 2_100_000, 0),  # 가용 잔액 3,900,000
    ("영업3팀", "해외출장비", "2026-Q4"): (5_000_000, 3_200_000, 2_200_000),  # 가용 -400,000
    ("영업1팀", "국내출장비", "2026-Q4"): (6_000_000, 6_450_000, 300_000),
}


def lookup_tool_file() -> Path:
    """query_budget_metric이 든 도구 파일."""
    path = ROOT / "contracts/tools/expense-ledger.json"
    assert LOOKUP_TOOL in _tools(path), "query_budget_metric이 든 도구 파일이 없다"
    return path


def _tools(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    return {tool["name"]: tool for tool in document["tools"]}


def lookup_tool() -> dict[str, Any]:
    return _tools(lookup_tool_file())[LOOKUP_TOOL]


class FakeLedger:
    """조회 도구를 흉내 내는 MCP 서버. 패키지의 정의로 이름을 풀고 CELLS의 값으로 계산한다.

    alter로 정직한 결과를 바꾸고, delay로 답을 늦추고, fail로 도구의 오류(isError)를 낸다.
    """

    def __init__(self) -> None:
        self.package: Package | None = None
        self.alter: Callable[[dict[str, Any]], Any] | None = None
        self.delay = 0.0
        self.fail = False
        self.received: list[dict[str, Any]] = []
        self._input = Draft202012Validator(lookup_tool()["inputSchema"])
        server = Server("expense-ledger", on_list_tools=self._list, on_call_tool=self._call)
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self._socket.getsockname()[1]}/mcp"
        app = server.streamable_http_app(stateless_http=True, host="127.0.0.1")
        config = uvicorn.Config(app, log_level="warning", lifespan="on")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, args=([self._socket],))

    def __enter__(self) -> "FakeLedger":
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)
        self._socket.close()

    def reset(self, package: Package) -> None:
        self.package = package
        self.alter = None
        self.delay = 0.0
        self.fail = False
        self.received = []

    async def _list(self, ctx: Any, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[])

    async def _call(self, ctx: Any, params: CallToolRequestParams) -> CallToolResult:
        arguments = params.arguments or {}
        self.received.append({"tool": params.name, **arguments})
        if self.delay:
            await asyncio.sleep(self.delay)
        # 진짜 서버처럼 입력을 도구 파일의 inputSchema로 먼저 본다(연도의 범위 등).
        if self.fail or params.name != LOOKUP_TOOL or not self._input.is_valid(arguments):
            return CallToolResult(content=[TextContent(text="조회하지 못했다.")], is_error=True)
        content = self.answer(arguments)
        if self.alter is not None:
            content = self.alter(content)
        text = json.dumps(content, ensure_ascii=False)
        return CallToolResult(content=[TextContent(text=text)], structured_content=content)

    def answer(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        """계약(contracts/tools/)대로 낸 정직한 결과."""
        package = self.package
        assert package is not None
        context = {"context": {"package": package.id, "version": package.version}}
        metric = package.resolve_metric(arguments["metric"])
        departments = package.resolve_organization(arguments["organization"])
        items = package.resolve_expense_scope(arguments["expense_scope"])
        period = package.resolve_period(arguments.get("period"))
        named = {
            "metric": (metric, arguments["metric"]),
            "organization": (departments, arguments["organization"]),
            "expense_scope": (items, arguments["expense_scope"]),
            "period": (period, arguments.get("period")),
        }
        undefined = [{"kind": kind, "name": name} for kind, (hit, name) in named.items() if not hit]
        if metric is None or departments is None or items is None or period is None:
            return {
                "status": "undefined",
                "message": "정의에 없다",
                "undefined": undefined,
            } | context
        quarters = [f"{arguments['year']}-Q{quarter}" for quarter in period.quarters]
        cells = list(product(departments.values, items.values, quarters))
        missing = [
            {"department": d, "expense_item": i, "quarter": q}
            for d, i, q in cells
            if (d, i, q) not in CELLS
        ]
        body = {
            "metric": {
                "ref": metric.ref,
                "label": package.metric(metric.metric)["label"],
                "unit": package.metric_unit(metric.metric),
            },
            "scope": {
                "departments": list(departments.values),
                "expense_items": list(items.values),
                "quarters": quarters,
                "missing": missing,
            },
            "definitions": [package.stamp(metric.ref)],
        }
        found = [CELLS[cell] for cell in cells if cell in CELLS]
        if not found:
            return {"status": "not_found", "message": "예산이 없다"} | body | context
        sums = dict(
            zip(
                ("allocated", "spent", "committed"), map(sum, zip(*found, strict=True)), strict=True
            )
        )
        base = {key: sums[key] for key in package.base_metrics(metric.metric)}
        value = package.compute(metric.metric, base)
        if value is None:
            message = "계산할 수 없다"
            return {"status": "not_computable", "message": message, "base": base} | body | context
        return {"status": "ok", "value": value.as_number(), "base": base} | body | context


@pytest.fixture(scope="session")
def ledger() -> Iterator[FakeLedger]:
    with FakeLedger() as server:
        yield server


def allow(source: str = "policy_data") -> dict[str, Any]:
    return {"allow": True, "data_version": DATA_VERSION, "identity_source": source}


def deny(reason: str, source: str = "policy_data") -> dict[str, Any]:
    return allow(source) | {"allow": False, "reason": reason}


class FakeOpa:
    """정해진 답을 주는 가짜 OPA(HTTP). 판정을 스스로 계산하지 않는다.

    result에 준 값을 `{"result": …}`로 돌려준다. body를 주면 그 바이트를 그대로, status로 상태를 바꾸고,
    delay로 답을 늦추고, hang_up이면 답하지 않고 연결을 끊는다. 받은 물음은 received에 남는다.
    """

    def __init__(self) -> None:
        self.received: list[dict[str, Any]] = []
        self.reset()
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 (http.server가 정한 이름)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                owner.received.append(
                    {
                        "path": self.path,
                        "content_type": self.headers.get("Content-Type"),
                        "authorization": self.headers.get("Authorization"),
                        "raw": raw,
                    }
                )
                if owner.delay:
                    time.sleep(owner.delay)
                if owner.hang_up:
                    self.connection.close()
                    return
                body = owner.body
                if body is None:
                    body = json.dumps({"result": owner.result}).encode("utf-8")
                self.send_response(owner.status)
                for key, value in owner.headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            do_GET = do_POST  # noqa: N815

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> "FakeOpa":
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=10)

    def reset(self) -> None:
        self.result: Any = allow()
        self.body: bytes | None = None
        self.status = 200
        self.headers: dict[str, str] = {}
        self.delay = 0.0
        self.hang_up = False
        self.received.clear()

    def questions(self) -> list[Any]:
        """받은 물음의 input. 수는 적힌 글자 그대로 읽는다."""
        return [
            json.loads(entry["raw"].decode("utf-8"), parse_float=str, parse_int=str)["input"]
            for entry in self.received
        ]


@pytest.fixture(scope="session")
def opa_server() -> Iterator[FakeOpa]:
    with FakeOpa() as server:
        yield server


@pytest.fixture
def opa(opa_server: FakeOpa) -> FakeOpa:
    opa_server.reset()
    return opa_server


def repository_controls() -> dict[str, Control]:
    """저장소의 통제 선언(packages/policy/controls.yaml)."""
    return parse_controls(CONTROLS_FILE.read_text(encoding="utf-8"))


def write_package(directory: Path, edit: Callable[[str], str] | None = None) -> Path:
    """저장소의 패키지를 임시 디렉터리에 옮긴다. edit로 글을 바꾼다."""
    text = PACKAGE_FILE.read_text(encoding="utf-8")
    if edit is not None:
        changed = edit(text)
        assert changed != text, "바꾸려던 글이 패키지에 없다"
        text = changed
    target = directory / PACKAGE_ID
    target.mkdir(parents=True)
    (target / "package.yaml").write_text(text, encoding="utf-8")
    return directory


def alias_only(text: str) -> str:
    """AC-M2-07의 변경. "잔액"이라는 말이 가리키는 지표만 바꾼다. 계약은 그대로다."""
    return text.replace("\n    metric: available_balance\n", "\n    metric: execution_balance\n")


def contract_metric(text: str) -> str:
    """계약의 기준 지표를 집행 잔액으로 바꾼다."""
    return text.replace(
        "\n        metric: available_balance\n", "\n        metric: execution_balance\n"
    )


def new_identity() -> dict[str, Any]:
    return {
        "user": "finance-01",
        "agent": "expense-tester",
        "session_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "call_id": str(uuid.uuid4()),
    }


def new_controlled_identity() -> dict[str, Any]:
    """접수 키까지 든 값. 통제 선언에 든 도구의 호출에 게이트웨이가 넘기는 것이다."""
    return new_identity() | {"step_id": str(uuid.uuid4())}


def transfer(**changes: Any) -> dict[str, Any]:
    """AC-M2-10의 (가). 영업2팀에서 영업1팀으로 국내출장비 2026-Q4의 1,000,000원."""
    arguments: dict[str, Any] = {
        "from_department": "영업2팀",
        "to_department": "영업1팀",
        "expense_item": "국내출장비",
        "quarter": "2026-Q4",
        "amount": 1_000_000,
    }
    return arguments | changes


def check_request(
    arguments: Any = None,
    *,
    tool: Any = TRANSFER,
    identity: Mapping[str, Any] | None = None,
    raw: bytes | None = None,
    method: str = "tools/call",
) -> ext_mcp_pb2.McpRequest:
    """게이트웨이가 보내는 꼴의 물음. raw를 주면 params의 바이트를 그대로 싣는다."""
    if raw is None:
        params = {"name": tool, "arguments": transfer() if arguments is None else arguments}
        raw = json.dumps(params, ensure_ascii=False).encode("utf-8")
    return ext_mcp_pb2.McpRequest(
        service_names=["expense-ledger"],
        method=method,
        # google.protobuf에는 타입 정보가 없다. Struct는 dict로 넣으면 ty가 막지 않는다.
        metadata_context=dict(new_identity() if identity is None else identity),
        mcp_request=raw,
        headers=[ext_mcp_pb2.McpHeader(key="traceparent", value=b"00-1-2-01")],
    )


@dataclass
class Answer:
    """검사 서비스의 답 하나. reason이 None이면 통과다."""

    reason: str | None
    identity: dict[str, Any]

    @property
    def passed(self) -> bool:
        return self.reason is None


@dataclass
class Service:
    """시험 안에서 띄운 검사 서비스와 그 주변."""

    stub: ext_mcp_pb2_grpc.ExtMcpStub
    package: Package
    ledger: FakeLedger
    decision_log: Path
    checker: ContractChecker
    answers: list[Answer] = field(default_factory=list)
    # 통제 선언을 건 채로 띄웠는가. 그러면 묻는 호출에 접수 키를 함께 싣는다.
    controlled: bool = False

    async def ask(self, arguments: Any = None, **options: Any) -> Answer:
        fresh = new_controlled_identity() if self.controlled else new_identity()
        identity = dict(options.pop("identity", None) or fresh)
        request = check_request(arguments, identity=identity, **options)
        result = await self.stub.CheckRequest(request, timeout=15)
        kind = result.WhichOneof("result")
        assert kind in ("pass", "error"), kind
        # 쓰지 않기로 한 것(mutated, header_mutation, metadata, mcp_error)이 실리지 않는다.
        assert not result.HasField("header_mutation") and not result.HasField("metadata")
        if kind == "error":
            assert not result.error.HasField("mcp_error")
        answer = Answer(result.error.reason if kind == "error" else None, identity)
        self.answers.append(answer)
        return answer

    def records(self) -> list[dict[str, Any]]:
        """판정 기록의 줄. 줄은 \\n으로만 나눈다."""
        if not self.decision_log.exists():
            return []
        text = self.decision_log.read_text(encoding="utf-8")
        assert text == "" or text.endswith("\n")
        return [json.loads(line) for line in text.split("\n")[:-1]]

    def record_of(self, answer: Answer) -> dict[str, Any]:
        found = [r for r in self.records() if r["call_id"] == answer.identity["call_id"]]
        assert len(found) == 1, found
        return found[0]

    def stamp(self, clause: str) -> str:
        return self.package.stamp(f"contract.budget_transfer.{clause}")


@asynccontextmanager
async def running(
    ledger: FakeLedger,
    tmp_path: Path,
    *,
    edit: Callable[[str], str] | None = None,
    lookup_url: str | None = None,
    policy_url: str | None = None,
) -> AsyncGenerator[Service]:
    """임시 패키지로 검사 서비스를 띄운다. 조회는 진짜 MCP 클라이언트로 흉내 내는 서버에 간다.

    policy_url을 주면 저장소의 통제 선언을 걸고 정책을 그 주소에 묻는다. 주지 않으면 선언 없이 뜬다.
    선언 없이 뜬 것은 M2의 순서(선언에 없는 도구)를 보는 시험이 쓴다. 실제로 띄우는 서비스는
    계약이 있는 도구가 선언에 없으면 뜨지 않는다(test_startup.py).
    """
    directory = tmp_path / f"run-{uuid.uuid4().hex[:8]}"
    packages = load_packages(write_package(directory / "packages", edit))
    package = packages[PACKAGE_ID]
    ledger.reset(package)
    config = directory / "config.yaml"
    config.write_text(GATEWAY_CONFIG, encoding="utf-8")
    decision_log = directory / "decisions" / "contract-decisions.jsonl"
    decision_log.parent.mkdir()
    tool = default_bindings()["contract_lookup"]["metric_at_least"]["tool"]
    checker = ContractChecker(
        packages,
        load_allow_rules(config),
        LedgerLookup(lookup_url or ledger.url, tool),
        DecisionLog(decision_log),
        controls=repository_controls() if policy_url else None,
        policy=OpaPolicy(policy_url) if policy_url else None,
    )
    server = grpc.aio.server()
    ext_mcp_pb2_grpc.add_ExtMcpServicer_to_server(checker, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = ext_mcp_pb2_grpc.ExtMcpStub(channel)
            yield Service(stub, package, ledger, decision_log, checker, controlled=bool(policy_url))
    finally:
        await server.stop(None)
        shutil.rmtree(directory, ignore_errors=True)


@pytest.fixture
async def service(ledger: FakeLedger, tmp_path: Path) -> AsyncIterator[Service]:
    async with running(ledger, tmp_path) as started:
        yield started


@pytest.fixture
async def controlled(ledger: FakeLedger, opa: FakeOpa, tmp_path: Path) -> AsyncIterator[Service]:
    """통제 선언을 걸고 띄운 검사 서비스. 정책은 가짜 OPA에 묻는다."""
    async with running(ledger, tmp_path, policy_url=opa.url) as started:
        yield started
