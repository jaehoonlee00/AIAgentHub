# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""지점 C. context.yaml의 행동 계약(input)을 agentgateway 1.8.1의 규칙으로 옮겨 실제로 띄워 본다.

    AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) \
        uv run --no-sync python docs/spikes/context-min/c_gateway.py

설정은 services/gateway/config.test.yaml에 규칙만 더한 사본이다. 포트 9102를 쓴다.
세 설정을 차례로 띄운다. control은 인자를 보지 않는 require 규칙(대조군), authorization은 mcpAuthorization의 require 규칙, guardrails는 mcpGuardrails의
expression 처리기다. 전제 조건(가용 잔액)은 게이트웨이가 원장을 볼 수 없어 MCP 서버가 검사하게 했다.
"""

import asyncio
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import jwt
import uvicorn
import yaml
from aiagenthub_harness.gateway import gateway_tool, reported_error
from compiler import HERE, load
from cryptography.hazmat.primitives.asymmetric import ec
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport
from jwt.algorithms import ECAlgorithm
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Tool

ROOT = HERE.parents[2]
URL = "http://127.0.0.1:9102/mcp"
TOOL = "request_budget_transfer"
KEY = ec.generate_private_key(ec.SECP256R1())
OK = {
    "from_department": "영업2팀",
    "to_department": "영업1팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 1_000_000,
}
CASES = {
    "계약에 맞는 호출": OK,
    "같은 부서끼리": OK | {"to_department": "영업2팀"},
    "한도를 넘는 금액": OK | {"amount": 6_000_000},
    "금액이 글자": OK | {"amount": "6000000"},
    "금액이 없음": {k: v for k, v in OK.items() if k != "amount"},
    "잔액보다 큰 금액": OK | {"amount": 4_000_000},
}
AVAILABLE = 3_900_000  # 가짜 원장에서 영업2팀의 가용 잔액


def rules_for(variant: str) -> dict[str, Any]:
    """행동 계약의 input 규칙을 게이트웨이의 CEL로 옮긴다. 인자 이름 앞에 경로만 붙인다."""
    checks = load()["actions"][TOOL]["input"]

    def cel(rule: str, prefix: str) -> str:
        return re.sub(r"\b[a-z_]+\b", lambda m: prefix + m.group(), rule)

    if variant == "control":
        # 대조군. 같은 자리의 require 규칙이지만 인자를 건드리지 않는다.
        return {"require": f'mcp.tool.name != "{TOOL}" || true'}
    if variant == "authorization":
        together = " && ".join(f"({cel(c['rule'], 'mcp.tool.arguments.')})" for c in checks)
        return {"require": f'mcp.tool.name != "{TOOL}" || ({together})'}
    return {
        "processors": [
            {
                "kind": "expression",
                "methods": {"tools/call": "request"},
                "condition": f'mcp.params.name == "{TOOL}" && '
                f"!({cel(c['rule'], 'mcp.params.arguments.')})",
                "reject": f"{c['id']}: {c['message']}",
            }
            for c in checks
        ]
    }


def write_config(directory: Path, variant: str, target: str) -> None:
    text = (ROOT / "services/gateway/config.test.yaml").read_text(encoding="utf-8")
    config = yaml.safe_load(text.replace("http://expense-ledger:9101/mcp", target))
    policies = config["mcp"]["policies"]
    if variant in ("control", "authorization"):
        policies["mcpAuthorization"]["rules"].insert(1, rules_for(variant))
    else:
        policies["mcpGuardrails"] = rules_for(variant)
    (directory / "config.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, width=1000), encoding="utf-8"
    )
    public = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
    jwks = {"keys": [{**public, "kid": "k1", "use": "sig", "alg": "ES256"}]}
    (directory / "jwks.json").write_text(json.dumps(jwks), encoding="utf-8")


def headers() -> dict[str, str]:
    now = int(time.time())
    claims = {
        "iss": "aiagenthub-api",
        "aud": "mcp-gateway",
        "sub": "finance-01",
        "act": {"sub": "expense-tester"},
        "sid": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 300,
    }
    token = jwt.encode(claims, KEY, algorithm="ES256", headers={"kid": "k1"})
    return {
        "Authorization": f"Bearer {token}",
        "X-Tool-Call-Id": str(uuid.uuid4()),
        "traceparent": f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-01",
    }


def ledger(runs: list[int]) -> tuple[uvicorn.Server, threading.Thread, str]:
    """도구 이름만 같은 MCP 서버. 전제 조건은 여기서 본다."""
    server = MCPServer("expense-ledger")

    def transfer(
        from_department: str, to_department: str, expense_item: str, quarter: str, amount: int
    ) -> str:
        if amount > AVAILABLE:
            raise ToolError("enough_available_balance: 보내는 부서의 가용 잔액이 부족하다.")
        runs.append(amount)
        return "recorded"

    def status(department: str, expense_item: str, quarter: str) -> str:
        return "status"

    server.add_tool(transfer, name=TOOL, description=TOOL)
    for name in ("get_budget_status", "list_expenses", "check_expense_policy"):
        server.add_tool(status, name=name, description=name)
    listening = socket.create_server(("127.0.0.1", 0))
    config = uvicorn.Config(server.streamable_http_app(), log_config=None)
    serving = uvicorn.Server(config)
    thread = threading.Thread(target=serving.run, args=([listening],), daemon=True)
    thread.start()
    return serving, thread, f"http://127.0.0.1:{listening.getsockname()[1]}/mcp"


async def call(arguments: dict[str, Any]) -> tuple[str, str, str]:
    """(MCP 클라이언트가 본 것, 하네스가 모델에게 돌려줄 글, 호출 id)"""
    sent = headers()
    async with Client(StreamableHttpTransport(URL, headers=sent)) as client:
        try:
            result = await client.call_tool(TOOL, arguments, raise_on_error=False)
            seen = f"isError={result.is_error} {result.content[0].text}"
        except Exception as error:
            seen = f"{type(error).__name__}: {error}"
    # 하네스가 쓰는 통로(services/harness의 gateway.py)로 한 번 더 불러 모델에게 갈 글을 본다.
    definition = Tool(name=TOOL, inputSchema={"type": "object"})
    try:
        tool = await gateway_tool(definition, URL, headers(), 10)
        to_model = str(await tool.ainvoke(arguments))
    except Exception as error:
        to_model = reported_error(error) or "(고정 문구) 도구를 부르지 못했다."
    return seen, to_model, sent["X-Tool-Call-Id"]


async def check(variant: str, audit: Path, runs: list[int]) -> None:
    async with Client(StreamableHttpTransport(URL, headers=headers())) as client:
        listed = sorted(tool.name for tool in await client.list_tools())
    print(f"[{variant}] 목록에 나오는 도구: {listed}")
    for name, arguments in CASES.items():
        before = len(runs)
        seen, to_model, call_id = await call(arguments)
        await asyncio.sleep(0.3)  # 감사 기록은 응답 뒤에 쓰인다
        lines = [json.loads(line) for line in audit.read_text(encoding="utf-8").split("\n") if line]
        [record] = [
            line
            for line in lines
            if line.get("audit.call_id") == call_id and line.get("audit.method") == "tools/call"
        ]
        kept = {k: record.get(k) for k in ("reason", "audit.is_error", "http.status", "error")}
        print(f"[{variant}] {name}")
        # 호출마다 통로 둘로 한 번씩 불렀다.
        print(f"    MCP 서버에서 실행: {(len(runs) - before) // 2}번")
        print(f"    클라이언트가 본 것: {seen}")
        print(f"    모델에게 갈 글: {to_model}")
        print(f"    감사 기록: {json.dumps(kept, ensure_ascii=False)}")


def main() -> None:
    logging.disable(logging.CRITICAL)
    runs: list[int] = []
    serving, thread, target = ledger(runs)
    for variant in ("control", "authorization", "guardrails"):
        work = Path(tempfile.mkdtemp())
        write_config(work, variant, target)
        process = subprocess.Popen(
            [ROOT / "services/gateway/entrypoint.sh"],
            cwd=work,
            env={
                "PATH": os.environ["PATH"],
                "AGENTGATEWAY_BIN": os.environ["AGENTGATEWAY_BIN"],
                "SESSION_KEY": secrets.token_hex(32),
                "AUDIT_LOG_PATH": str(work / "audit.log"),
            },
            stdout=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", 9102)) == 0:
                        break
                assert process.poll() is None, "게이트웨이가 시작하다 끝났다"
                time.sleep(0.1)
            asyncio.run(check(variant, work / "audit.log", runs))
        finally:
            process.terminate()
            process.wait(15)
    serving.should_exit = True
    thread.join(10)


if __name__ == "__main__":
    main()
