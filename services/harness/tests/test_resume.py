"""강제 종료와 재개(진짜 PostgreSQL과 프로세스)."""

import asyncio
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest
from aiagenthub_harness import (
    Harness,
    HarnessError,
    HarnessEvent,
    RunRequest,
    open_harness,
    runtime,
)
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

pytestmark = pytest.mark.integration

SCRIPT = Path(__file__).with_name("run_harness.py")
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
Ask = Callable[..., RunRequest]


async def collect(harness: Harness, request: RunRequest) -> list[HarnessEvent]:
    return [event async for event in harness.run(request)]


async def start(request: RunRequest) -> asyncio.subprocess.Process:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(SCRIPT),
        env=dict(os.environ),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    fields = {k: v for k, v in vars(request).items() if k != "tool_token"}
    assert process.stdin is not None
    process.stdin.write(json.dumps({**fields, "token": "t"}).encode())
    process.stdin.close()
    return process


async def finish(process: asyncio.subprocess.Process) -> list[dict[str, Any]]:
    assert process.stdout is not None
    events = [json.loads(line) async for line in process.stdout]
    await process.wait()
    return events


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(30):
        while not condition():
            await asyncio.sleep(0.05)


def saved(database: str, text: str) -> bool:
    """중간 결과가 체크포인트에 쓰였는지 본다."""
    with psycopg.connect(database) as conn:
        found = conn.execute(
            "SELECT EXISTS (SELECT FROM checkpoint.checkpoint_writes"
            " WHERE position(convert_to(%s, 'UTF8') IN blob) > 0)",
            [text],
        ).fetchone()
    return bool(found and found[0])


def assert_complete(body: dict[str, Any]) -> None:
    """모델에 보낸 대화에서 도구 호출마다 결과가 하나씩 있다."""
    waiting: list[str] = []
    for message in body["messages"]:
        if message["role"] == "tool":
            waiting.remove(message["tool_call_id"])
        else:
            assert waiting == []
            waiting = [call["id"] for call in message.get("tool_calls") or []]
    assert waiting == []


async def test_killed_during_the_second_tool(
    env: dict, model: Any, gateway: Any, collector: Any, ask: Ask
) -> None:
    gateway.behavior["list_expenses"] = lambda: asyncio.sleep(60)
    request = ask()
    process = await start(request)
    await until(lambda: gateway.count("list_expenses") == 1)
    process.kill()
    before = await finish(process)
    assert process.returncode == -9
    assert [event["type"] for event in before] == [
        "run.started",
        "tool.started",
        "tool.completed",
        "tool.started",
    ]
    # 끊긴 도구 호출과 뿌리 스팬만 빠지고, 앞서 끝난 호출은 도착해 있다.
    sent = collector.spans()
    names = ["chat fake-model", *[f"execute_tool {name}" for name in TOOLS]]
    chat, first, second, third = names
    assert [span.name for span in sent] == [chat, first, chat]
    assert {span.trace_id for span in sent} == {before[0]["data"]["trace_id"]}
    assert "gen_ai.tool.call.result" in sent[1].attributes

    gateway.behavior.clear()
    process = await start(ask(after=request))
    after = await finish(process)
    assert process.returncode == 0
    resumed = collector.spans()[len(sent) :]
    root = "invoke_agent expense-agent"
    assert [span.name for span in resumed] == [second, chat, third, chat, root]
    assert {span.trace_id for span in resumed} == {after[0]["data"]["trace_id"]}
    assert resumed[-1].attributes["aiagenthub.resumed"] is True
    assert {span.attributes["session.id"] for span in sent + resumed} == {request.session_id}
    assert [event["type"] for event in after] == [
        "run.started",
        *["tool.started", "tool.completed"] * 2,
        "message.assistant",
    ]
    assert after[0]["data"]["trace_id"] != before[0]["data"]["trace_id"]
    assert after[1]["data"]["call_id"] != before[3]["data"]["call_id"]
    assert [gateway.count(tool) for tool in TOOLS] == [1, 2, 1]
    # 끝난 모델 호출은 되풀이하지 않는다.
    assert len(model.requests) == 4
    assert_complete(model.requests[-1])


