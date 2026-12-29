"""스팬의 내용과 전송. collector.spans()가 모든 스팬을 계약의 스키마와 견준다."""

import hashlib
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_harness import HarnessEvent, RunRequest, open_harness, runtime, telemetry
from langchain_core.messages import HumanMessage
from opentelemetry import trace

Ask = Callable[..., RunRequest]
integration = pytest.mark.integration


async def run(request: RunRequest) -> list[HarnessEvent]:
    async with open_harness() as harness:
        return [event async for event in harness.run(request)]


def text(role: str, content: str) -> dict[str, Any]:
    return {"role": role, "parts": [{"type": "text", "content": content}]}


@integration
async def test_spans_of_a_run(
    env: dict, model: Any, gateway: Any, collector: Any, ask: Ask, agent_dir: Path
) -> None:
    request = ask()
    events = await run(request)
    spans = collector.spans()
    root = spans[-1]
    chats = [span for span in spans if span.name == "chat fake-model"]
    tools = [span for span in spans if span.name.startswith("execute_tool ")]
    assert (len(spans), len(chats), len(tools)) == (8, 4, 3)
    assert {span.trace_id for span in spans} == {events[0].data["trace_id"]}
    assert {span.parent_id for span in spans[:-1]} == {root.span_id}
    assert not any(span.failed for span in spans)
    assert all(span.duration > 0 for span in spans)
    for span in spans:
        assert span.attributes["session.id"] == request.session_id
        assert span.attributes["user.id"] == request.subject
        assert span.attributes["aiagenthub.run_id"] == request.run_id

    folder = agent_dir / "expense-agent"
    files = (folder / "agent.yaml").read_bytes() + (folder / "AGENTS.md").read_bytes()
    answer = text("assistant", events[-1].data["text"]) | {"finish_reason": "stop"}
    assert (root.name, root.parent_id) == ("invoke_agent expense-agent", "")
    digest = root.attributes["aiagenthub.agent_definition_sha256"]
    assert digest == hashlib.sha256(files).hexdigest()
    assert root.attributes["aiagenthub.resumed"] is False
    assert root.json("gen_ai.input.messages") == [text("user", request.message)]
    assert root.json("gen_ai.output.messages") == [answer]

    # 모델이 실제로 받은 메시지와 같다.
    for body, chat in zip(model.requests, chats, strict=True):
        messages = chat.json("gen_ai.input.messages")
        assert [m["role"] for m in messages] == [m["role"] for m in body["messages"]]
        assert messages[0] == text("system", body["messages"][0]["content"])
        responses = [m["parts"][0]["response"] for m in messages if m["role"] == "tool"]
        assert responses == [m["content"] for m in body["messages"] if m["role"] == "tool"]
        assert chat.attributes["gen_ai.usage.input_tokens"] == 1
        assert chat.attributes["gen_ai.usage.output_tokens"] == 1
    [asked] = chats[0].json("gen_ai.output.messages")
    assert asked["finish_reason"] == "tool_call"
    assert [part["name"] for part in asked["parts"]] == ["get_budget_status"]
    assert chats[-1].json("gen_ai.output.messages") == [answer]

    # 이벤트, 게이트웨이가 받은 헤더, 스팬이 같은 호출을 가리킨다.
    completed = [event.data for event in events if event.type == "tool.completed"]
    started = [event.data for event in events if event.type == "tool.started"]
    for (name, headers), span, begin, end in zip(
        gateway.received, tools, started, completed, strict=True
    ):
        assert span.attributes["gen_ai.tool.name"] == name
        assert span.attributes["aiagenthub.call_id"] == headers["x-tool-call-id"]
        assert headers["traceparent"].split("-")[1:3] == [span.trace_id, span.span_id]
        assert span.json("gen_ai.tool.call.arguments") == begin["arguments"]
        assert span.attributes["gen_ai.tool.call.result"] == end["result"]
        assert span.attributes["gen_ai.tool.call.id"] == "call_0"


