"""원장 MCP 서버에 칸 하나의 지표 값을 묻는다.

약속은 contracts/gateway/README.md의 "조항을 보는 방법"에 있다.
게이트웨이를 거치지 않고 토큰도 없다.
물을 때마다 연결을 새로 연다. 이유는 README.md의 "원장에 묻는 연결"에 있다.
"""

import asyncio
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx2  # mcp도 쓰는 HTTP 클라이언트. 버전은 pyproject.toml에 고정한다
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

# 값 묻기 < 판정 < 게이트웨이의 기다림(10초). contracts/common.md의 "행동 계약의 검사가 걸릴 때"
LOOKUP_SECONDS = 4.0
INNER_MARGIN_SECONDS = 2.0


@dataclass(frozen=True)
class Cell:
    """물을 칸 하나. quarter는 2026-Q4 꼴이다."""

    metric: str
    department: str
    expense_item: str
    quarter: str


@dataclass(frozen=True)
class Reply:
    """answered면 content에 도구의 결과(structuredContent)가 있다.

    읽을 수 있는지는 아직 보지 않은 값이다.
    """

    kind: Literal["answered", "failed", "timeout"]
    content: Any = None
    error_type: str | None = None


class Lookup(Protocol):
    async def __call__(self, cell: Cell, seconds: float) -> Reply: ...


class LedgerLookup:
    def __init__(self, url: str, tool: str) -> None:
        self._url = url
        self._tool = tool

    async def __call__(self, cell: Cell, seconds: float) -> Reply:
        arguments = {
            "metric": cell.metric,
            "organization": cell.department,
            "expense_scope": cell.expense_item,
            "year": int(cell.quarter[:4]),
            "period": cell.quarter[5:],
        }
        try:
            async with asyncio.timeout(seconds) as limit:
                result = await self._call(arguments, seconds)
        except Exception as error:  # noqa: BLE001
            # 제한 시각이 지났으면 무엇이 올라왔든 시간 초과다. 이벤트 루프가 밀리면 안쪽의
            # 타이머가 먼저 끝나 TimeoutError가 아닌 예외(ExceptionGroup)가 올라올 수 있다.
            # 타이머가 아직 돌지 못했어도 시각이 지났으면 같다(시계로도 본다).
            deadline = limit.when()
            late = deadline is not None and asyncio.get_running_loop().time() >= deadline
            if limit.expired() or late:
                return Reply("timeout")
            # 연결 실패, 프로토콜 오류. 예외의 글에는 주소나 결과가 실릴 수 있어 종류만 남긴다.
            return Reply("failed", error_type=type(error).__name__)
        if result.is_error:
            return Reply("failed", error_type="ToolError")
        return Reply("answered", content=result.structured_content)

    async def _call(self, arguments: dict[str, Any], seconds: float) -> Any:
        # HTTP_PROXY 같은 환경 변수를 따르지 않는다. 원장에 가는 요청이 프록시로 나가면 안 된다.
        # 제한은 바깥의 asyncio.timeout 하나가 건다. 안쪽 둘은 그보다 늦게 끝나게 둔다.
        inner = seconds + INNER_MARGIN_SECONDS
        http = httpx2.AsyncClient(trust_env=False, timeout=httpx2.Timeout(inner))
        async with (
            http,
            # 결과의 형식을 보려고 도구 목록을 따로 묻지 않게 한다. 결과는 clauses.py가 스스로 본다.
            Client(
                streamable_http_client(self._url, http_client=http),
                validate_tool_results=False,
                read_timeout_seconds=inner,
            ) as client,
        ):
            return await client.call_tool(self._tool, arguments)
