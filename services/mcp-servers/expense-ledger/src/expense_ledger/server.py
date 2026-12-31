"""도구 여섯을 Streamable HTTP로 내놓는다(contracts/tools/README.md)."""

import asyncio
import json
import logging
import signal
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import uvicorn
from aiagenthub_context import Package
from cryptography.hazmat.primitives.asymmetric import ec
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

from expense_ledger import baseline, identity, ledger, metrics, transfers
from expense_ledger.config import Settings
from expense_ledger.contract import TOOLS, input_problems, output_fits
from expense_ledger.credentials import UNAVAILABLE, Connections, CredentialsUnavailableError

logger = logging.getLogger("expense_ledger.server")

# 게이트웨이(25초)와 하네스(기본 60초)보다 먼저 끝낸다. contracts/common.md의 "시간 제한"
READ_SECONDS = 15
SHUTDOWN_SECONDS = 3

STATUS = "get_budget_status"
METRIC = "query_budget_metric"
# 건을 늘어놓거나 건마다 보는 도구. 지표가 아니라서 패키지를 쓰지 않는다.
READERS = {
    "list_expenses": ledger.expense_list,
    "check_expense_policy": ledger.policy_check,
}
UNREAD = "지출 원장을 조회하지 못했다. 자료가 없다는 뜻이 아니다."
MISSING = "부서, 비목, 분기가 모두 일치하는 예산을 찾지 못했다."

# 신원을 읽는 도구(contracts/tools/README.md의 "신원을 쓰는 도구"). 나머지는 토큰을 보지 않는다.
TRANSFER = baseline.TRANSFER_TOOL
REQUESTS = "get_transfer_requests"
IDENTIFIED = (TRANSFER, REQUESTS)
# 모델에게 가는 고정 문구. 어느 것이 틀렸는지, 받은 값이 무엇인지 적지 않는다.
# 상태 도구의 글은 "신청이 없다"로 읽히지 않게 따로 둔다.
_UNIDENTIFIED = "호출한 쪽의 신원을 확인하지 못해 처리하지 않았다. "
UNIDENTIFIED = {
    TRANSFER: _UNIDENTIFIED + "이 호출로 접수된 신청은 없다.",
    REQUESTS: _UNIDENTIFIED + "신청이 없다는 뜻이 아니다.",
}
ACCEPTED = (
    "접수됐다. 보내는 부서의 예산 책임자의 승인을 기다린다."
    " 아직 실행되지 않았고 예산은 바뀌지 않았다."
)
# 같은 단계를 다시 불렀는데 그사이 결정이 난 신청. 접수한 때의 상태로 답하되 그렇다고 밝힌다.
ACCEPTED_EARLIER = (
    "앞서 접수된 신청이다. 접수한 뒤에 결정이 있었다."
    " 이 결과의 status는 접수한 때의 상태이고 지금의 상태가 아니다."
    " 지금의 상태는 get_transfer_requests로 확인한다."
)
REFUSED = "접수되지 않았다. 원장에 없는 부서, 비목, 분기가 있거나 두 부서가 같다."
KEY_CONFLICT = "접수되지 않았다. 같은 단계에서 내용이 다른 신청이 이미 접수돼 있다."
NO_BASELINE = "접수되지 않았다. 신청에 함께 적을 기준 값을 계산하지 못했다."
NOT_ACCEPTED = "접수되지 않았다. 지출 원장에 닿지 못했다."
UNKNOWN = (
    "신청을 넣는 도중에 끊겼다. 접수됐는지 알 수 없다."
    " 다시 신청하지 말고 get_transfer_requests로 확인한다."
)
BAD_TEXT = "입력에 쓸 수 없는 글자가 있다."
TOO_LARGE = "접수되지 않았다. 금액이 다룰 수 있는 범위를 넘는다."
LARGEST = 2**63 - 1  # 신청 줄의 금액 칸(bigint)에 드는 가장 큰 값


@dataclass(frozen=True)
class Caller:
    """신원을 읽는 도구를 부른 쪽. 신원은 토큰에서, 두 id는 헤더에서 읽었다."""

    identity: identity.Identity
    call_id: str
    step_id: str | None  # 접수 도구에만 있다


