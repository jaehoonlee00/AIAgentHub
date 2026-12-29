"""agentgateway가 도구 경계로 동작하는지 LangChain의 MCP 클라이언트로 확인한다.

    AGENTGATEWAY=/경로/agentgateway uv run --locked python verify.py

포트 9101, 9102를 쓴다.
"""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import jwt  # ty: ignore[import-not-found]
from cryptography.hazmat.primitives.asymmetric import ec  # ty: ignore[import-not-found]
from fastmcp import Client  # ty: ignore[import-not-found]
from fastmcp.client.transports import StreamableHttpTransport  # ty: ignore[import-not-found]
from langchain.mcp import MCPAdapter  # ty: ignore[import-not-found]

HERE = Path(__file__).parent
TRACE_ID = "0af7651916cd43dd8448eb211c80319c"


def adapter(token: str | None) -> MCPAdapter:
    headers = {"traceparent": f"00-{TRACE_ID}-b7ad6b7169203331-01"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return MCPAdapter(Client(StreamableHttpTransport("http://127.0.0.1:9102/mcp", headers=headers)))


async def denied(call) -> str:
    try:
        await call
    except Exception as error:  # 어떤 오류로 막히는지도 보여 준다
        return f"{type(error).__name__}: {error}"
    raise AssertionError("막혀야 할 호출이 통과했다")


async def check(tokens: dict[str, str], tool_log: Path) -> None:
    args = {"department": "기획팀"}
    async with adapter(tokens["budget-agent"]) as mcp:
        tools = await mcp.list_tools()
        assert [t.name for t in tools] == ["lookup_budget"]
        result = await tools[0].ainvoke(args)
        assert "1200만원" in str(result)
        print("[통과] 허용된 도구만 보이고 호출된다:", [t.name for t in tools])
        reason = await denied(mcp.client.call_tool("transfer_budget", {**args, "amount": 1}))
        print("[통과] 허용되지 않은 도구를 직접 불러도 막힌다:", reason)
    async with adapter(tokens["other-agent"]) as mcp:
        assert await mcp.list_tools() == []
        reason = await denied(mcp.client.call_tool("lookup_budget", args))
        print("[통과] 권한 없는 신원에는 도구가 보이지 않고 호출도 막힌다:", reason)

    async def connect() -> None:
        async with adapter(None):
            pass

    print("[통과] 토큰이 없으면 연결되지 않는다:", await denied(connect()))
    runs = tool_log.read_text().splitlines()
    assert runs == ["lookup_budget"], runs
    print("[통과] MCP 서버에서 실제로 실행된 도구:", runs)


def wait_port(port: int) -> None:
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise TimeoutError(f"포트 {port}가 열리지 않는다")


def main() -> None:
    work = Path(tempfile.mkdtemp())
    key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key()))
    jwks = {"keys": [{**jwk, "kid": "k1", "use": "sig", "alg": "ES256"}]}
    (work / "jwks.json").write_text(json.dumps(jwks))
    shutil.copy(HERE / "config.yaml", work)
    tool_log = work / "tool.log"
    tool_log.touch()
    tokens = {
        sub: jwt.encode(
            {
                "sub": sub,
                "act": {"sub": "agent-x"},
                "iss": "poc",
                "aud": "gateway",
                "exp": int(time.time()) + 300,
            },
            key,
            algorithm="ES256",
            headers={"kid": "k1"},
        )
        for sub in ("budget-agent", "other-agent")
    }
    env = {**os.environ, "TOOL_LOG": str(tool_log), "IPV6_ENABLED": "false"}
    gateway_log = work / "gateway.log"
    with gateway_log.open("w") as out, (work / "server.log").open("w") as server_out:
        processes = [
            subprocess.Popen(
                [sys.executable, str(HERE / "server.py")],
                env=env,
                stdout=server_out,
                stderr=server_out,
            ),
            subprocess.Popen(
                [os.environ["AGENTGATEWAY"], "-f", "config.yaml"],
                cwd=work,
                env=env,
                stdout=out,
                stderr=out,
            ),
        ]
        try:
            wait_port(9101)
            wait_port(9102)
            asyncio.run(check(tokens, tool_log))
        finally:
            for process in processes:
                process.terminate()
                process.wait()
    lines = [
        line for line in gateway_log.read_text().splitlines() if "reason=Authorization" in line
    ]
    assert lines and all(TRACE_ID in line and "jwt.sub=" in line for line in lines)
    assert 'agent="agent-x"' in lines[0] and '"amount": 1' in lines[0]
    print("[통과] 거부 기록에 신원, 에이전트, 도구, 입력, 이유, 트레이스 ID가 남는다:")
    print(lines[0])


if __name__ == "__main__":
    main()
