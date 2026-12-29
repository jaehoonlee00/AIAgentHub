"""정상 실행, 정의 읽기, 후속 질문, 도구 실패(진짜 PostgreSQL, 가짜 모델과 게이트웨이)."""

import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from aiagenthub_harness import Harness, HarnessEvent, RunRequest, open_harness
from jsonschema import Draft202012Validator
from jsonschema.validators import validator_for

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "contracts/harness/event.schema.json"
EVENT = Draft202012Validator(
    json.loads(CONTRACT.read_text(encoding="utf-8")),
    format_checker=validator_for({}).FORMAT_CHECKER,
)
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
Ask = Callable[..., RunRequest]


async def collect(harness: Harness, request: RunRequest) -> list[HarnessEvent]:
    events = []
    async for event in harness.run(request):
        record = {"seq": 1, "run_id": request.run_id, "at": "2026-12-29T00:00:00Z"}
        EVENT.validate({**record, "type": event.type, "data": event.data})
        events.append(event)
    return events


def results(events: list[HarnessEvent]) -> list[dict[str, Any]]:
    return [event.data for event in events if event.type == "tool.completed"]


def call(name: str, arguments: Any = None, call_id: str = "call_0") -> dict[str, Any]:
    function = {"name": name, "arguments": json.dumps(arguments or {})}
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": call_id, "type": "function", "function": function}],
    }


def once(message: dict[str, Any]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """처음에는 message를, 도구 결과를 받은 뒤에는 답을 돌려준다."""

    def reply(body: dict[str, Any]) -> dict[str, Any]:
        if body["messages"][-1]["role"] == "tool":
            return {"role": "assistant", "content": "확인했습니다."}
        return message

    return reply


async def test_main_path(env: dict, model: Any, gateway: Any, ask: Ask) -> None:
    async with open_harness() as harness:
        assert harness.has_agent("expense-agent")
        assert not harness.has_agent("no-such-agent")
        assert not harness.has_agent("../agent-defs/expense-agent")
        events = await collect(harness, ask())

    assert [event.type for event in events] == [
        "run.started",
        *["tool.started", "tool.completed"] * 3,
        "message.assistant",
    ]
    assert events[-1].data["text"].startswith("가용 잔액")
    assert len(model.requests) == 4
    assert set(model.paths) == {"/v1/chat/completions"}
    assert [name for name, _ in gateway.received] == TOOLS

    # 호출마다 새 call_id, 새 토큰, 새 스팬을 쓰고 이벤트와 헤더의 값이 같다.
    trace_id = events[0].data["trace_id"]
    started = [event.data for event in events if event.type == "tool.started"]
    assert [data["call_id"] for data in started] == [r["call_id"] for r in results(events)]
    headers = [received for _, received in gateway.received]
    assert [h["x-tool-call-id"] for h in headers] == [data["call_id"] for data in started]
    assert all(UUID(data["call_id"]) for data in started)
    assert len({h["authorization"] for h in headers}) == 3
    assert all(re.fullmatch(r"Bearer tool-token-\w+", h["authorization"]) for h in headers)
    parents = [h["traceparent"].split("-") for h in headers]
    assert {parent[1] for parent in parents} == {trace_id}
    assert len({parent[2] for parent in parents}) == 3

    # 모델이 받은 도구 결과가 이벤트의 result와 같다.
    seen = [m["content"] for m in model.requests[-1]["messages"] if m["role"] == "tool"]
    assert seen == [r["result"] for r in results(events)]


# 뒤의 둘은 deepagents에 내장 프로필이 있어 지침과 도구를 덧붙이는 이름이다.
@pytest.mark.parametrize("name", ["fake-model", "gpt-5.3-codex", "openai:gpt-5.3-codex"])
async def test_model_request_matches_the_definition(
    env: dict, model: Any, ask: Ask, agent_dir: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv("MODEL_NAME", name)
    ledger = json.loads((ROOT / "contracts/tools/expense-ledger.json").read_text(encoding="utf-8"))
    contract = {tool["name"]: tool for tool in ledger["tools"]}
    instructions = agent_dir / "expense-agent/AGENTS.md"
    definition = agent_dir / "expense-agent/agent.yaml"

    def sent() -> tuple[str, list[dict[str, Any]]]:
        body = model.requests[-1]
        assert body["model"] == name
        assert [m["role"] for m in body["messages"]].count("system") == 1
        return body["messages"][0]["content"], [tool["function"] for tool in body["tools"]]

    def expected(names: list[str]) -> list[dict[str, Any]]:
        tools = [contract[name] for name in names]
        return [
            {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}
            for t in tools
        ]

    async with open_harness() as harness:
        await collect(harness, ask())
        assert sent() == (instructions.read_text(encoding="utf-8"), expected(TOOLS))

        # 다시 띄우지 않아도 다음 실행에 반영된다.
        instructions.write_text("새 지침", encoding="utf-8")
        definition.write_text(
            "id: expense-agent\ndescription: 시험\ntools: [list_expenses]\n", encoding="utf-8"
        )
        model.reply = lambda body: {"role": "assistant", "content": "네"}
        await collect(harness, ask())
        assert sent() == ("새 지침", expected(["list_expenses"]))


async def test_follow_up_sees_the_earlier_turn(env: dict, model: Any, ask: Ask) -> None:
    async with open_harness() as harness:
        first = ask("첫 질문")
        answer = (await collect(harness, first))[-1].data["text"]
        events = await collect(harness, ask("그럼 영업2팀은?", after=first))

    assert [event.type for event in events].count("tool.completed") == 3
    said = [(m["role"], m["content"]) for m in model.requests[4]["messages"]]
    assert ("user", "첫 질문") in said and ("assistant", answer) in said
    assert said[-1] == ("user", "그럼 영업2팀은?")


async def test_long_conversation_reaches_the_model_unchanged(
    env: dict, model: Any, gateway: Any, ask: Ask
) -> None:
    """요약이나 큰 결과 옮기기가 끼어들면 모델 호출이 늘고 앞 대화가 바뀐다."""
    text = "가" * 400_000
    for name in TOOLS:
        gateway.behavior[name] = lambda: text
    async with open_harness() as harness:
        first = ask()
        await collect(harness, first)
        assert len(model.requests) == 4
        await collect(harness, ask("그럼 영업2팀은?", after=first))
    assert len(model.requests) == 8
    seen = [m["content"] for m in model.requests[-1]["messages"] if m["role"] == "tool"]
    assert seen == [text] * 6


def calls_budget() -> dict[str, Any]:
    arguments = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
    return call("get_budget_status", arguments)


@pytest.mark.parametrize("name", ["request_budget_transfer", "read_file", "task", "no_such_tool"])
async def test_tool_outside_the_definition(
    env: dict, model: Any, gateway: Any, ask: Ask, name: str
) -> None:
    model.reply = once(call(name, {"file_path": "/etc/passwd"}))
    async with open_harness() as harness:
        events = await collect(harness, ask())
    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "not_available")
    assert events[-1].type == "message.assistant"
    assert gateway.received == []


async def test_error_reported_by_the_tool_reaches_the_model(
    env: dict, model: Any, gateway: Any, ask: Ask
) -> None:
    # 필수 항목이 빠진 입력은 MCP 서버가 isError로 거부한다.
    model.reply = once(call("get_budget_status", {"department": "영업1팀"}))
    async with open_harness() as harness:
        events = await collect(harness, ask())
    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "call_failed")
    assert "expense_item" in result["result"]
    assert model.requests[-1]["messages"][-1]["content"] == result["result"]


