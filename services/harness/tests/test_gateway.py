"""진짜 agentgateway와 계약의 기준 설정으로, 토큰과 헤더가 경계를 통과하는지 확인한다.

기준 설정은 도구 호출마다 검사 서비스에 묻는다(M2).
여기서는 모든 물음에 통과로 답하는 가짜를 붙인다.
검사 서비스 없이 띄우면 게이트웨이가 모든 도구 호출을 막는다.
"""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import grpc
import jwt
import pytest
from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc
from aiagenthub_harness import RunRequest, open_harness
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

pytestmark = pytest.mark.integration

REFERENCE = Path(__file__).resolve().parents[3] / "contracts/gateway/reference-config.yaml"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class PassEverything(ext_mcp_pb2_grpc.ExtMcpServicer):
    """모든 물음에 통과로 답하는 가짜 검사 서비스. 받은 물음의 수만 센다."""

    def __init__(self) -> None:
        self.asked = 0

    def CheckRequest(  # noqa: N802 (gRPC가 정한 이름)
        self, request: Any, context: grpc.ServicerContext
    ) -> Any:
        self.asked += 1
        return ext_mcp_pb2.McpRequestResult(**{"pass": ext_mcp_pb2.Pass()})


@pytest.fixture
def check() -> Iterator[tuple[PassEverything, str]]:
    servicer = PassEverything()
    server = grpc.server(ThreadPoolExecutor(2))
    ext_mcp_pb2_grpc.add_ExtMcpServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        yield servicer, f"127.0.0.1:{port}"
    finally:
        server.stop(0).wait()


@pytest.fixture
def key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
async def audit_log(
    env: dict,
    gateway: Any,
    check: tuple[PassEverything, str],
    key: ec.EllipticCurvePrivateKey,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Path]:
    """기준 설정으로 게이트웨이를 띄우고 하네스를 거기에 잇는다. 감사 기록 파일을 준다."""
    port = free_port()
    config = REFERENCE.read_text(encoding="utf-8")
    config = config.replace("port: 9102", f"port: {port}")
    config = config.replace("http://expense-ledger:9101/mcp", gateway.url)
    assert config.count("contract-check:9103") == 1
    config = config.replace("contract-check:9103", check[1])
    (tmp_path / "config.yaml").write_text(config, encoding="utf-8")
    public = json.loads(ECAlgorithm.to_jwk(key.public_key()))
    jwks = {"keys": [{**public, "kid": "k1", "alg": "ES256", "use": "sig"}]}
    (tmp_path / "jwks.json").write_text(json.dumps(jwks), encoding="utf-8")
    log = tmp_path / "audit.log"
    with log.open("wb") as output:
        process = subprocess.Popen(
            [os.environ["AGENTGATEWAY_BIN"], "-f", "config.yaml"],
            cwd=tmp_path,
            env={"SESSION_KEY": secrets.token_hex(32), "IPV6_ENABLED": "false"},
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    try:
        async with asyncio.timeout(20):
            while True:
                assert process.poll() is None, log.read_text(encoding="utf-8")
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                    break
                except OSError:
                    await asyncio.sleep(0.05)
        writer.close()
        monkeypatch.setenv("MCP_GATEWAY_URL", f"http://127.0.0.1:{port}/mcp")
        yield log
    finally:
        process.kill()
        process.wait()


@pytest.mark.parametrize("agent", ["expense-agent", "other-agent"])
async def test_calls_through_the_real_gateway(
    audit_log: Path,
    key: ec.EllipticCurvePrivateKey,
    gateway: Any,
    check: tuple[PassEverything, str],
    ask: Callable[..., RunRequest],
    agent: str,
) -> None:
    request = ask()

    def sign() -> str:
        now = int(time.time())
        claims = {
            "iss": "aiagenthub-api",
            "aud": "mcp-gateway",
            "sub": request.subject,
            "act": {"sub": agent},
            "sid": request.session_id,
            "run_id": request.run_id,
            "iat": now,
            "exp": now + 300,
        }
        return jwt.encode(claims, key, algorithm="ES256", headers={"kid": "k1"})

    async with open_harness() as harness:
        events = [e async for e in harness.run(replace(request, tool_token=sign))]
    completed = [event.data for event in events if event.type == "tool.completed"]
    allowed = agent == "expense-agent"
    assert [data["status"] for data in completed] == ["ok" if allowed else "error"] * 3
    assert len(gateway.received) == (3 if allowed else 0)
    # 검사는 허용 규칙보다 먼저 돈다. 허용되지 않은 에이전트의 호출도 검사 서비스에 온다.
    assert check[0].asked == 3

    def records() -> list[dict[str, Any]]:
        lines = audit_log.read_text(encoding="utf-8").splitlines()
        found = [json.loads(line) for line in lines if line.startswith("{")]
        return [r for r in found if r.get("audit.method") == "tools/call"]

    async with asyncio.timeout(10):
        while len(records()) < 3:
            await asyncio.sleep(0.05)
    assert [r["audit.call_id"] for r in records()] == [data["call_id"] for data in completed]
    assert {r["trace.id"] for r in records()} == {events[0].data["trace_id"]}
    assert {r["audit.user"] for r in records()} == {"user-1"}
