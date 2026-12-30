# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""끊긴 호출을 본다. 다시 보내는가(한 번만 실행), 쓰기가 중간에 끊기면 원장에 무엇이 남는가.

    AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) \
        uv run --no-sync python docs/spikes/control-min/c_cut.py

PostgreSQL 18이 떠 있어야 한다. control_min_c 데이터베이스를 지우고 새로 만든다.
MCP 서버는 파이썬 mcp SDK로 만든 가짜 원장이고 쓰기 도구 하나를 둔다. psycopg의 비동기 연결을 쓴다(원장 MCP 서버와 같다).
부르는 쪽은 하네스의 통로(services/harness의 gateway.py)다. 사이에 둘을 끼운다.

- 끊는 프록시: tools/call을 MCP 서버로 넘긴 뒤 응답을 돌려주지 않고 연결을 닫는다
- agentgateway 1.8.1: 기다리는 시간만 2초로 줄인 설정. 도구가 그보다 오래 걸리면 게이트웨이가 끊는다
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
import uuid
from pathlib import Path
from typing import Any

import jwt
import psycopg
import uvicorn
import yaml
from aiagenthub_harness.gateway import gateway_tool, reported_error
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from mcp.server.mcpserver import MCPServer
from mcp.types import Tool

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:local-only@127.0.0.1:55432/postgres"
)
DATABASE_URL = ADMIN_URL.rsplit("/", 1)[0] + "/control_min_c"
GATEWAY = "http://127.0.0.1:9102/mcp"
KEY = ec.generate_private_key(ec.SECP256R1())
TOOL = "request_budget_transfer"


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
    bearer = jwt.encode(claims, KEY, algorithm="ES256", headers={"kid": "k1"})
    return {
        "Authorization": f"Bearer {bearer}",
        "X-Tool-Call-Id": str(uuid.uuid4()),
        "traceparent": f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-01",
    }


class Ledger:
    """가짜 원장. variant가 쓰는 방식을 정한다."""

    def __init__(self) -> None:
        self.received = 0
        self.cancelled = 0
        self.variant = "fast"

    def app(self) -> Any:
        server = MCPServer("expense-ledger")

        async def transfer(amount: int) -> str:
            self.received += 1
            try:
                return await self._write(amount)
            except asyncio.CancelledError:
                self.cancelled += 1
                raise

        server.add_tool(transfer, name=TOOL, description=TOOL)
        return server.streamable_http_app()

    async def _write(self, amount: int) -> str:
        debit = "UPDATE spike.balance SET amount = amount - %s WHERE department = '영업2팀'"
        credit = "UPDATE spike.balance SET amount = amount + %s WHERE department = '영업1팀'"
        if self.variant == "fast":
            return "recorded"
        async with await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True) as db:
            if self.variant == "autocommit":
                # 문장마다 반영된다.
                await db.execute(debit, (amount,))
                await asyncio.sleep(5)
                await db.execute(credit, (amount,))
            elif self.variant == "transaction":
                async with db.transaction():
                    await db.execute(debit, (amount,))
                    await asyncio.sleep(5)
                    await db.execute(credit, (amount,))
            elif self.variant == "committed-then-slow":
                # 반영은 끝났고 답을 보내기 전에 끊긴다.
                async with db.transaction():
                    await db.execute(debit, (amount,))
                    await db.execute(credit, (amount,))
                await asyncio.sleep(5)
        return "recorded"


def serve(app: Any) -> tuple[uvicorn.Server, threading.Thread, int]:
    listening = socket.create_server(("127.0.0.1", 0))
    serving = uvicorn.Server(uvicorn.Config(app, log_config=None))
    thread = threading.Thread(target=serving.run, args=([listening],), daemon=True)
    thread.start()
    return serving, thread, listening.getsockname()[1]


async def cutting_proxy(upstream_port: int, mode: list[str]) -> tuple[asyncio.Server, int]:
    """tools/call을 위로 넘긴 뒤 mode에 따라 끊는다. 다른 요청은 그대로 잇는다."""

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        up_reader, up_writer = await asyncio.open_connection("127.0.0.1", upstream_port)
        cut = asyncio.Event()

        async def forward() -> None:
            while data := await reader.read(65536):
                up_writer.write(data)
                await up_writer.drain()
                if b'"tools/call"' in data and mode[0] != "pass":
                    cut.set()

        async def back() -> None:
            while data := await up_reader.read(65536):
                if cut.is_set() and mode[0] == "close-before-response":
                    return
                if cut.is_set() and mode[0] == "close-after-headers":
                    head, _, _ = data.partition(b"\r\n\r\n")
                    writer.write(head + b"\r\n\r\n")
                    await writer.drain()
                    return
                writer.write(data)
                await writer.drain()

        tasks = [asyncio.create_task(forward()), asyncio.create_task(back())]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.sleep(0.2)
        for task in tasks:
            task.cancel()
        for stream in (writer, up_writer):
            stream.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


