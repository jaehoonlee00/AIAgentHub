"""실패 코드와, 비밀이 새지 않는지(진짜 PostgreSQL)."""

import logging
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest
from aiagenthub_harness import HarnessError, HarnessEvent, RunRequest, open_harness
from psycopg import sql

pytestmark = pytest.mark.integration

Ask = Callable[..., RunRequest]


async def fail(request: RunRequest) -> tuple[HarnessError, list[HarnessEvent]]:
    events: list[HarnessEvent] = []
    async with open_harness() as harness:
        with pytest.raises(HarnessError) as caught:
            async for event in harness.run(request):
                events.append(event)
    assert events[0].type == "run.started"
    assert "message.assistant" not in [event.type for event in events]
    # 원래 예외로 거슬러 갈 길이 없다.
    assert caught.value.__cause__ is None and caught.value.__context__ is None
    return caught.value, events


def broken(tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
    return {"role": "assistant", "content": None, "tool_calls": tool_calls}


def function(name: str, arguments: str) -> dict[str, Any]:
    return {"id": "c", "type": "function", "function": {"name": name, "arguments": arguments}}


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        ((401, {"error": {"message": "x"}}), "model_auth_failed"),
        ((403, {}), "model_auth_failed"),
        ((408, {}), "model_unavailable"),
        ((429, {}), "model_unavailable"),
        ((500, "oops"), "model_unavailable"),
        ((503, {}), "model_unavailable"),
        (None, "model_unavailable"),
        ((400, {"error": {"message": "x", "code": "context_length_exceeded"}}), "model_error"),
        ((404, {}), "model_error"),
        ((200, "<html>"), "model_error"),
        ((200, {"unexpected": True}), "model_error"),
        ({"role": "assistant", "content": ""}, "model_error"),
        ({"role": "assistant", "content": "잔액은 1,2", "finish_reason": "length"}, "model_error"),
        (broken([function("list_expenses", '{"department": ')]), "model_error"),
        (broken([function("list_expenses", "[1]")]), "model_error"),
    ],
    ids=str,
)
async def test_model_failures(env: dict, model: Any, ask: Ask, reply: Any, code: str) -> None:
    model.reply = lambda _: reply
    error, _ = await fail(ask())
    assert error.code == code


async def test_unreachable_model(env: dict, ask: Ask, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_BASE_URL", "http://127.0.0.1:1/v1")
    error, _ = await fail(ask())
    assert error.code == "model_unavailable"


async def test_step_limit(
    env: dict, model: Any, gateway: Any, ask: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_MAX_MODEL_CALLS", "3")
    error, events = await fail(ask())
    assert error.code == "step_limit"
    assert len(model.requests) == 3
    assert [event.type for event in events].count("tool.completed") == 3


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("agent.yaml", "id: expense-agent\ntools: []\n"),
        ("agent.yaml", "id: other\ndescription: x\ntools: []\n"),
        ("agent.yaml", "id: expense-agent\ndescription: x\ntools: [no_such_tool]\n"),
        ("agent.yaml", "id: [\n"),
        ("AGENTS.md", None),
    ],
)
async def test_invalid_definition(
    env: dict,
    model: Any,
    ask: Ask,
    agent_dir: Path,
    collector: Any,
    caplog: pytest.LogCaptureFixture,
    name: str,
    text: str | None,
) -> None:
    path = agent_dir / "expense-agent" / name
    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")
    request = ask()
    error, _ = await fail(request)
    assert error.code == "agent_definition_invalid"
    [record] = [r for r in caplog.records if r.getMessage() == "agent.definition_invalid"]
    assert vars(record)["session_id"] == request.session_id
    assert vars(record)["run_id"] == request.run_id
    assert model.requests == []
    [span] = collector.spans()
    assert span.failed and span.attributes["error.type"] == "agent_definition_invalid"


async def test_unexpected_error(
    env: dict, ask: Ask, database: str, caplog: pytest.LogCaptureFixture
) -> None:
    async with open_harness() as harness:
        with psycopg.connect(database) as conn:
            conn.execute("DROP TABLE checkpoint.checkpoints")
        with pytest.raises(HarnessError) as caught:
            async for _ in harness.run(ask()):
                pass
    assert caught.value.code == "internal_error"
    assert caught.value.__context__ is None
    [record] = [r for r in caplog.records if r.getMessage() == "harness.internal_error"]
    assert vars(record)["error_type"] == "UndefinedTable"


def dump(database: str) -> bytes:
    """checkpoint 스키마의 모든 표에 있는 모든 값."""
    values: list[bytes] = []
    with psycopg.connect(database) as conn:
        tables = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'checkpoint'"
        ).fetchall()
        for (table,) in tables:
            query = sql.SQL("SELECT * FROM checkpoint.{}").format(sql.Identifier(table))
            for row in conn.execute(query):
                values += [v if isinstance(v, bytes) else str(v).encode() for v in row]
    return b"\n".join(values)


async def test_secrets_do_not_leak(
    env: dict,
    database: str,
    model: Any,
    gateway: Any,
    collector: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "Authorization=Basic otlp-secret")
    caplog.set_level(logging.INFO)
    healthy = model.reply

    def reply(body: dict[str, Any]) -> Any:
        if len(model.requests) < 3:
            return healthy(body)
        # 받은 키를 오류 글에 되돌려주는 서버.
        return 401, {"error": {"message": f"Incorrect API key provided: {model.last_key}"}}

    model.reply = reply
    gateway.behavior["list_expenses"] = lambda: 1 / 0
    request = ask("찾을 수 있는 질문")
    error, events = await fail(request)
    assert error.code == "model_auth_failed"

    key = env["MODEL_API_KEY"]
    assert model.last_key == key
    tokens = [h["authorization"].removeprefix("Bearer ") for _, h in gateway.received]
    assert len(tokens) == 2

    stored = dump(database)
    assert "찾을 수 있는 질문".encode() in stored
    assert b"model_auth_failed" in stored
    logs = "\n".join(str(vars(record)) for record in caplog.records)
    assert "'status_code': 401" in logs
    written = "\n".join(
        [logs, *capfd.readouterr(), repr(events), repr(request), *traceback.format_exception(error)]
    )
    assert {h["authorization"] for h in collector.headers} == {"Basic otlp-secret"}
    failed = [span for span in collector.spans() if span.failed]
    assert [span.attributes["error.type"] for span in failed] == [
        "call_failed",
        *["model_auth_failed"] * 2,
    ]
    assert {span.status_message for span in failed} == {""}
    traces = b"\n".join(collector.bodies)
    assert "찾을 수 있는 질문".encode() in traces
    for secret in [key, *tokens, "otlp-secret"]:
        assert secret.encode() not in stored and secret.encode() not in traces
        assert secret not in written
    for output in (written.encode(), stored, traces):
        assert b"Incorrect API key" not in output
    assert b"division by zero" not in traces
