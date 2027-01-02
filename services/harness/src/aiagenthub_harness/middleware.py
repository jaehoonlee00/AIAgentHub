"""모델 호출과 도구 호출을 감싼다. 실행마다 하나를 만든다."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection
from contextlib import AbstractContextManager
from typing import Any, cast
from uuid import uuid4

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse, ToolCallRequest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.types import Command
from mcp.types import Tool
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from aiagenthub_harness.context import (
    CONTEXT_MISMATCH,
    NOT_ASKED,
    NOT_PROVIDED,
    AgentContext,
    check_result,
    definition_attributes,
)
from aiagenthub_harness.contract import HarnessError, HarnessEvent, RunRequest
from aiagenthub_harness.gateway import gateway_tool, rejection, reported_error
from aiagenthub_harness.model import error_code, is_usable
from aiagenthub_harness.settings import Settings
from aiagenthub_harness.telemetry import (
    clean,
    common_attributes,
    input_messages,
    output_message,
    to_json,
)
from aiagenthub_harness.writes import (
    ONE_WRITE_PER_RESPONSE,
    WRITE_AFTER_HUMAN_TEXT,
    WRITE_UNKNOWN,
    boundary_denial,
    boundary_phrase,
    human_text_given,
    is_write,
    response_calls,
    step_id,
    too_many_calls,
    write_calls,
)

logger = logging.getLogger(__name__)

# 모델에게 돌려주는 고정 문구. 예외의 글은 넣지 않는다.
NOT_AVAILABLE = "이 도구는 없다. 주어진 도구만 쓸 수 있다."
CALL_FAILED = "도구를 부르지 못했다. 결과를 받지 못했으므로 자료가 있는지 없는지 알 수 없다."


class BoundaryMiddleware(AgentMiddleware):
    def __init__(
        self,
        run: RunRequest,
        settings: Settings,
        tools: dict[str, Tool],
        context: AgentContext | None,
        tracer: trace.Tracer,
        run_context: Context,
    ) -> None:
        super().__init__()
        self._run = run
        self._settings = settings
        self._definitions = tools
        self._context = context
        # 판은 정의를 쓴 스팬마다 넣는다. 뿌리 스팬은 강제 종료되면 전송되지 못한다.
        self._context_attributes = context.attributes() if context else {}
        self._tracer = tracer
        self._run_context = run_context
        self._model_calls = 0
        self._log_fields = {"session_id": run.session_id, "run_id": run.run_id}

    def _span(
        self, operation: str, target: str, attributes: dict[str, str]
    ) -> AbstractContextManager[trace.Span]:
        return self._tracer.start_as_current_span(
            f"{operation} {target}",
            context=self._run_context,
            attributes=common_attributes(self._run, operation)
            | self._context_attributes
            | attributes,
            # 예외의 글에 비밀이 섞일 수 있다.
            record_exception=False,
            set_status_on_exception=False,
        )

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        if self._model_calls >= self._settings.max_model_calls:
            raise HarnessError("step_limit")
        self._model_calls += 1

        attributes = {"gen_ai.request.model": self._settings.model_name}
        if self._context is not None:
            # 스팬을 만드는 이 미들웨어 안에서 붙여야 붙인 글이 스팬에도 남는다.
            request, stamps = _with_definitions(request, self._context, self._definitions)
            attributes |= definition_attributes(stamps)
        system = [request.system_message] if request.system_message else []
        attributes["gen_ai.input.messages"] = input_messages([*system, *request.messages])
        with self._span("chat", self._settings.model_name, attributes) as span:
            outcome = await self._ask(request, handler)
            if isinstance(outcome, str):
                _mark_failed(span, outcome)
            else:
                span.set_attributes(_answer_attributes(outcome))
        if isinstance(outcome, str):
            raise HarnessError(outcome)
        return outcome

    async def _ask(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any] | str:
        """모델을 부른다. 실패하면 코드를 값으로 돌려줘 원래 예외가 따라 나가지 않게 한다."""
        try:
            response = await handler(request)
        except Exception as error:
            fields = {
                "error_type": type(error).__name__,
                "status_code": getattr(error, "status_code", None),
            }
            logger.warning("model.failed", extra=self._log_fields | fields)
            return error_code(error)
        if not is_usable(response):
            logger.warning("model.unusable_response", extra=self._log_fields)
            return "model_error"
        return response

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage:
        name = request.tool_call["name"]
        call_id = str(uuid4())
        emit = request.runtime.stream_writer
        attributes = {
            "gen_ai.tool.name": clean(name),
            "aiagenthub.call_id": call_id,
            "gen_ai.tool.call.id": clean(request.tool_call["id"] or ""),
            "gen_ai.tool.call.arguments": to_json(request.tool_call["args"]),
        }
        with self._span("execute_tool", clean(name), attributes) as span:
            started = {"call_id": call_id, "tool": name, "arguments": request.tool_call["args"]}
            emit(HarnessEvent("tool.started", started))
            error_kind, result, denial = await self._call(request, handler, call_id)
            if error_kind is None and self._context is not None:
                checked = check_result(self._context, result)
                if checked.matches:
                    span.set_attributes(checked.attributes)
                else:
                    # 어긋난 판으로 낸 값을 버린다. 체크포인트, 이벤트, 스팬에 넣지 않는다.
                    error_kind, result = "context_mismatch", CONTEXT_MISMATCH
                    logger.warning(
                        "tool.context_mismatch", extra=self._log_fields | {"call_id": call_id}
                    )
            span.set_attribute("gen_ai.tool.call.result", clean(result))
            if error_kind is not None:
                _mark_failed(span, error_kind)

        completed = {"call_id": call_id, "tool": name, "status": "ok", "result": result}
        if error_kind is not None:
            completed |= {"status": "error", "error_kind": error_kind}
        if denial is not None:
            # 화면이 거부의 까닭을 가르는 이름이다. 이벤트에만 싣는다(ADR-T128-05).
            completed["denial"] = denial
        emit(HarnessEvent("tool.completed", completed))
        return ToolMessage(
            content=result,
            name=name,
            tool_call_id=request.tool_call["id"],
            status="success" if error_kind is None else "error",
        )

    async def _call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
        call_id: str,
    ) -> tuple[str | None, str, str | None]:
        """게이트웨이로 부르고 (error_kind, 모델에게 돌려줄 글, 이벤트의 denial)을 준다."""
        name = request.tool_call["name"]
        fields = self._log_fields | {"call_id": call_id}
        refused = self._refused(request, call_id)
        if refused is not None:
            return *refused, None
        definition = self._definitions[name]
        timeout = self._settings.tool_timeout
        try:
            step = step_id(request.runtime.config)
            if step is None:
                raise LookupError("도구 단계의 id를 얻지 못했다")
            headers = {
                "Authorization": f"Bearer {self._run.tool_token()}",
                "X-Tool-Call-Id": call_id,
                "X-Tool-Step-Id": step,
            }
            TraceContextTextMapPropagator().inject(headers)
        except Exception as error:
            # 아직 보내지 않았다. 쓰기 도구여도 반영되지 않은 것이 분명하다.
            logger.warning("tool.failed", extra=fields | {"error_type": type(error).__name__})
            return "call_failed", CALL_FAILED, None
        try:
            # 연결을 여는 시간까지 합쳐 제한한다.
            async with asyncio.timeout(timeout):
                tool = await gateway_tool(definition, self._settings.gateway_url, headers, timeout)
                message = await handler(request.override(tool=tool))
            if not isinstance(message, ToolMessage):
                raise TypeError("도구가 메시지가 아닌 것을 돌려줬다")
            return None, message.text, None
        except Exception as error:
            reported = reported_error(error)
            told = reported if reported is not None else rejection(error)
            denied = boundary_phrase(told)
            if denied is not None:
                # 조항, 해시, 판은 감사 기록과 판정 기록에 있다. 모델에게 주지 않는다.
                logger.info("tool.boundary_denied", extra=fields)
                return "boundary_denied", denied, boundary_denial(told)
            if reported is not None:
                return "call_failed", reported, None
            logger.warning("tool.failed", extra=fields | {"error_type": type(error).__name__})
            # 쓰기 호출이 결과 없이 끝났다. 반영됐는지 알 수 없다.
            return "call_failed", WRITE_UNKNOWN if is_write(definition) else CALL_FAILED, None

    def _refused(self, request: ToolCallRequest, call_id: str) -> tuple[str, str] | None:
        """게이트웨이로 보내지 않을 호출이면 (error_kind, 모델에게 돌려줄 글)을 준다.

        계약의 "쓰기 도구를 부를 때" 2, 3, 5번과 "컨텍스트 패키지" 6, 8번이다. 차례는 응답의
        호출 수, 없는 도구, 쓰기 호출의 수, 사람이 쓴 글 뒤의 쓰기, 6번, 8번이다. 대화를 읽거나
        물은 지표를 셈하다 예외가 나도 보내지 않는다. 예외의 글과 지표의 이름은 로그에 넣지 않는다.
        """
        name = request.tool_call["name"]
        fields = self._log_fields | {"call_id": call_id}
        definition = self._definitions.get(name)
        writes = definition is not None and is_write(definition)
        try:
            messages = request.state.get("messages", [])
            response = response_calls(messages)
            too_many = len(response) > self._settings.max_tool_calls_per_response
            many_writes = writes and write_calls(response, self._definitions) > 1
            after_human_text = writes and human_text_given(
                messages, self._settings.human_text_tools
            )
            not_asked = not_provided = False
            if self._context is not None and definition is not None:
                asked = _user_messages(messages)
                not_asked = not self._context.asks_for(name, request.tool_call["args"], asked)
                # 6번이 먼저다. 6번에 걸린 호출에는 8번을 보지 않는다.
                not_provided = not not_asked and not self._context.provides(
                    name, self._definitions, asked
                )
        except Exception as error:
            logger.warning("tool.failed", extra=fields | {"error_type": type(error).__name__})
            return "call_failed", CALL_FAILED
        if too_many:
            logger.warning("tool.too_many_calls", extra=fields)
            limit = self._settings.max_tool_calls_per_response
            return "too_many_calls", too_many_calls(limit)
        if definition is None:
            return "not_available", NOT_AVAILABLE
        if many_writes:
            logger.warning("tool.one_write_per_response", extra=fields)
            return "one_write_per_response", ONE_WRITE_PER_RESPONSE
        if after_human_text:
            logger.warning("tool.write_after_human_text", extra=fields)
            return "write_after_human_text", WRITE_AFTER_HUMAN_TEXT
        if not_asked:
            logger.info("tool.not_asked", extra=fields)
            return "not_asked", NOT_ASKED
        if not_provided:
            logger.info("tool.not_provided", extra=fields)
            return "not_provided", NOT_PROVIDED
        return None


def _user_messages(messages: Any) -> list[str]:
    """그 세션의 사용자 메시지. 모델의 답과 도구 결과는 넣지 않는다."""
    return [str(m.text) for m in messages if isinstance(m, HumanMessage)]


def _with_definitions(
    request: ModelRequest[Any], context: AgentContext, agent_tools: Collection[str]
) -> tuple[ModelRequest[Any], tuple[str, ...]]:
    """그 세션의 사용자 메시지에서 정의를 골라 지침 뒤에 붙이고, 그 뒤에 대화의 조회 조건을 붙인다.

    시스템 메시지에만 넣는다. 대화에 넣지 않으므로 체크포인트에 남지 않고 호출마다 새로 만든다.
    모델의 답과 도구 결과에서는 찾지 않는다.
    """
    asked = _user_messages(request.messages)
    chosen = context.select(asked)
    # 조회 조건은 고른 정의가 없어도 붙는다. 스팬의 정의 목록에는 넣지 않는다.
    parts = [part for part in (chosen.text, context.scope(asked, agent_tools)) if part]
    if not parts:
        return request, chosen.stamps
    instructions = str(request.system_message.text) if request.system_message else ""
    text = "\n\n".join([instructions, *parts] if instructions else parts)
    return request.override(system_message=SystemMessage(text)), chosen.stamps


def _mark_failed(span: trace.Span, error_type: str) -> None:
    span.set_status(trace.StatusCode.ERROR)
    span.set_attribute("error.type", error_type)


def _answer_attributes(response: ModelResponse[Any]) -> dict[str, str | int]:
    message = cast(AIMessage, response.result[-1])  # is_usable이 확인했다
    attributes: dict[str, str | int] = {"gen_ai.output.messages": output_message(message)}
    if message.usage_metadata:
        attributes["gen_ai.usage.input_tokens"] = message.usage_metadata["input_tokens"]
        attributes["gen_ai.usage.output_tokens"] = message.usage_metadata["output_tokens"]
    return attributes
