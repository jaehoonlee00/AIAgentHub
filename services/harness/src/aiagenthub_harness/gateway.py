"""게이트웨이로 도구를 부르는 통로. 베타인 langchain.mcp는 여기서만 쓴다(ADR-T003-02)."""

import logging
from typing import Any

import httpx2  # fastmcp도 쓰는 HTTP 클라이언트. 버전은 pyproject.toml에 고정한다
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport
from langchain_core._api import suppress_langchain_beta_warning
from langchain_core.tools import BaseTool, ToolException
from mcp.shared.exceptions import MCPError
from mcp.types import Tool

with suppress_langchain_beta_warning():
    from langchain.mcp import as_langchain_tool

# fastmcp는 불러올 때 자기 처리기를 달아 예외의 글까지 표준 오류에 쓴다. 떼어 내고 뿌리로 보낸다.
_fastmcp_logger = logging.getLogger("fastmcp")
_fastmcp_logger.handlers.clear()
_fastmcp_logger.propagate = True
_fastmcp_logger.setLevel(logging.NOTSET)


def _direct_client(
    headers: dict[str, str] | None = None,
    timeout: httpx2.Timeout | None = None,
    auth: httpx2.Auth | None = None,
    **options: Any,
) -> httpx2.AsyncClient:
    # HTTP_PROXY 같은 환경 변수를 따르면 도구 토큰이 프록시로 나간다.
    return httpx2.AsyncClient(
        headers=headers, timeout=timeout, auth=auth, trust_env=False, **options
    )


async def gateway_tool(tool: Tool, url: str, headers: dict[str, str], timeout: float) -> BaseTool:
    """호출 한 번에 쓸 도구를 만든다. 부르면 이 헤더로 새 연결을 연다."""
    transport = StreamableHttpTransport(url, headers=headers, httpx_client_factory=_direct_client)
    client = Client(transport, timeout=timeout)
    adapted = await as_langchain_tool(tool, client)
    # 기본 처리기는 연결 실패와 도구의 오류를 같은 모양의 글로 바꾼다. 구분하려고 예외로 받는다.
    adapted.handle_tool_error = False
    return adapted


def reported_error(error: Exception) -> str | None:
    """MCP 서버가 isError로 돌려준 글. 연결, 인증, 거부, 시간 초과면 None이다."""
    # as_langchain_tool은 호출 자체가 실패했을 때만 원래 예외를 이어 붙인다.
    if isinstance(error, ToolException) and error.__cause__ is None:
        return str(error)
    return None


UNCHECKED = "guardrail check failed"


def rejection(error: Exception) -> str:
    """도구 경계가 JSON-RPC 오류로 거부한 글. 아니면 빈 글이다.

    검사 서비스가 답하지 못하면 게이트웨이가 `guardrail check failed`를 이 꼴로 준다
    (contracts/gateway/README.md의 "거부의 글"). 낱말을 찾는 데만 쓰고 모델에게 주지 않는다.
    """
    cause = error.__cause__
    # 이 자리로 오는 것이 확인된 낱말은 하나다. 다른 JSON-RPC 오류는 호출이 닿은 뒤에 난 것일
    # 수 있어, 표의 다른 낱말이 들어 있어도 "접수되지 않았다"로 바꾸지 않는다.
    if isinstance(cause, MCPError) and UNCHECKED in cause.error.message:
        return UNCHECKED
    return ""