@pytest.mark.parametrize("failure", ["unreachable", "refused", "denied", "timeout", "token"])
async def test_failed_call_becomes_a_fixed_message(
    env: dict, model: Any, gateway: Any, ask: Ask, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    request = ask()
    model.reply = once(calls_budget())
    if failure == "unreachable":
        monkeypatch.setenv("MCP_GATEWAY_URL", "http://127.0.0.1:1/mcp")
    elif failure == "refused":
        gateway.reject = 401
    elif failure == "denied":
        gateway.deny = True
    elif failure == "timeout":
        monkeypatch.setenv("TOOL_TIMEOUT_SECONDS", "1")
        gateway.behavior["get_budget_status"] = lambda: asyncio.sleep(5)
    else:

        def broken() -> str:
            raise RuntimeError("secret-detail")

        request = replace(request, tool_token=broken)

    async with asyncio.timeout(15):
        async with open_harness() as harness:
            events = await collect(harness, request)

    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "call_failed")
    assert result["result"].startswith("도구를 부르지 못했다.")
    assert events[-1].type == "message.assistant"


async def test_proxy_settings_do_not_apply_to_the_gateway_and_traces(
    env: dict, gateway: Any, collector: Any, ask: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 모델은 프록시를 거쳐야 할 수 있어 환경 변수를 따른다. 여기서는 모델만 예외로 둔다.
    monkeypatch.setenv("NO_PROXY", env["MODEL_BASE_URL"].split("/")[2])
    monkeypatch.delenv("no_proxy", raising=False)
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    async with open_harness() as harness:
        events = await collect(harness, ask())
    assert [result["status"] for result in results(events)] == ["ok"] * 3
    assert len(gateway.received) == 3
    assert len(collector.spans()) == 8


async def test_cancel_is_not_swallowed(env: dict, model: Any, gateway: Any, ask: Ask) -> None:
    gateway.behavior["get_budget_status"] = lambda: asyncio.sleep(5)
    request = ask()
    async with open_harness() as harness:
        running = asyncio.create_task(collect(harness, request))
        async with asyncio.timeout(10):
            while not gateway.received:
                await asyncio.sleep(0.02)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

        # 취소된 자리에서 이어 갈 수 있다.
        gateway.behavior.clear()
        events = await collect(harness, ask(after=request))
    assert events[-1].type == "message.assistant"
    assert gateway.count("get_budget_status") == 2


async def test_unknown_message_starts_over(env: dict, model: Any, ask: Ask) -> None:
    """질문을 저장하기 전에 죽은 실행을 재개하면 그 질문으로 시작한다."""
    lost = ask("사라진 질문")
    resumed = replace(lost, run_id=str(uuid4()))
    async with open_harness() as harness:
        events = await collect(harness, resumed)
    assert events[-1].type == "message.assistant"
    assert model.requests[0]["messages"][-1]["content"] == "사라진 질문"
