"""합성 데이터를 돌려주는 MCP 서버. 도구가 실행될 때마다 TOOL_LOG에 한 줄을 남긴다."""

import os

from mcp.server.mcpserver import MCPServer  # ty: ignore[import-not-found]

server = MCPServer("budget")


def record(name: str) -> None:
    with open(os.environ["TOOL_LOG"], "a") as log:
        log.write(name + "\n")


@server.tool()
def lookup_budget(department: str) -> str:
    """부서의 남은 예산을 조회한다."""
    record("lookup_budget")
    return f"{department}: 1200만원"


@server.tool()
def transfer_budget(department: str, amount: int) -> str:
    """부서로 예산을 옮긴다."""
    record("transfer_budget")
    return "ok"


server.run("streamable-http", host="127.0.0.1", port=9101)
