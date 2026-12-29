"""Deep Agents 루프를 돌리고 이어 간다."""

import logging
from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing, asynccontextmanager
from typing import Any, cast

from aiagenthub_context import Package
from deepagents import FilesystemMiddleware, create_deep_agent
from deepagents.profiles import (
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    register_harness_profile,
)
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from mcp.types import Tool
from opentelemetry import trace
from opentelemetry.context import Context
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from aiagenthub_harness.context import load_context, record_packages
from aiagenthub_harness.contract import Harness, HarnessError, HarnessEvent, RunRequest
from aiagenthub_harness.definition import (
    DefinitionSource,
    has_definition,
    load_definition,
    read_source,
)
from aiagenthub_harness.middleware import BoundaryMiddleware
from aiagenthub_harness.model import PROVIDER, build_model
from aiagenthub_harness.settings import Settings, load_settings
from aiagenthub_harness.telemetry import (
    SCOPE,
    common_attributes,
    input_messages,
    open_tracing,
    output_message,
)

logger = logging.getLogger(__name__)

# 게이트웨이를 거치지 않는 내장 도구를 뺀다(docs/architecture/m1.md 5절). read_file은
# FilesystemMiddleware가 반드시 요구해서 여기서 숨기고 막는다.
PROFILE = HarnessProfile(
    excluded_tools=frozenset({"read_file"}),
    # 요약은 실패하면 BoundaryMiddleware를 거치지 않고 모델을 다시 불러, 원래 예외가
    # 체크포인터에 닿을 수 있다(ADR-T013-01).
    excluded_middleware=frozenset({"SummarizationMiddleware"}),
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
)


@asynccontextmanager
async def open_runtime() -> AsyncGenerator[Harness]:
    settings = load_settings()
    # 패키지 없이, 틀린 패키지로 뜨는 길은 없다. DB를 열기 전에 본다.
    packages = load_context(settings.context_packages_dir)
    # 모델 이름까지 적어 등록해야 이름이 "openai:…"처럼 생겨도 내장 프로필이 끼어들지 않는다.
    register_harness_profile(f"{PROVIDER}:{settings.model_name}", PROFILE)
    pool = AsyncConnectionPool[AsyncConnection[DictRow]](
        settings.database_url.get_secret_value(),
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            # LangGraph의 테이블을 checkpoint 스키마에 넣는다(contracts/db/README.md).
            "options": "-c search_path=checkpoint",
        },
        min_size=1,
        max_size=10,
        # DB가 다시 뜬 뒤 끊긴 연결을 내주지 않는다.
        check=cast(Any, AsyncConnectionPool.check_connection),
        open=False,
    )
    tracing = open_tracing(settings.otlp_endpoint)
    try:
        await pool.open(wait=True, timeout=30)
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()
        await record_packages(pool, packages)
        yield DeepAgentsHarness(settings, checkpointer, tracing.get_tracer(SCOPE), packages)
    finally:
        await pool.close()
        tracing.shutdown()