class LedgerTools:
    def __init__(
        self,
        pool: Connections,
        intake_pool: Connections,
        settings: Settings,
        package: Package,
        keys: Mapping[str, ec.EllipticCurvePublicKey],
    ) -> None:
        self._pool = pool
        self._intake_pool = intake_pool  # 접수 도구만 쓴다
        self._settings = settings
        self._package = package  # 시작할 때 읽은 것. 도는 동안 바뀌지 않는다
        self._verifier = identity.Verifier(keys)
        self._baseline = baseline.of(package)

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
        caller = None
        if params.name in IDENTIFIED:
            # 입력보다 신원을 먼저 본다. 확인되지 않은 쪽에는 입력의 틀린 곳도 알리지 않는다.
            try:
                caller = self._caller(ctx, params.name)
            except identity.RejectedError as rejected:
                logger.warning(
                    "tool.identity_rejected", extra={"tool": params.name, "reason": rejected.reason}
                )
                return _error(UNIDENTIFIED[params.name])
        arguments = params.arguments or {}
        if problems := input_problems(params.name, arguments):
            return _error("입력이 형식에 맞지 않는다. " + " / ".join(problems))
        if params.name == TRANSFER:
            assert caller is not None and caller.step_id is not None
            return await self._accept(caller, caller.step_id, arguments)
        try:
            async with asyncio.timeout(READ_SECONDS):
                content = await self._read(params.name, arguments, caller)
        except (DataError, UnicodeEncodeError):
            # inputSchema는 지나지만 DB의 글이 될 수 없는 것(NUL 같은 글자)
            return _error(BAD_TEXT)
        except metrics.NotComputableError:
            # 패키지의 식 탓이다. 운영자가 알 수 있게 남긴다.
            logger.error("tool.failed", extra={"tool": params.name, "error_type": "NotComputable"})
            return _error("0으로 나누게 되어 값을 낼 수 없다. 0원이라는 뜻이 아니다.")
        except CredentialsUnavailableError:
            # 금고의 사정은 로그에만 남긴다. 모델이 받는 글은 DB에 닿지 못한 때와 같다.
            logger.error("tool.failed", extra={"tool": params.name, "reason": UNAVAILABLE})
            return _error(UNREAD)
        except Exception:
            # 예외의 글에는 접속 정보나 SQL이 있을 수 있다.
            logger.exception("tool.failed", extra={"tool": params.name})
            return _error(UNREAD)
        return self._checked(params.name, content)

    def _checked(self, tool: str, content: dict[str, Any]) -> CallToolResult:
        if not output_fits(tool, content):
            # 패키지의 식이나 DB의 줄이 도구의 약속 밖의 값을 냈다. 그 값은 내보내지 않는다.
            logger.error("tool.failed", extra={"tool": tool, "error_type": "OutputMismatch"})
            return _error("계산한 값이 도구의 약속에 맞지 않아 돌려주지 않는다.")
        return _result(content)

    def _caller(self, ctx: Any, tool: str) -> Caller:
        """토큰을 다시 검증하고 두 헤더를 읽는다. 헤더나 입력에 적힌 이름은 신원으로 쓰지 않는다."""
        headers = getattr(getattr(ctx, "request", None), "headers", None)
        if headers is None:
            raise identity.RejectedError("token_missing")
        who = self._verifier.identity(headers.getlist("authorization"))
        call_id = identity.one_uuid(headers, identity.CALL_ID)
        # 상태 도구는 접수 키가 없어도 된다. 있어도 읽지 않는다.
        step_id = identity.one_uuid(headers, identity.STEP_ID) if tool == TRANSFER else None
        return Caller(who, call_id, step_id)

    async def _accept(
        self, caller: Caller, step_id: str, arguments: dict[str, Any]
    ) -> CallToolResult:
        """신청 줄 하나를 넣는다. 원장의 값은 읽기만 한다. 통과와 거부는 여기서 가리지 않는다."""
        # JSON Schema의 integer는 1000.0도 받는다. 줄에 넣기 전에 정수로 바꾼다.
        values = {**arguments, "amount": int(arguments["amount"])}
        if values["amount"] > LARGEST:
            return _error(TOO_LARGE)
        who = caller.identity
        ids = {"session_id": who.session_id, "run_id": who.run_id}
        sending = False
        try:
            async with asyncio.timeout(READ_SECONDS):
                if self._baseline is None:
                    raise baseline.NoBaselineError
                async with self._pool.connection() as conn:
                    available = await baseline.read(
                        conn, self._package, self._baseline.metric, self._baseline.cell(values)
                    )
                intake = transfers.Intake(
                    who,
                    step_id,
                    caller.call_id,
                    values,
                    available,
                    self._package.id,
                    self._package.version,
                )
                async with self._intake_pool.connection() as conn:
                    sending = True
                    accepted = await transfers.accept(conn, intake)
        except (baseline.MissingCellError, transfers.RefusedError):
            return _error(REFUSED)
        except (DataError, UnicodeEncodeError):
            return _error(BAD_TEXT)
        except transfers.KeyConflictError:
            logger.warning("transfer.key_conflict", extra={"tool": TRANSFER, **ids})
            return _error(KEY_CONFLICT)
        except baseline.NoBaselineError:
            logger.error("tool.failed", extra={"tool": TRANSFER, "error_type": "NoBaseline"})
            return _error(NO_BASELINE)
        except CredentialsUnavailableError:
            # 접속을 맺기 전이다. 줄을 넣는 문장은 나가지 않았다.
            extra = {"tool": TRANSFER, "reason": UNAVAILABLE, "sending": sending}
            logger.error("tool.failed", extra=extra)
            return _error(NOT_ACCEPTED)
        except Exception:
            # 줄을 넣는 문장을 보낸 뒤에 끊겼으면 들어갔을 수 있다. 안 됐다고 미루어 답하지 않는다.
            logger.exception("tool.failed", extra={"tool": TRANSFER, "sending": sending})
            return _error(UNKNOWN if sending else NOT_ACCEPTED)
        logger.info(
            "transfer.accepted",
            extra={
                "request_id": accepted.request_id,
                "pending": accepted.pending,
                "replayed": accepted.replayed,
                **ids,
            },
        )
        content = {
            "request_id": accepted.request_id,
            "status": "pending",
            **values,
            "message": ACCEPTED if accepted.pending else ACCEPTED_EARLIER,
        }
        return self._checked(TRANSFER, content)

    async def _read(
        self, tool: str, arguments: dict[str, Any], caller: Caller | None
    ) -> dict[str, Any]:
        if tool == REQUESTS:
            assert caller is not None
            # 세션은 토큰에서만 온다. 입력은 없다.
            requests = await transfers.of_session(self._pool, caller.identity.session_id)
            return {"requests": requests}
        if tool == METRIC:
            return await self._query_metric(arguments)
        if tool == STATUS:
            return await self._budget_status(**arguments)
        budget = await ledger.read_budget(self._pool, **arguments)
        if budget is None:
            return {"found": False, "message": MISSING}
        return {"found": True, **READERS[tool](budget)}

    async def _query_metric(self, arguments: dict[str, Any]) -> dict[str, Any]:
        # 받은 이름은 패키지의 이름과 글자를 견줄 뿐이다. 원장에는 패키지의 값만 간다.
        query = metrics.resolve(self._package, arguments)
        if not isinstance(query, metrics.Query):
            return query  # 정의에 없는 이름. 원장을 읽지 않는다
        sources = metrics.sources_of(self._package, query.metric.metric).values()
        cells = await ledger.read_cells(
            self._pool, query.departments, query.expense_items, query.quarters, set(sources)
        )
        return metrics.answer(self._package, query, cells)

    async def _budget_status(
        self, department: str, expense_item: str, quarter: str
    ) -> dict[str, Any]:
        sources = metrics.status_sources(self._package)
        cells = await ledger.read_cells(
            self._pool, [department], [expense_item], [quarter], sources
        )
        cell = cells.get((department, expense_item, quarter))
        if cell is None:
            return {"found": False, "message": MISSING}
        return {"found": True, **metrics.budget_status(self._package, cell)}


