"""도구 넷을 Streamable HTTP로 내놓는다(contracts/tools/README.md)."""

import asyncio
import json
import logging
import signal
from typing import Any

import uvicorn
from mcp import MCPError
from mcp.server.context import CallNext, ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
)
from psycopg import DataError
from psycopg_pool import AsyncConnectionPool

from expense_ledger import ledger
from expense_ledger.config import Settings
from expense_ledger.contract import TOOLS, input_problems

logger = logging.getLogger("expense_ledger.server")

# 게이트웨이(25초)와 하네스(기본 60초)보다 먼저 끝낸다. contracts/common.md의 "시간 제한"
READ_SECONDS = 15
SHUTDOWN_SECONDS = 3

READERS = {
    "get_budget_status": ledger.budget_status,
    "list_expenses": ledger.expense_list,
    "check_expense_policy": ledger.policy_check,
}


class LedgerTools:
    def __init__(self, pool: AsyncConnectionPool, settings: Settings) -> None:
        self._pool = pool
        self._settings = settings

    async def receive(self, ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> Any:
        """SDK가 입력을 보기 전에 돈다. 형식이 틀린 호출도 센다."""
        if ctx.method == "tools/call":
            name = (ctx.params or {}).get("name")
            # 정의에 없는 이름은 보낸 쪽이 지은 글이라 적지 않는다.
            tool = name if isinstance(name, str) and name in TOOLS else "unknown"
            logger.info("tool.received", extra={"tool": tool})
            if tool == self._settings.delay_tool:
                await asyncio.sleep(self._settings.delay_seconds)
        return await call_next(ctx)

    async def list(self, ctx: Any, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=list(TOOLS.values()))

    async def call(self, ctx: Any, params: CallToolRequestParams) -> CallToolResult:
        if params.name not in TOOLS:
            raise MCPError(code=INVALID_PARAMS, message="그런 도구가 없다")
        arguments = params.arguments or {}
        if problems := input_problems(params.name, arguments):
            return _error("입력이 형식에 맞지 않는다. " + " / ".join(problems))
        if params.name not in READERS:
            return _result({"recorded": True})  # 모의 도구. 기록은 tool.received다
        try:
            async with asyncio.timeout(READ_SECONDS):
                budget = await ledger.read_budget(self._pool, **arguments)
            if budget is None:
                message = "부서, 비목, 분기가 모두 일치하는 예산을 찾지 못했다."
                return _result({"found": False, "message": message})
            return _result({"found": True, **READERS[params.name](budget)})
        except (DataError, UnicodeEncodeError):
            # inputSchema는 지나지만 DB의 글이 될 수 없는 것(NUL 같은 글자)
            return _error("입력에 쓸 수 없는 글자가 있다.")
        except Exception:
            # 예외의 글에는 접속 정보나 SQL이 있을 수 있다.
            logger.exception("tool.failed", extra={"tool": params.name})
            return _error("지출 원장을 조회하지 못했다. 자료가 없다는 뜻이 아니다.")


def _result(content: dict[str, Any]) -> CallToolResult:
    text = json.dumps(content, ensure_ascii=False)
    return CallToolResult(content=[TextContent(text=text)], structured_content=content)


def _error(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(text=text)], is_error=True)


def create_server(pool: AsyncConnectionPool, settings: Settings) -> Server:
    tools = LedgerTools(pool, settings)
    server = Server(
        "expense-ledger",
        on_list_tools=tools.list,
        on_call_tool=tools.call,
        get_tool_input_schema=lambda name: TOOLS[name].input_schema if name in TOOLS else None,
    )
    server.middleware.append(tools.receive)
    return server


async def serve(settings: Settings, host: str, port: int) -> None:
    if settings.delay_tool is not None:
        logger.warning("test_delay.enabled", extra={"tool": settings.delay_tool})
    # DB를 기다리지 않는다. 닿지 못하는 동안의 호출은 isError로 끝난다.
    async with ledger.open_pool(settings.database_url.get_secret_value()) as pool:
        app = create_server(pool, settings).streamable_http_app(stateless_http=True, host=host)
        config = uvicorn.Config(
            app,
            host=host,
            port=port,
            lifespan="on",
            log_config=None,
            access_log=False,
            server_header=False,
            timeout_graceful_shutdown=SHUTDOWN_SECONDS,
        )
        # uvicorn은 멈춘 뒤 받은 신호를 원래 처리기로 다시 보낸다. 기본 처리기면 여기서 죽는다.
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, lambda *_: None)
        logger.info("service.started", extra={"host": host, "port": port})
        await uvicorn.Server(config).serve()
    logger.info("service.stopped")