class DeepAgentsHarness:
    def __init__(
        self,
        settings: Settings,
        checkpointer: AsyncPostgresSaver,
        tracer: trace.Tracer,
        packages: Mapping[str, Package],
    ) -> None:
        self._packages = packages  # 시작할 때 읽은 것. 도는 동안 다시 읽지 않는다
        self._settings = settings
        self._checkpointer = checkpointer
        self._tracer = tracer

    def has_agent(self, agent_id: str) -> bool:
        return has_definition(self._settings.agent_defs_dir, agent_id)

    async def run(self, request: RunRequest) -> AsyncGenerator[HarnessEvent]:
        source = read_source(self._settings.agent_defs_dir, request.agent_id)
        attributes = common_attributes(request, "invoke_agent") | {
            "aiagenthub.resumed": request.run_id != request.message_id,
            "aiagenthub.agent_definition_sha256": source.sha256,
            "gen_ai.input.messages": input_messages([HumanMessage(request.message)]),
        }
        # 실행 하나가 트레이스 하나다. 부르는 쪽의 스팬에 붙지 않게 빈 문맥에서 시작한다.
        span = self._tracer.start_span(
            f"invoke_agent {request.agent_id}", context=Context(), attributes=attributes
        )
        failure = None
        try:
            trace_id = trace.format_trace_id(span.get_span_context().trace_id)
            yield HarnessEvent("run.started", {"trace_id": trace_id})
            async with aclosing(self._events(request, source, span)) as events:
                async for event in events:
                    yield event
        except HarnessError as error:
            failure = error.code
        except Exception as error:
            failure = "internal_error"
            fields = {
                "session_id": request.session_id,
                "run_id": request.run_id,
                "error_type": type(error).__name__,
                "location": _location(error),
            }
            logger.error("harness.internal_error", extra=fields)
        finally:
            if failure is not None:
                span.set_status(trace.StatusCode.ERROR)
                span.set_attribute("error.type", failure)
            span.end()
        # 원래 예외가 따라가지 않게 except 블록 밖에서 새로 낸다.
        if failure is not None:
            raise HarnessError(failure)

    async def _events(
        self, request: RunRequest, source: DefinitionSource, span: trace.Span
    ) -> AsyncGenerator[HarnessEvent]:
        settings = self._settings
        definition = load_definition(
            source, settings.agent_defs_dir, settings.tool_contracts_dir, self._packages, request
        )
        if definition.context is not None:
            span.set_attributes(definition.context.attributes())
        boundary = BoundaryMiddleware(
            request,
            settings,
            definition.tools,
            definition.context,
            self._tracer,
            trace.set_span_in_context(span),
        )
        # 큰 글을 파일로 옮기고 read_file로 읽으라고 바꾸는 기능도 끈다.
        files = FilesystemMiddleware(
            tools=["read_file"],
            tool_token_limit_before_evict=None,
            human_message_token_limit_before_evict=None,
        )
        middleware: list[AgentMiddleware[Any, Any, Any]] = [files, boundary]
        agent = create_deep_agent(
            model=build_model(settings),
            tools=[_declare(tool) for tool in definition.tools.values()],
            system_prompt=definition.instructions,
            middleware=middleware,
            checkpointer=self._checkpointer,
        )
        config: RunnableConfig = {"configurable": {"thread_id": request.session_id}}
        state = await agent.aget_state(config)
        asked = any(
            isinstance(message, HumanMessage) and message.id == request.message_id
            for message in state.values.get("messages", [])
        )
        # state.next는 결과까지 쓴 단계를 빼고 알려 준다. 그 결과를 상태에 합치기 전에 죽었으면
        # 비어 있어도 할 일이 남았으므로 tasks를 본다.
        if not asked or state.tasks:
            question = HumanMessage(request.message, id=request.message_id)
            steps = cast(
                AsyncGenerator[Any],
                agent.astream(
                    None if asked else {"messages": [question]},
                    config,
                    stream_mode="custom",
                    durability="sync",
                ),
            )
            async with aclosing(steps) as events:
                async for event in events:
                    if isinstance(event, HarnessEvent):
                        yield event
            state = await agent.aget_state(config)
        text = _answer(state.values["messages"])
        span.set_attribute("gen_ai.output.messages", output_message(AIMessage(text)))
        yield HarnessEvent("message.assistant", {"text": text})


def _declare(tool: Tool) -> BaseTool:
    """모델에게 보일 정의. 실제 호출은 BoundaryMiddleware가 게이트웨이용 도구로 바꿔 끼운다."""

    async def never_called(**_: Any) -> str:
        raise RuntimeError("게이트웨이를 거치지 않은 도구 호출")

    return StructuredTool(
        name=tool.name,
        description=tool.description or "",
        args_schema=tool.input_schema,
        coroutine=never_called,
    )


def _answer(messages: list[Any]) -> str:
    last = messages[-1]
    if not isinstance(last, AIMessage) or last.tool_calls:
        raise RuntimeError("실행이 답 없이 끝났다")
    return last.text


def _location(error: Exception) -> str | None:
    step = error.__traceback__
    while step is not None and step.tb_next is not None:
        step = step.tb_next
    return None if step is None else f"{step.tb_frame.f_code.co_filename}:{step.tb_lineno}"