@integration
@pytest.mark.parametrize(
    ("tool", "kind"), [("list_expenses", "call_failed"), ("no_such_tool", "not_available")]
)
async def test_failed_tool_call(
    env: dict,
    model: Any,
    collector: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    kind: str,
) -> None:
    monkeypatch.setenv("MCP_GATEWAY_URL", "http://127.0.0.1:1/mcp")
    function = {"name": tool, "arguments": "{}"}
    request = {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "c", "type": "function", "function": function}],
    }
    model.reply = lambda body: (
        {"role": "assistant", "content": "확인하지 못했습니다."}
        if body["messages"][-1]["role"] == "tool"
        else request
    )
    events = await run(ask())
    [failed] = [span for span in collector.spans() if span.failed]
    assert (failed.name, failed.attributes["error.type"]) == (f"execute_tool {tool}", kind)
    assert failed.attributes["gen_ai.tool.call.result"] == events[2].data["result"]


@integration
@pytest.mark.parametrize("receiver", ["down", "stalled"])
async def test_run_finishes_without_the_receiver(
    env: dict,
    model: Any,
    collector: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
    receiver: str,
) -> None:
    model.reply = lambda _: {"role": "assistant", "content": "네"}
    if receiver == "down":
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://127.0.0.1:1/v1/traces")
    else:
        collector.delay = 30
    async with open_harness() as harness:
        before = time.monotonic()
        events = [event async for event in harness.run(ask())]
        elapsed = time.monotonic() - before
    assert events[-1].type == "message.assistant"
    # 스팬 둘에 시간 제한 2초씩.
    assert elapsed < 6


@integration
async def test_no_endpoint_sends_nothing(
    env: dict,
    collector: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    # 전송기는 이 변수도 읽는다. 계약에 없으므로 따르지 않는다.
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", collector.url.removesuffix("/v1/traces"))
    events = await run(ask())
    assert events[-1].type == "message.assistant"
    assert "telemetry.disabled" in [record.getMessage() for record in caplog.records]
    assert collector.bodies == []


@integration
async def test_library_spans_are_not_sent(
    env: dict, collector: Any, ask: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fastmcp가 우리와 같은 TracerProvider로 스팬을 만들어도 나가지 않는다."""
    library: list[str] = []

    class Spy(telemetry.SimpleSpanProcessor):
        def __init__(self) -> None:
            pass

        def on_end(self, span: Any) -> None:
            if span.instrumentation_scope.name != telemetry.SCOPE:
                library.append(span.instrumentation_scope.name)

        def shutdown(self) -> None:
            pass

    def open_shared(endpoint: str | None) -> Any:
        provider = telemetry.open_tracing(endpoint)
        provider.add_span_processor(Spy())
        monkeypatch.setattr(trace, "_TRACER_PROVIDER", provider)
        return provider

    monkeypatch.setattr(runtime, "open_tracing", open_shared)
    await run(ask())
    assert "fastmcp" in library
    assert len(collector.spans()) == 8


def test_every_span_is_sent_as_it_ends(
    collector: Any, ask: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTEL_TRACES_SAMPLER", "always_off")
    monkeypatch.setenv("OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT", "2")
    monkeypatch.setenv("OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT", "4")
    provider = telemetry.open_tracing(collector.url)
    tracer = provider.get_tracer(telemetry.SCOPE)
    # 짝 없는 서로게이트는 모델의 JSON에서 올 수 있고, UTF-8로 쓸 수 없다.
    attributes = telemetry.common_attributes(ask(), "chat") | {
        "gen_ai.request.model": "m",
        "gen_ai.input.messages": telemetry.input_messages([HumanMessage("앞\ud800뒤")]),
    }
    tracer.start_span("chat m", attributes=attributes).end()
    [span] = collector.spans()
    assert span.json("gen_ai.input.messages") == [text("user", "앞?뒤")]
    provider.shutdown()
