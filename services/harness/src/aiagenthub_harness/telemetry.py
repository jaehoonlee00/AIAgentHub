"""스팬의 속성과 전송(contracts/telemetry/)."""

import json
import logging
from collections.abc import Sequence
from typing import Any

import requests  # OTLP 전송기가 쓰는 HTTP 클라이언트. 버전도 전송기를 따른다
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanLimits, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON

from aiagenthub_harness.contract import RunRequest

logger = logging.getLogger(__name__)

SCOPE = "aiagenthub_harness"
EXPORT_TIMEOUT = 2.0
ROLES = {"human": "user", "ai": "assistant"}  # 나머지(system, tool)는 이름이 같다


class OwnSpanProcessor(SimpleSpanProcessor):
    """하네스가 만든 스팬만 끝나는 즉시 보낸다."""

    def on_end(self, span: ReadableSpan) -> None:
        if span.instrumentation_scope is not None and span.instrumentation_scope.name == SCOPE:
            super().on_end(span)


def open_tracing(endpoint: str | None) -> TracerProvider:
    # OTEL_TRACES_SAMPLER와 OTEL_SPAN_ATTRIBUTE_*_LIMIT 같은 환경 변수에 맡기면 스팬이나
    # 필수 속성이 빠질 수 있다.
    limits = SpanLimits(
        max_span_attributes=SpanLimits.UNSET, max_span_attribute_length=SpanLimits.UNSET
    )
    resource = Resource.create({SERVICE_NAME: "runtime"})
    provider = TracerProvider(sampler=ALWAYS_ON, resource=resource, span_limits=limits)
    if endpoint is None:
        logger.warning("telemetry.disabled")
        return provider
    session = requests.Session()
    # HTTP_PROXY 같은 환경 변수를 따르면 인증 헤더와 대화가 프록시로 나간다.
    session.trust_env = False
    # 인증 헤더는 전송기가 OTEL_EXPORTER_OTLP_TRACES_HEADERS에서 직접 읽는다.
    exporter = OTLPSpanExporter(endpoint=endpoint, timeout=EXPORT_TIMEOUT, session=session)
    provider.add_span_processor(OwnSpanProcessor(exporter))
    return provider


def common_attributes(run: RunRequest, operation: str) -> dict[str, str]:
    """모든 스팬에 넣는 속성. 뿌리 스팬이 전송되지 못해도 세션을 찾게 한다."""
    return {
        "session.id": run.session_id,
        "user.id": run.subject,
        "aiagenthub.run_id": run.run_id,
        "gen_ai.agent.name": run.agent_id,
        "gen_ai.operation.name": operation,
    }


def clean(text: str) -> str:
    """UTF-8로 쓸 수 없는 글자를 바꾼다. 모델이 만든 글에 하나라도 있으면 스팬을 통째로 잃는다."""
    return text.encode("utf-8", "replace").decode("utf-8")


def to_json(value: Any) -> str:
    return clean(json.dumps(value, ensure_ascii=False))


def text_message(role: str, text: str) -> dict[str, Any]:
    return {"role": role, "parts": [{"type": "text", "content": text}]}


def input_messages(messages: Sequence[BaseMessage]) -> str:
    return to_json([_message(message) for message in messages])


def output_message(message: AIMessage) -> str:
    # OpenTelemetry의 이름은 OpenAI의 "tool_calls"와 달리 단수다.
    reason = "tool_call" if message.tool_calls else "stop"
    return to_json([_message(message) | {"finish_reason": reason}])


def _message(message: BaseMessage) -> dict[str, Any]:
    """OpenTelemetry GenAI의 메시지 형식으로 바꾼다."""
    if isinstance(message, ToolMessage):
        part = {
            "type": "tool_call_response",
            "id": message.tool_call_id,
            "response": message.text,
        }
        return {"role": "tool", "parts": [part]}
    converted = text_message(ROLES.get(message.type, message.type), message.text)
    if isinstance(message, AIMessage) and message.tool_calls:
        calls = [
            {"type": "tool_call", "id": call["id"], "name": call["name"], "arguments": call["args"]}
            for call in message.tool_calls
        ]
        converted["parts"] = [*(converted["parts"] if message.text else []), *calls]
    return converted