async def test_killed_while_tools_run_together(
    env: dict, database: str, model: Any, gateway: Any, ask: Ask
) -> None:
    def reply(body: dict[str, Any]) -> dict[str, Any]:
        if body["messages"][-1]["role"] == "tool":
            return {"role": "assistant", "content": "확인했습니다."}
        arguments = '{"department": "가", "expense_item": "나", "quarter": "2026-Q4"}'
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"c{i}",
                    "type": "function",
                    "function": {"name": name, "arguments": arguments},
                }
                for i, name in enumerate(TOOLS)
            ],
        }

    model.reply = reply
    gateway.behavior["list_expenses"] = lambda: asyncio.sleep(60)
    request = ask()
    process = await start(request)
    await until(
        lambda: (
            gateway.count("list_expenses") == 1
            and saved(database, "get_budget_status: 가")
            and saved(database, "check_expense_policy: 가")
        )
    )
    process.kill()
    before = await finish(process)
    assert [event["type"] for event in before].count("tool.completed") == 2

    gateway.behavior.clear()
    after = await finish(await start(ask(after=request)))
    assert [event["type"] for event in after] == [
        "run.started",
        "tool.started",
        "tool.completed",
        "message.assistant",
    ]
    assert [gateway.count(tool) for tool in TOOLS] == [1, 2, 1]
    assert len(model.requests) == 2
    assert_complete(model.requests[-1])


async def test_resume_after_the_answer_was_saved(env: dict, model: Any, ask: Ask) -> None:
    request = ask()
    async with open_harness() as harness:
        first = await collect(harness, request)
        again = await collect(harness, ask(after=request))
    assert [event.type for event in again] == ["run.started", "message.assistant"]
    assert again[-1] == first[-1]
    assert len(model.requests) == 4


async def test_resume_after_a_failed_model_call(env: dict, model: Any, ask: Ask) -> None:
    healthy = model.reply
    model.reply = lambda body: (503, {}) if len(model.requests) >= 2 else healthy(body)
    request = ask()
    async with open_harness() as harness:
        with pytest.raises(HarnessError, match="model_unavailable"):
            await collect(harness, request)
        model.reply = healthy
        events = await collect(harness, ask(after=request))
    assert [event.type for event in events].count("tool.completed") == 2
    assert events[-1].type == "message.assistant"


async def test_resume_from_every_write(
    env: dict, model: Any, gateway: Any, ask: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """체크포인터가 어느 쓰기에서 멈춰도 이어서 끝나고, 도구 호출은 하나까지만 되풀이된다."""

    class DyingSaver(AsyncPostgresSaver):
        remaining: int | None = None

        def _spend(self) -> None:
            if DyingSaver.remaining is not None:
                if DyingSaver.remaining == 0:
                    raise RuntimeError("멈춤")
                DyingSaver.remaining -= 1

        async def aput(self, *args: Any, **kwargs: Any) -> Any:
            self._spend()
            return await super().aput(*args, **kwargs)

        async def aput_writes(self, *args: Any, **kwargs: Any) -> None:
            self._spend()
            await super().aput_writes(*args, **kwargs)

    monkeypatch.setattr(runtime, "AsyncPostgresSaver", DyingSaver)
    died = 0
    async with open_harness() as harness:
        # 앞선 대화가 있는 세션과 없는 세션을 모두 본다.
        for earlier in (False, True):
            for writes in range(100):
                previous = None
                if earlier:
                    previous = ask("앞선 질문")
                    await collect(harness, previous)
                request = ask("이번 질문", after=previous)
                gateway.received.clear()
                DyingSaver.remaining = writes
                try:
                    await collect(harness, request)
                    break
                except HarnessError as error:
                    assert error.code == "internal_error"
                    died += 1
                finally:
                    DyingSaver.remaining = None

                events = await collect(harness, ask(after=request))
                assert events[-1].type == "message.assistant", writes
                assert 3 <= len(gateway.received) <= 4, writes
                last = model.requests[-1]
                assert_complete(last)
                questions = [m["content"] for m in last["messages"] if m["role"] == "user"]
                assert questions == ["앞선 질문"] * earlier + ["이번 질문"], writes
            else:
                pytest.fail("끝나지 않았다")
    assert died > 20
