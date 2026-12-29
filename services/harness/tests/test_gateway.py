"""진짜 agentgateway와 계약의 기준 설정으로, 토큰과 헤더가 경계를 통과하는지 확인한다."""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import jwt
import pytest
from aiagenthub_harness import RunRequest, open_harness
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

pytestmark = pytest.mark.integration

REFERENCE = Path(__file__).resolve().parents[3] / "contracts/gateway/reference-config.yaml"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
async def audit_log(
    env: dict,
    gateway: Any,
    key: ec.EllipticCurvePrivateKey,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Path]:
    """기준 설정으로 게이트웨이를 띄우고 하네스를 거기에 잇는다. 감사 기록 파일을 준다."""
    port = free_port()
    config = REFERENCE.read_text(encoding="utf-8")
    config = config.replace("port: 9102", f"port: {port}")
    config = config.replace("http://expense-ledger:9101/mcp", gateway.url)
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
