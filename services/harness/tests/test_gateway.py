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
    """모든 물음에 통과로 답하는 가짜 검사 서비스. 받은 물음의 수를 센다.

    거부하거나 답하지 못하게 할 수도 있다. 경계가 거부한 글이 하네스에 오는 꼴을 볼 때 쓴다.
    """

    def __init__(self) -> None:
        self.asked = 0
        self.reason: str | None = None  # 있으면 이 글로 거부한다
        self.broken = False  # 참이면 답하지 못한다(gRPC 오류)

    def CheckRequest(  # noqa: N802 (gRPC가 정한 이름)
        self, request: Any, context: grpc.ServicerContext
    ) -> Any:
        self.asked += 1
        if self.broken:
            context.abort(grpc.StatusCode.INTERNAL, "secret-detail")
        if self.reason is not None:
            error = ext_mcp_pb2.AuthorizationError(code="PERMISSION_DENIED", reason=self.reason)
            return ext_mcp_pb2.McpRequestResult(error=error)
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


def signed(
    request: RunRequest, key: ec.EllipticCurvePrivateKey, agent: str = "expense-agent"
) -> RunRequest:
    """도구 토큰을 진입 API처럼 서명해 주는 요청."""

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

    return replace(request, tool_token=sign)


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
    async with open_harness() as harness:
        events = [e async for e in harness.run(signed(request, key, agent))]
    completed = [event.data for event in events if event.type == "tool.completed"]
    allowed = agent == "expense-agent"
    assert [data["status"] for data in completed] == ["ok" if allowed else "error"] * 3
    assert len(gateway.received) == (3 if allowed else 0)
    # 접수 키는 게이트웨이를 지나 MCP 서버에 닿는다. 호출마다 다르다.
    steps = [headers["x-tool-step-id"] for _, headers in gateway.received]
    assert len(set(steps)) == len(steps)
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


CLAUSE = "contract.transfer.source_has_balance@0123abcd finance-budget@9f8e7d6c"


@pytest.mark.parametrize(
    ("reason", "phrase"),
    [
        (f"contract_violation {CLAUSE}", "업무 규칙에 맞지 않아 거부됐다"),
        (f"contract_unchecked lookup_failed {CLAUSE}", "지금은 확인할 수 없어"),
        ("policy_denied over_limit", "건당 한도를 넘는다"),
        ("policy_unchecked timeout", "지금은 확인할 수 없어"),
        ("control_denied not_allowed", "이 도구는 쓸 수 없다"),
        (None, "지금은 확인할 수 없어"),  # 검사 서비스가 답하지 못했다(guardrail check failed)
    ],
)
async def test_denial_through_the_real_gateway_becomes_a_fixed_phrase(
    audit_log: Path,
    key: ec.EllipticCurvePrivateKey,
    gateway: Any,
    model: Any,
    check: tuple[PassEverything, str],
    ask: Callable[..., RunRequest],
    reason: str | None,
    phrase: str,
) -> None:
    """경계가 거부한 글이 진짜 게이트웨이를 거쳐 하네스에 오는 꼴(T-083이 보지 못한 것).

    검사 서비스가 답한 거부는 도구의 오류 결과로, 앞에 붙는 글 없이 `reason` 그대로 온다.
    답하지 못한 것은 JSON-RPC 오류(-32603, `guardrail check failed`)로 온다. 감사 기록에만
    `mcp: mcpGuardrails rejected: `가 앞에 붙는다. 어느 쪽이든 모델은 고정 문구를 받는다.
    """
    check[0].reason, check[0].broken = reason, reason is None
    async with open_harness() as harness:
        events = [e async for e in harness.run(signed(ask(), key))]
    completed = [event.data for event in events if event.type == "tool.completed"]
    assert [data["error_kind"] for data in completed] == ["boundary_denied"] * 3
    assert all(phrase in data["result"] for data in completed)
    assert all("접수되지 않았다" in data["result"] for data in completed)
    assert gateway.received == []
    told = json.dumps(model.requests[-1], ensure_ascii=False)
    for word in ("contract_", "policy_", "control_", "guardrail", "0123abcd", "finance-budget@"):
        assert word not in told
    # 감사 기록에는 거부의 글이 그대로 남는다.
    expected = reason or "guardrail check failed"
    async with asyncio.timeout(10):
        while audit_log.read_text(encoding="utf-8").count(f"rejected: {expected}") < 3:
            await asyncio.sleep(0.05)


# 아래 둘은 conftest.py의 가짜 MCP 서버와 같은 값이다.
TRANSFER = "request_budget_transfer"
TRANSFER_ARGUMENTS = {
    "from_department": "영업2팀",
    "to_department": "영업3팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 500_000,
}
# 실행 하나가 낼 수 있는 전용 신청의 수(ADR-T083-06). 기준 설정의 localRateLimit과 같다.
TRANSFERS_PER_RUN = 5


async def test_request_over_the_gateway_limit_becomes_a_fixed_phrase(
    audit_log: Path,
    key: ec.EllipticCurvePrivateKey,
    gateway: Any,
    model: Any,
    writer: str,
    check: tuple[PassEverything, str],
    ask: Callable[..., RunRequest],
) -> None:
    """실행 하나의 전용 신청이 게이트웨이의 상한을 넘으면 모델은 고정 문구를 받는다(T-113).

    게이트웨이는 검사 서비스에 묻기 전에 스스로 `rate limit exceeded (retry after …)`를 도구의
    오류 결과로 준다. 그 글이 그대로 가면 모델이 기다렸다 다시 신청하라는 말로 읽을 수 있다.
    """
    asked = TRANSFERS_PER_RUN + 1

    def reply(body: dict[str, Any]) -> dict[str, Any]:
        # 한 응답에 신청 하나씩, 상한보다 하나 더 부른다.
        done = sum(message["role"] == "tool" for message in body["messages"])
        if done == asked:
            return {"role": "assistant", "content": "확인했습니다."}
        call = {"name": TRANSFER, "arguments": json.dumps(TRANSFER_ARGUMENTS)}
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": f"call_{done}", "type": "function", "function": call}],
        }

    model.reply = reply
    async with open_harness() as harness:
        events = [e async for e in harness.run(signed(ask(agent=writer), key))]
    completed = [event.data for event in events if event.type == "tool.completed"]
    kinds = [data.get("error_kind") for data in completed]
    assert kinds == [None] * TRANSFERS_PER_RUN + ["boundary_denied"]
    assert completed[-1]["denial"] == "rate_limited"
    refused = completed[-1]["result"]
    assert "신청의 수를 넘었다" in refused and "접수되지 않았다" in refused
    # MCP 서버에는 다섯만 닿았고 검사 서비스에도 다섯만 물었다. 수를 세는 것이 검사보다 먼저다.
    assert gateway.count(TRANSFER) == TRANSFERS_PER_RUN
    assert check[0].asked == TRANSFERS_PER_RUN
    # 게이트웨이의 글(기다릴 시간, 상한, 남은 수)은 모델에게 가지 않는다.
    told = json.dumps(model.requests[-1], ensure_ascii=False)
    for word in ("rate limit", "retry after", "remaining"):
        assert word not in told
    # 감사 기록에는 게이트웨이의 사유가 남는다.
    async with asyncio.timeout(10):
        while '"reason":"RateLimit"' not in audit_log.read_text(encoding="utf-8").replace(" ", ""):
            await asyncio.sleep(0.05)