def _result(content: dict[str, Any]) -> CallToolResult:
    text = json.dumps(content, ensure_ascii=False)
    return CallToolResult(content=[TextContent(text=text)], structured_content=content)


def _error(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(text=text)], is_error=True)


def create_server(
    pool: Connections,
    intake_pool: Connections,
    settings: Settings,
    package: Package,
    keys: Mapping[str, ec.EllipticCurvePublicKey],
) -> Server:
    tools = LedgerTools(pool, intake_pool, settings, package, keys)
    server = Server(
        "expense-ledger",
        on_list_tools=tools.list,
        on_call_tool=tools.call,
        get_tool_input_schema=lambda name: TOOLS[name].input_schema if name in TOOLS else None,
    )
    server.middleware.append(tools.receive)
    return server


async def serve(
    settings: Settings,
    package: Package,
    keys: Mapping[str, ec.EllipticCurvePublicKey],
    host: str,
    port: int,
) -> None:
    if settings.delay_tool is not None:
        logger.warning("test_delay.enabled", extra={"tool": settings.delay_tool})
    # DB도 금고도 기다리지 않는다. 닿지 못하는 동안의 호출은 isError로 끝난다.
    async with (
        ledger.connections(settings) as pool,
        transfers.connections(settings) as intake_pool,
    ):
        server = create_server(pool, intake_pool, settings, package, keys)
        app = server.streamable_http_app(stateless_http=True, host=host)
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
