"""모델 호출과 도구 호출을 감싼다. 실행마다 하나를 만든다."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from mcp.types import Tool
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from aiagenthub_harness.contract import HarnessError, HarnessEvent, RunRequest
from aiagenthub_harness.gateway import gateway_tool, reported_error
from aiagenthub_harness.model import error_code, is_usable
from aiagenthub_harness.settings import Settings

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
        tracer: trace.Tracer,
        run_context: Context,
    ) -> None:
        super().__init__()
        self._run = run
        self._settings = settings
        self._definitions = tools
        self._tracer = tracer
        self._run_context = run_context
        self._model_calls = 0
        self._log_fields = {"session_id": run.session_id, "run_id": run.run_id}

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        if self._model_calls >= self._settings.max_model_calls:
            raise HarnessError("step_limit")
        self._model_calls += 1

        response = failure = None
        try:
            response = await handler(request)
        except Exception as error:
            failure = error_code(error)
            fields = {
                "error_type": type(error).__name__,
                "status_code": getattr(error, "status_code", None),
            }
            logger.warning("model.failed", extra=self._log_fields | fields)
        # except 블록 밖에서 새로 내야 원래 예외가 __context__로 따라가지 않는다.
        if failure is not None:
            raise HarnessError(failure)
        if response is None or not is_usable(response):
            logger.warning("model.unusable_response", extra=self._log_fields)
            raise HarnessError("model_error")
        return response

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage:
        name = request.tool_call["name"]
        call_id = str(uuid4())
        emit = request.runtime.stream_writer
        with self._tracer.start_as_current_span(
            f"execute_tool {name}",
            context=self._run_context,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            started = {"call_id": call_id, "tool": name, "arguments": request.tool_call["args"]}
            emit(HarnessEvent("tool.started", started))
            error_kind, result = await self._call(request, handler, call_id)
            if error_kind is not None:
                span.set_status(trace.StatusCode.ERROR)

        completed = {"call_id": call_id, "tool": name, "status": "ok", "result": result}
        if error_kind is not None:
            completed |= {"status": "error", "error_kind": error_kind}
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
    ) -> tuple[str | None, str]:
        """게이트웨이로 부르고 (error_kind, 모델에게 돌려줄 글)을 준다."""
        definition = self._definitions.get(request.tool_call["name"])
        if definition is None:
            return "not_available", NOT_AVAILABLE
        timeout = self._settings.tool_timeout
        try:
            headers = {
                "Authorization": f"Bearer {self._run.tool_token()}",
                "X-Tool-Call-Id": call_id,
            }
            TraceContextTextMapPropagator().inject(headers)
            # 연결을 여는 시간까지 합쳐 제한한다.
            async with asyncio.timeout(timeout):
                tool = await gateway_tool(definition, self._settings.gateway_url, headers, timeout)
                message = await handler(request.override(tool=tool))
            if not isinstance(message, ToolMessage):
                raise TypeError("도구가 메시지가 아닌 것을 돌려줬다")
            return None, message.text
        except Exception as error:
            reported = reported_error(error)
            if reported is not None:
                return "call_failed", reported
            fields = {"call_id": call_id, "error_type": type(error).__name__}
            logger.warning("tool.failed", extra=self._log_fields | fields)
            return "call_failed", CALL_FAILED
