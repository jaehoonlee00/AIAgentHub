# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""OPA를 붙일 자리, 실행 전 기록, 게이트웨이의 호출 수 제한을 agentgateway 1.8.1로 띄워 본다.

    AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) OPA_BIN=<opa 실행 파일> \
        uv run --no-sync python docs/spikes/control-min/b_gateway.py

OPA_BIN은 Envoy 플러그인이 든 것이어야 한다(openpolicyagent/opa:1.23.3-envoy-static의 /opa).
설정은 services/gateway/config.test.yaml에 정책만 더한 사본이다. 포트 9102(게이트웨이), 9103(검사 서비스 흉내),
8181과 9191(OPA)을 쓴다. 세 설정을 차례로 띄운다.

- extauthz: agentgateway의 extAuthz가 OPA의 Envoy 플러그인에 묻는다. 검사 서비스 흉내는 받은 것만 적는다
- processor: 검사 서비스 흉내가 OPA의 REST에 묻고, 승인 줄을 보고, 실행 전 기록을 쓴다
- ratelimit: localRateLimit을 실행(run_id)마다 건다
"""

import asyncio
import json
import logging
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import grpc
import jwt
import uvicorn
import yaml
from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc
from aiagenthub_harness.gateway import gateway_tool, reported_error
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from mcp.server.mcpserver import MCPServer
from mcp.types import Tool

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
URL = "http://127.0.0.1:9102/mcp"
OPA = "http://127.0.0.1:8181/v1/data/aiagenthub/tools/decision"
TOOL = "request_budget_transfer"
KEY = ec.generate_private_key(ec.SECP256R1())
OK = {
    "from_department": "영업2팀",
    "to_department": "영업1팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 1_000_000,
}


def token(user: str = "finance-01", run_id: str | None = None, key: Any = KEY) -> str:
    now = int(time.time())
    claims = {
        "iss": "aiagenthub-api",
        "aud": "mcp-gateway",
        "sub": user,
        "act": {"sub": "expense-tester"},
        "sid": str(uuid.uuid4()),
        "run_id": run_id or str(uuid.uuid4()),
        "iat": now,
        "exp": now + 300,
    }
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": "k1"})


def headers(bearer: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {bearer}",
        "X-Tool-Call-Id": str(uuid.uuid4()),
        "traceparent": f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-01",
    }


class Processor(ext_mcp_pb2_grpc.ExtMcpServicer):
    """검사 서비스의 자리에 앉은 흉내. mode에 따라 받은 것만 적거나, 통제 셋을 차례로 본다."""

    def __init__(self, record: Path) -> None:
        self.mode = "observe"
        self.seen: list[tuple[float, str, dict[str, Any]]] = []
        self.approved: set[str] = set()
        self.record = record

    async def CheckRequest(self, request: Any, context: Any) -> Any:  # noqa: N802
        params = json.loads(request.mcp_request) if request.HasField("mcp_request") else {}
        identity = {k: v.string_value for k, v in request.metadata_context.fields.items()}
        self.seen.append((time.monotonic(), identity.get("user", ""), params))
        if self.mode == "observe" or request.method != "tools/call":
            return ext_mcp_pb2.McpRequestResult(**{"pass": ext_mcp_pb2.Pass()})
        arguments = params.get("arguments") or {}
        # 1. 정책. OPA에 닿지 못하면 예외가 나고 gRPC 오류로 답한다. 게이트웨이가 failClosed로 막는다.
        asked = {
            "input": {
                "user": identity["user"],
                "agent": identity["agent"],
                "tool": params["name"],
                "arguments": arguments,
            }
        }
        post = urllib.request.Request(
            OPA, json.dumps(asked).encode(), {"Content-Type": "application/json"}
        )
        with await asyncio.to_thread(urllib.request.urlopen, post, None, 3) as answer:
            decision = json.load(answer)["result"]
        if not decision["allow"]:
            return self._deny(f"policy: {decision['reason']}")
        # 2. 승인. 기다리지 않는다. 승인 줄이 없으면 바로 거부한다.
        if params["name"] == TOOL and arguments.get("idempotency_key") not in self.approved:
            return self._deny("approval_required")
        # 3. 실행 전 기록. 디스크에 내린 뒤에 통과로 답한다. 쓰지 못하면 예외다.
        line = json.dumps(
            {
                "call_id": identity["call_id"],
                "user": identity["user"],
                "tool": params["name"],
                "decision": "allow",
            }
        )
        descriptor = os.open(self.record, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            os.write(descriptor, line.encode() + b"\n")
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        return ext_mcp_pb2.McpRequestResult(**{"pass": ext_mcp_pb2.Pass()})

    @staticmethod
    def _deny(reason: str) -> Any:
        error = ext_mcp_pb2.AuthorizationError(
            code=ext_mcp_pb2.AuthorizationError.PERMISSION_DENIED, reason=reason
        )
        return ext_mcp_pb2.McpRequestResult(error=error)


def ledger(runs: list[dict[str, Any]]) -> tuple[uvicorn.Server, threading.Thread, str]:
    server = MCPServer("expense-ledger")

    def transfer(
        from_department: str,
        to_department: str,
        expense_item: str,
        quarter: str,
        amount: int,
        idempotency_key: str = "",
        note: str = "",
    ) -> str:
        runs.append({"amount": amount, "key": idempotency_key})
        return "recorded"

    def status(department: str, expense_item: str, quarter: str) -> str:
        runs.append({"read": department})
        return "status"

    server.add_tool(transfer, name=TOOL, description=TOOL)
    for name in ("get_budget_status", "list_expenses", "check_expense_policy"):
        server.add_tool(status, name=name, description=name)
    listening = socket.create_server(("127.0.0.1", 0))
    serving = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), log_config=None))
    thread = threading.Thread(target=serving.run, args=([listening],), daemon=True)
    thread.start()
    return serving, thread, f"http://127.0.0.1:{listening.getsockname()[1]}/mcp"


def write_config(directory: Path, variant: str, target: str) -> None:
    text = (ROOT / "services/gateway/config.test.yaml").read_text(encoding="utf-8")
    text = text.replace("http://expense-ledger:9101/mcp", target).replace(
        "contract-check:9103", "127.0.0.1:9103"
    )
    config = yaml.safe_load(text)
    policies = config["mcp"]["policies"]
    if variant == "extauthz":
        policies["extAuthz"] = {
            "host": "127.0.0.1:9191",
            "protocol": {"grpc": {}},
            "includeRequestBody": {"maxRequestBytes": 8192},
        }
    if variant.startswith("ratelimit"):
        limit: dict[str, Any] = {
            "maxTokens": 3,
            "tokensPerFill": 1,
            "fillInterval": "3600s",
            "key": "jwt.run_id",
        }
        if variant == "ratelimit-calls":
            policies["localRateLimit"] = {
                "conditional": [{**limit, "condition": 'mcp.methodName == "tools/call"'}]
            }
        else:
            policies["localRateLimit"] = [limit]
    (directory / "config.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, width=1000), encoding="utf-8"
    )
    public = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
    jwks = {"keys": [{**public, "kid": "k1", "use": "sig", "alg": "ES256"}]}
    (directory / "jwks.json").write_text(json.dumps(jwks), encoding="utf-8")


async def call(arguments: dict[str, Any], bearer: str, tool: str = TOOL) -> tuple[str, str]:
    """(하네스가 모델에게 돌려줄 글, 호출 id). 하네스가 쓰는 통로로 부른다."""
    sent = headers(bearer)
    try:
        adapted = await gateway_tool(Tool(name=tool, inputSchema={"type": "object"}), URL, sent, 15)
        to_model = "결과: " + str(await adapted.ainvoke(arguments))
    except Exception as error:
        reported = reported_error(error)
        to_model = (
            f"isError: {reported}"
            if reported
            else f"(호출 실패, 고정 문구) {type(error.__cause__ or error).__name__}"
        )
    return to_model, sent["X-Tool-Call-Id"]


def audit_of(audit: Path, call_id: str) -> str:
    lines = [json.loads(line) for line in audit.read_text(encoding="utf-8").split("\n") if line]
    found = [
        line
        for line in lines
        if line.get("audit.call_id") == call_id and line.get("audit.method") == "tools/call"
    ]
    if not found:
        other = [line for line in lines if line.get("audit.call_id") == call_id]
        return f"tools/call 줄 없음. 그 호출 id의 줄: {[(line.get('http.status'), line.get('reason')) for line in other]}"
    kept = {
        k: found[-1].get(k)
        for k in ("reason", "audit.is_error", "http.status", "error", "audit.user")
    }
    return json.dumps(kept, ensure_ascii=False)


class Opa:
    def __init__(self, log: Path) -> None:
        self._log = log
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self.process = subprocess.Popen(
            [
                os.environ["OPA_BIN"],
                "run",
                "--server",
                "--addr",
                "127.0.0.1:8181",
                "--diagnostic-addr",
                "127.0.0.1:8282",
                "--set",
                "plugins.envoy_ext_authz_grpc.addr=127.0.0.1:9191",
                "--set",
                "plugins.envoy_ext_authz_grpc.path=aiagenthub/envoy/allow",
                "--set",
                "decision_logs.console=true",
                "--log-level",
                "error",
                str(HERE / "policy.rego"),
            ],
            stdout=self._log.open("ab"),
            stderr=subprocess.STDOUT,
        )
        wait_port(8181)
        wait_port(9191)

    def stop(self) -> None:
        assert self.process is not None
        self.process.terminate()
        self.process.wait(10)

    def decisions(self) -> list[dict[str, Any]]:
        out = []
        for line in self._log.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if "decision_id" in entry:
                out.append(entry)
        return out


def wait_port(port: int) -> None:
    for _ in range(100):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise AssertionError(f"포트 {port}가 열리지 않았다")


async def check_extauthz(
    audit: Path, runs: list[dict[str, Any]], processor: Processor, opa: Opa
) -> None:
    processor.mode = "observe"
    cases = {
        "한도 안의 신청(finance-01, 100만)": (OK, token()),
        "한도를 넘는 신청(finance-01, 900만)": (OK | {"amount": 9_000_000}, token()),
        "신청 권한이 없는 사용자(sales-01)": (OK, token("sales-01")),
        "서명이 틀린 토큰": (OK, token(key=ec.generate_private_key(ec.SECP256R1()))),
        "한도를 넘고 본문이 8192바이트를 넘는 신청": (
            OK | {"amount": 9_000_000, "note": "가" * 4000},
            token(),
        ),
        "조회 도구": (
            {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"},
            token("sales-01"),
        ),
    }
    for name, (arguments, bearer) in cases.items():
        ran, asked, checked = len(runs), len(opa.decisions()), len(processor.seen)
        tool = "get_budget_status" if name == "조회 도구" else TOOL
        to_model, call_id = await call(arguments, bearer, tool)
        await asyncio.sleep(0.5)
        decisions = opa.decisions()[asked:]
        on_call = [
            d
            for d in decisions
            if (d["input"].get("parsed_body") or {}).get("method") == "tools/call"
        ]
        print(f"[extauthz] {name}")
        print(f"    MCP 서버에서 실행: {len(runs) - ran}번")
        print(
            f"    OPA가 받은 물음: {len(decisions)}개(HTTP 요청마다 하나). tools/call의 판정: {[d['result'] for d in on_call]}"
        )
        print(
            f"    본문 없이 온 물음: {sum('parsed_body' not in d['input'] for d in decisions)}개, 잘린 본문: {[d['input'].get('truncated_body') for d in decisions]}"
        )
        print(
            f"    검사 서비스 자리에 온 tools/call: {sum(1 for _, _, p in processor.seen[checked:] if p.get('name'))}개"
        )
        print(f"    모델에게 갈 글: {to_model}")
        print(f"    감사 기록: {audit_of(audit, call_id)}")
    sample = [
        d
        for d in opa.decisions()
        if (d["input"].get("parsed_body") or {}).get("method") == "tools/call"
    ][0]["input"]
    print(
        "[extauthz] OPA가 받은 input의 맨 위 키:",
        sorted(sample),
        "attributes:",
        sorted(sample["attributes"]),
    )
    print(
        "    metadata_context:",
        json.dumps(
            sample["attributes"].get("metadataContext")
            or sample["attributes"].get("metadata_context"),
            ensure_ascii=False,
        )[:300],
    )
    print("    parsed_body.params의 키:", sorted(sample["parsed_body"]["params"]))
    print("    OPA에 온 헤더:", sorted(sample["attributes"]["request"]["http"]["headers"]))


async def check_processor(
    audit: Path, runs: list[dict[str, Any]], processor: Processor, opa: Opa
) -> None:
    processor.mode = "control"
    processor.approved = {"key-approved"}
    approved = OK | {"idempotency_key": "key-approved"}

    async def show(name: str, arguments: dict[str, Any], bearer: str) -> None:
        ran = len(runs)
        before = processor.record.read_text().count("\n") if processor.record.is_file() else 0
        to_model, call_id = await call(arguments, bearer)
        await asyncio.sleep(0.5)
        after = processor.record.read_text().count("\n") if processor.record.is_file() else 0
        print(f"[processor] {name}")
        print(
            f"    MCP 서버에서 실행: {len(runs) - ran}번, 실행 전 기록에 더해진 줄: {after - before}"
        )
        print(f"    모델에게 갈 글: {to_model}")
        print(f"    감사 기록: {audit_of(audit, call_id)}")

    await show("한도 안, 승인 줄 있음", approved, token())
    await show("한도 안, 승인 줄 없음", OK | {"idempotency_key": "key-new"}, token())
    await show("한도를 넘는 신청", approved | {"amount": 9_000_000}, token())
    await show("신청 권한이 없는 사용자", approved, token("sales-01"))
    # 실행 전 기록을 쓸 수 없게 한다. 파일을 디렉터리로 바꾼다.
    kept = processor.record.read_text()
    processor.record.unlink()
    processor.record.mkdir()
    await show("실행 전 기록을 쓸 수 없음", approved, token())
    processor.record.rmdir()
    processor.record.write_text(kept)
    opa.stop()
    await show("OPA가 내려감", approved, token())
    opa.start()
    await show("OPA가 돌아옴", approved, token())


async def check_ratelimit(
    variant: str, audit: Path, runs: list[dict[str, Any]], processor: Processor
) -> None:
    processor.mode = "observe"
    bearer = token()  # 호출 다섯이 같은 run_id를 쓴다
    ran = len(runs)
    read = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
    results = [await call(read, bearer, "get_budget_status") for _ in range(5)]
    await asyncio.sleep(0.5)
    print(f"[{variant}] 같은 실행의 토큰으로 도구 호출 다섯(연결은 호출마다 새로 연다), 통에는 셋")
    print(f"    MCP 서버에서 실행: {len(runs) - ran}번")
    for to_model, call_id in results:
        print(f"    {to_model} | {audit_of(audit, call_id)}")
    other, _ = await call(read, token(), "get_budget_status")
    print(f"    다른 실행의 토큰: {other}")


async def main() -> None:
    logging.disable(logging.CRITICAL)
    runs: list[dict[str, Any]] = []
    serving, thread, target = ledger(runs)
    work = Path(tempfile.mkdtemp())
    processor = Processor(work / "pre-record.log")
    grpc_server = grpc.aio.server()
    ext_mcp_pb2_grpc.add_ExtMcpServicer_to_server(processor, grpc_server)
    grpc_server.add_insecure_port("127.0.0.1:9103")
    await grpc_server.start()
    opa = Opa(work / "opa.log")
    opa.start()
    try:
        for variant in ("extauthz", "processor", "ratelimit", "ratelimit-calls"):
            directory = work / variant
            directory.mkdir()
            write_config(directory, variant, target)
            log = (directory / "gateway.log").open("wb")
            process = subprocess.Popen(
                [ROOT / "services/gateway/entrypoint.sh"],
                cwd=directory,
                env={
                    "PATH": os.environ["PATH"],
                    "AGENTGATEWAY_BIN": os.environ["AGENTGATEWAY_BIN"],
                    "SESSION_KEY": secrets.token_hex(32),
                    "AUDIT_LOG_PATH": str(directory / "audit.log"),
                },
                stdout=subprocess.DEVNULL,
                stderr=log,
            )
            try:
                try:
                    wait_port(9102)
                except AssertionError:
                    print(
                        f"[{variant}] 게이트웨이가 이 설정으로 뜨지 않았다:",
                        (directory / "gateway.log").read_text()[-600:],
                    )
                    continue
                audit = directory / "audit.log"
                if variant == "extauthz":
                    await check_extauthz(audit, runs, processor, opa)
                elif variant == "processor":
                    await check_processor(audit, runs, processor, opa)
                else:
                    await check_ratelimit(variant, audit, runs, processor)
            finally:
                process.terminate()
                process.wait(15)
                while True:  # 포트가 비기를 기다린다
                    with socket.socket() as probe:
                        if probe.connect_ex(("127.0.0.1", 9102)) != 0:
                            break
                    time.sleep(0.1)
    finally:
        opa.stop()
        await grpc_server.stop(1)
        serving.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    asyncio.run(main())
