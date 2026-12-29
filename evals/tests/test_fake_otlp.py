import copy
import gzip
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from aiagenthub_evals.fake_otlp import FakeOtlp, create_app, span_problems
from aiagenthub_evals.serving import running
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

SESSION = "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a01"
OTHER = "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a02"
CALL_ID = "5a1f0a0e-3c0a-4a53-8f0b-6f1f6f1f2a11"
HEADERS = {"Content-Type": "application/x-protobuf"}


@pytest.fixture
def otlp() -> Iterator[FakeOtlp]:
    with running(create_app()) as url:
        yield FakeOtlp(url)


def tool_attributes(session_id: str = SESSION) -> dict[str, Any]:
    return {
        "session.id": session_id,
        "user.id": "finance-01",
        "aiagenthub.run_id": "0b0c2f0e-6a52-4c55-9a55-0f8f5f2f7f10",
        "gen_ai.agent.name": "expense-agent",
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.tool.name": "get_budget_status",
        "aiagenthub.call_id": CALL_ID,
        "gen_ai.tool.call.arguments": '{"department": "영업1팀"}',
        "gen_ai.tool.call.result": "도구를 쓸 수 없었다",
    }


def export(*attributes: dict[str, Any]) -> ExportTraceServiceRequest:
    request = ExportTraceServiceRequest()
    scope = request.resource_spans.add().scope_spans.add()
    scope.scope.name = "aiagenthub_harness"
    for values in attributes:
        span = scope.spans.add()
        span.trace_id = bytes.fromhex("0af7651916cd43dd8448eb211c80319c")
        span.span_id = bytes.fromhex("b7ad6b7169203331")
        span.name = "execute_tool get_budget_status"
        span.start_time_unix_nano, span.end_time_unix_nano = 10, 30
        event = span.events.add()
        event.name = "event-only-text"
        for key, value in values.items():
            item = span.attributes.add()
            item.key = key
            if isinstance(value, bool):
                item.value.bool_value = value
            elif isinstance(value, int):
                item.value.int_value = value
            else:
                item.value.string_value = value
    return request


def test_spans_are_found_by_session(otlp: FakeOtlp) -> None:
    first = export({**tool_attributes(), "count": 3, "flag": True}, tool_attributes(OTHER))
    body = gzip.compress(first.SerializeToString())
    response = httpx.post(
        otlp.endpoint,
        content=body,
        headers={**HEADERS, "Content-Encoding": "gzip"},
        trust_env=False,
    )
    assert response.status_code == 200
    second = export(tool_attributes()).SerializeToString()
    httpx.post(otlp.endpoint, content=second, headers=HEADERS, trust_env=False)

    assert len(otlp.spans()) == 3
    found = otlp.spans(SESSION)
    assert len(found) == 2
    assert found[0]["trace_id"] == "0af7651916cd43dd8448eb211c80319c"
    assert found[0]["parent_span_id"] is None
    assert found[0]["end_ns"] - found[0]["start_ns"] == 20
    assert found[0]["attributes"]["count"] == 3
    assert found[0]["attributes"]["flag"] is True
    assert span_problems(found[1]) == []
    # 속성 밖에 있는 글도 원본에서는 찾을 수 있다. 압축해 보낸 것도 풀려 있다.
    assert otlp.raw().count(b"event-only-text") == 3

    assert otlp.rejected() == []
    otlp.reset()
    assert otlp.spans() == [] and otlp.raw() == b""


def test_unreadable_bodies_are_rejected(otlp: FakeOtlp) -> None:
    for headers, status in (
        ({"Content-Type": "application/json"}, 415),
        (HEADERS, 400),
        ({**HEADERS, "Content-Encoding": "gzip"}, 400),
    ):
        response = httpx.post(otlp.endpoint, content=b"{}", headers=headers, trust_env=False)
        assert response.status_code == status
    # 다른 형식이나 경로로 새어 나온 것도 비밀을 찾을 때 보여야 한다.
    logs = otlp.endpoint.replace("traces", "logs")
    httpx.post(logs, content=b"leaked-text", headers=HEADERS, trust_env=False)
    assert otlp.spans() == []
    assert [item["status"] for item in otlp.rejected()] == [415, 400, 400, 404]
    assert otlp.raw().count(b"{}") == 3 and b"leaked-text" in otlp.raw()


SPAN: dict[str, Any] = {
    "name": "execute_tool get_budget_status",
    "status": "UNSET",
    "attributes": tool_attributes(),
}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"attributes": {"session.id": None}}, "session.id"),
        ({"attributes": {"aiagenthub.call_id": "call_0"}}, "call_id"),
        ({"attributes": {"gen_ai.tool.call.arguments": "영업1팀"}}, "arguments가 JSON이 아니다"),
        ({"name": "tool"}, "이름이"),
        ({"attributes": {"error.type": "call_failed"}}, "ERROR가 아니다"),
        ({"status": "ERROR"}, "error.type이 없다"),
    ],
)
def test_broken_spans_are_reported(change: dict[str, Any], expected: str) -> None:
    assert span_problems(SPAN) == []
    span = copy.deepcopy(SPAN)
    for key, value in change.get("attributes", {}).items():
        if value is None:
            del span["attributes"][key]
        else:
            span["attributes"][key] = value
    span.update({key: value for key, value in change.items() if key != "attributes"})
    problems = span_problems(span)
    assert any(re.search(expected, problem) for problem in problems), problems


@pytest.mark.parametrize("module", ["fake_model", "fake_otlp"])
def test_servers_start_from_the_command_line(module: str) -> None:
    """컨테이너가 쓰는 명령. 작업 디렉터리가 저장소가 아니어도 뜬다."""
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", f"aiagenthub_evals.{module}", "--port", str(port)]
    process = subprocess.Popen(command, cwd=os.sep)
    try:
        deadline = time.monotonic() + 15
        while True:
            try:
                url = f"http://127.0.0.1:{port}/_test/reset"
                assert httpx.post(url, trust_env=False).status_code == 204
                break
            except httpx.ConnectError:
                assert process.poll() is None and time.monotonic() < deadline
                time.sleep(0.05)
    finally:
        process.terminate()
        process.wait(10)
