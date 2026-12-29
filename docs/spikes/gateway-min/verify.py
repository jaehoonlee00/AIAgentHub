"""agentgateway가 도구 경계로 동작하는지 LangChain의 MCP 클라이언트로 확인한다.

    AGENTGATEWAY=/경로/agentgateway uv run --locked python verify.py

포트 9101, 9102와 agentgateway의 관리용 포트(15000, 15020, 15021)를 쓴다.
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
import urllib.error
import urllib.request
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
        failed = await mcp.client.call_tool("lookup_budget", {}, raise_on_error=False)
        assert failed.is_error
    for name in ("other-agent", "no-agent", "no-user", "blank-user"):
        async with adapter(tokens[name]) as mcp:
            assert await mcp.list_tools() == []
            reason = await denied(mcp.client.call_tool("lookup_budget", args))
            print(f"[통과] {name}: 도구가 보이지 않고 호출도 막힌다:", reason)

    async def connect() -> None:
        async with adapter(None):
            pass

    print("[통과] 토큰이 없으면 연결되지 않는다:", await denied(connect()))
    runs = tool_log.read_text().splitlines()
    assert runs == ["lookup_budget"], runs
    print("[통과] MCP 서버에서 실제로 실행된 도구:", runs)


def check_admin_port() -> None:
    request = urllib.request.Request(
        "http://127.0.0.1:15000/api/config/raw",
        data=b"mcp:\n  port: 9102\n  targets: []\n",
        headers={"Content-Type": "application/yaml"},
        method="POST",
    )
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5)
    except urllib.error.HTTPError as error:
        assert error.code == 403, error.code
        print("[통과] 관리 포트로 설정을 바꾸려 하면 막힌다: HTTP", error.code)
        return
    raise AssertionError("관리 포트에서 설정이 바뀌었다")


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
    identities = {
        "budget-agent": {"sub": "user-1", "act": {"sub": "budget-agent"}},
        "other-agent": {"sub": "user-1", "act": {"sub": "other-agent"}},
        "no-agent": {"sub": "user-1"},
        "no-user": {"act": {"sub": "budget-agent"}},
        "blank-user": {"sub": " ", "act": {"sub": "budget-agent"}},
    }
    tokens = {
        name: jwt.encode(
            {**claims, "iss": "poc", "aud": "gateway", "exp": int(time.time()) + 300},
            key,
            algorithm="ES256",
            headers={"kid": "k1"},
        )
        for name, claims in identities.items()
    }
    env = {
        **os.environ,
        "TOOL_LOG": str(tool_log),
        "IPV6_ENABLED": "false",
        # 관리 포트에는 인증이 없다. 읽기 전용이 아니면 누구나 허용 규칙을 지울 수 있다.
        "UI_READ_ONLY": "true",
    }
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
            check_admin_port()
        finally:
            for process in processes:
                process.terminate()
                process.wait()
    log = gateway_log.read_text().splitlines()
    assert any("tool.is_error=true" in line for line in log)
    assert any("tool.is_error=false" in line for line in log)
    print("[통과] 도구가 낸 오류와 성공이 기록에서 구분된다")
    lines = [line for line in log if "reason=Authorization" in line]
    assert lines and all(TRACE_ID in line for line in lines)
    assert "jwt.sub=user-1" in lines[0] and 'agent="budget-agent"' in lines[0]
    assert '"amount": 1' in lines[0]
    print("[통과] 거부 기록에 사용자, 에이전트, 도구, 입력, 이유, 트레이스 ID가 남는다:")
    print(lines[0])


if __name__ == "__main__":
    main()