async def call(url: str, amount: int, timeout: float = 15) -> str:
    try:
        adapted = await gateway_tool(
            Tool(name=TOOL, inputSchema={"type": "object"}), url, headers(), timeout
        )
        async with asyncio.timeout(timeout):
            return "결과: " + str(await adapted.ainvoke({"amount": amount}))[:60]
    except Exception as error:
        reported = reported_error(error)
        cause = error.__cause__ or error
        return f"isError: {reported}" if reported else f"(호출 실패) {type(cause).__name__}"


def start_gateway(directory: Path, target: str) -> subprocess.Popen[bytes]:
    text = (
        (ROOT / "services/gateway/config.test.yaml")
        .read_text(encoding="utf-8")
        .replace("http://expense-ledger:9101/mcp", target)
    )
    config = yaml.safe_load(text)
    # 검사 서비스는 이 확인과 상관없어 뺀다. 기다리는 시간만 줄인다.
    del config["mcp"]["policies"]["mcpGuardrails"]
    config["mcp"]["policies"]["timeout"] = {
        "backendRequestTimeout": "2s",
        "responseIdleTimeout": "2s",
    }
    (directory / "config.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, width=1000), encoding="utf-8"
    )
    public = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
    (directory / "jwks.json").write_text(
        json.dumps({"keys": [{**public, "kid": "k1", "use": "sig", "alg": "ES256"}]}),
        encoding="utf-8",
    )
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
        stderr=subprocess.DEVNULL,
    )
    for _ in range(100):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", 9102)) == 0:
                return process
        time.sleep(0.1)
    raise AssertionError("게이트웨이가 뜨지 않았다")


def balances() -> dict[str, int]:
    with psycopg.connect(DATABASE_URL, autocommit=True) as db:
        return dict(
            db.execute("SELECT department, amount FROM spike.balance ORDER BY 1").fetchall()
        )


async def main() -> None:
    logging.disable(logging.CRITICAL)
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS control_min_c WITH (FORCE)")
        admin.execute("CREATE DATABASE control_min_c")
    with psycopg.connect(DATABASE_URL, autocommit=True) as db:
        db.execute("CREATE SCHEMA spike")
        db.execute(
            "CREATE TABLE spike.balance (department text PRIMARY KEY, amount bigint NOT NULL)"
        )
        db.execute("INSERT INTO spike.balance VALUES ('영업1팀', 0), ('영업2팀', 10000000)")

    ledger = Ledger()
    serving, thread, ledger_port = serve(ledger.app())
    mode = ["pass"]
    proxy, proxy_port = await cutting_proxy(ledger_port, mode)
    work = Path(tempfile.mkdtemp())

    print("== 다시 보내는가. 도구는 바로 답한다 ==")
    for route, url, restart in (
        ("하네스의 통로 - 끊는 프록시 - MCP 서버", f"http://127.0.0.1:{proxy_port}/mcp", False),
        ("하네스의 통로 - agentgateway - 끊는 프록시 - MCP 서버", GATEWAY, True),
    ):
        gateway = start_gateway(work, f"http://127.0.0.1:{proxy_port}/mcp") if restart else None
        try:
            for cut in ("pass", "close-before-response", "close-after-headers"):
                mode[0] = cut
                before = ledger.received
                seen = await call(url, 1)
                await asyncio.sleep(1)
                print(
                    f"[{route}] {cut}: MCP 서버가 받은 tools/call {ledger.received - before}번 | {seen}"
                )
        finally:
            if gateway:
                gateway.terminate()
                gateway.wait(15)
    mode[0] = "pass"

    print("== 게이트웨이가 2초에 끊을 때. 도구는 5초 걸린다 ==")
    gateway = start_gateway(work, f"http://127.0.0.1:{ledger_port}/mcp")
    try:
        for variant in ("autocommit", "transaction", "committed-then-slow"):
            with psycopg.connect(DATABASE_URL, autocommit=True) as db:
                db.execute(
                    "UPDATE spike.balance SET amount = CASE department WHEN '영업1팀' THEN 0 ELSE 10000000 END"
                )
            ledger.variant = variant
            received, cancelled = ledger.received, ledger.cancelled
            started = time.monotonic()
            seen = await call(GATEWAY, 1_000_000)
            took = time.monotonic() - started
            await asyncio.sleep(6)  # 도구가 끝까지 돌 시간을 준다
            audit = [
                json.loads(line) for line in (work / "audit.log").read_text().split("\n") if line
            ]
            last = [line for line in audit if line.get("audit.method") == "tools/call"][-1]
            print(f"[{variant}] 부른 쪽이 본 것({took:.1f}초): {seen}")
            print(
                f"    MCP 서버가 받은 tools/call {ledger.received - received}번, 취소된 것 {ledger.cancelled - cancelled}번"
            )
            print(f"    원장: {balances()}")
            print(
                f"    감사 기록: {json.dumps({k: last.get(k) for k in ('reason', 'audit.is_error', 'http.status', 'error')}, ensure_ascii=False)}"
            )
    finally:
        gateway.terminate()
        gateway.wait(15)
        proxy.close()
        serving.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    asyncio.run(main())
