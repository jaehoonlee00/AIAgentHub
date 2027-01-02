"""쓰기 도구를 부를 때의 규칙과 고정 문구(진짜 PostgreSQL, 가짜 모델, 헤더를 적는 가짜 MCP 서버).

contracts/harness/README.md의 "쓰기 도구를 부를 때"와 "경계가 거부한 호출의 글"이다.
"""

import asyncio
import json
import logging
import os
import re
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_harness import (
    Harness,
    HarnessError,
    HarnessEvent,
    RunRequest,
    middleware,
    open_harness,
    writes,
)
from jsonschema import Draft202012Validator
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.integration

Ask = Callable[..., RunRequest]
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
STEP = "x-tool-step-id"
QUERY = "get_budget_status"
DONE = "확인했습니다."
# 아래 넷은 conftest.py의 가짜 MCP 서버와 같은 값이다.
TRANSFER = "request_budget_transfer"
STATUS_TOOL = "get_transfer_requests"
ARGUMENTS = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
TRANSFER_ARGUMENTS = {
    "from_department": "영업2팀",
    "to_department": "영업3팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 500_000,
}
SCRIPT = Path(__file__).with_name("run_harness.py")
EVENT = Draft202012Validator(
    json.loads(
        (Path(__file__).resolve().parents[3] / "contracts/harness/event.schema.json").read_text(
            encoding="utf-8"
        )
    )
)


async def collect(harness: Harness, request: RunRequest) -> list[HarnessEvent]:
    events = [event async for event in harness.run(request)]
    for event in events:
        record = {"seq": 1, "run_id": request.run_id, "at": "2026-12-29T00:00:00Z"}
        EVENT.validate({**record, "type": event.type, "data": event.data})
    return events


def results(events: list[HarnessEvent]) -> list[dict[str, Any]]:
    return [event.data for event in events if event.type == "tool.completed"]


async def start(request: RunRequest) -> asyncio.subprocess.Process:
    """하네스를 별도 프로세스에서 돌린다. 죽였다 재개하는 시험이 쓴다."""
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


def response(*names: str) -> dict[str, Any]:
    """도구 호출이 여럿 든 모델 응답. 입력은 도구에 맞는 것을 넣는다."""

    def arguments(name: str) -> dict[str, Any]:
        return {TRANSFER: TRANSFER_ARGUMENTS, STATUS_TOOL: {}}.get(name, ARGUMENTS)

    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_{index}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments(name))},
            }
            for index, name in enumerate(names)
        ],
    }


def script(*replies: dict[str, Any]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """마지막 질문 뒤의 모델 응답을 차례로 준다. 다 쓰면 답한다. 재개 뒤에도 맞게 돈다."""

    def reply(body: dict[str, Any]) -> dict[str, Any]:
        messages = body["messages"]
        last = max(i for i, message in enumerate(messages) if message["role"] == "user")
        turn = sum(message["role"] == "assistant" for message in messages[last + 1 :])
        return replies[turn] if turn < len(replies) else {"role": "assistant", "content": DONE}

    return reply


def tool_messages(model: Any) -> list[str]:
    """모델이 마지막으로 받은 대화의 도구 결과."""
    return [m["content"] for m in model.requests[-1]["messages"] if m["role"] == "tool"]


def kinds(events: list[Any]) -> list[tuple[str, str | None]]:
    return [(data["tool"], data.get("error_kind")) for data in results(events)]


async def test_two_writes_in_one_response_send_neither(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    collector: Any,
    ask: Ask,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """AC-M3-11. 전용 신청이 둘 든 응답은 하나도 보내지 않는다. 같은 응답의 조회는 보낸다."""
    model.reply = script(response(TRANSFER, QUERY, TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert [name for name, _ in gateway.received] == [QUERY]
    assert sorted(kinds(events), key=str) == sorted(
        [(TRANSFER, "one_write_per_response")] * 2 + [(QUERY, None)], key=str
    )
    refused = [m for m in tool_messages(model) if m == writes.ONE_WRITE_PER_RESPONSE]
    assert len(refused) == 2
    for part in (
        "한 번에 한 건",
        "접수된 것이 없다",
        "거부된 것이 아니다",
        "방금 함께 부른 신청 가운데",
        "접수되거나 거부된 신청은 다시 부르지 않는다",
    ):
        assert part in refused[0]
    assert events[-1].data["text"] == DONE
    # 막은 호출도 이벤트의 짝과 스팬을 남긴다.
    assert [event.type for event in events].count("tool.started") == 3
    spans = [span for span in collector.spans() if span.name == f"execute_tool {TRANSFER}"]
    assert [span.attributes["error.type"] for span in spans] == ["one_write_per_response"] * 2
    logged = [r for r in caplog.records if r.message == "tool.one_write_per_response"]
    assert len(logged) == 2 and all(r.levelname == "WARNING" for r in logged)
    assert {r.__dict__["call_id"] for r in logged} == {
        data["call_id"] for data in results(events) if data["tool"] == TRANSFER
    }


async def test_one_write_with_queries_is_sent(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    model.reply = script(response(QUERY, TRANSFER, "list_expenses"))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert sorted(name for name, _ in gateway.received) == sorted(
        [QUERY, TRANSFER, "list_expenses"]
    )
    assert {kind for _, kind in kinds(events)} == {None}
    # tool.completed의 result는 도구의 결과를 JSON 그대로 담는다. 진입 API가 신청 번호를 읽는다.
    [accepted] = [data for data in results(events) if data["tool"] == TRANSFER]
    assert json.loads(accepted["result"]) == json.loads(
        '{"request_id": "TRQ-000001", "status": "pending", "message": "접수됐다."}'
    )


async def test_writes_in_separate_responses_are_both_sent(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """사용자가 두 건을 말했으면 응답 둘에 나눠 부른다. 단계가 달라 접수 키가 다르다."""
    model.reply = script(response(TRANSFER), response(TRANSFER))
    async with open_harness() as harness:
        await collect(harness, ask(agent=writer))
    steps = [headers[STEP] for name, headers in gateway.received if name == TRANSFER]
    assert len(steps) == 2 and len(set(steps)) == 2


@pytest.mark.parametrize("unknown", [False, True])
async def test_150_calls_in_one_response_send_none(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    caplog: pytest.LogCaptureFixture,
    unknown: bool,
) -> None:
    """AC-M3-11. 상한을 넘은 응답은 0개가 닿고 실행은 다음 모델 호출로 가서 끝난다."""
    names = [QUERY] * 148 + [TRANSFER, "no_such_tool" if unknown else QUERY]
    model.reply = script(response(*names))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert gateway.received == []
    # 수가 맨 먼저다. 없는 도구의 호출도 같은 까닭으로 돌려준다.
    assert {kind for _, kind in kinds(events)} == {"too_many_calls"}
    assert len(results(events)) == 150
    assert set(tool_messages(model)) == {writes.too_many_calls(10)}
    assert "10개" in writes.too_many_calls(10) and "나눠서" in writes.too_many_calls(10)
    assert events[-1].data["text"] == DONE
    logged = [r for r in caplog.records if r.message == "tool.too_many_calls"]
    assert len(logged) == 150 and all(r.levelname == "WARNING" for r in logged)


async def test_repeating_too_many_calls_ends_at_the_step_limit(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_MAX_MODEL_CALLS", "3")
    model.reply = lambda _: response(*[TRANSFER] * 150)
    async with open_harness() as harness:
        with pytest.raises(HarnessError, match="step_limit"):
            await collect(harness, ask(agent=writer))
    assert gateway.received == [] and len(model.requests) == 3


@pytest.mark.parametrize(("count", "sent"), [(10, 10), (11, 0)])
async def test_the_limit_is_ten_by_default(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask, count: int, sent: int
) -> None:
    model.reply = script(response(*[QUERY] * count))
    async with open_harness() as harness:
        await collect(harness, ask(agent=writer))
    assert len(gateway.received) == sent


async def test_the_limit_comes_from_the_setting(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", "2")
    model.reply = script(response(QUERY, QUERY, QUERY), response(QUERY, QUERY))
    async with open_harness() as harness:
        await collect(harness, ask(agent=writer))
    assert len(gateway.received) == 2
    assert tool_messages(model)[:3] == [writes.too_many_calls(2)] * 3


async def test_every_call_carries_a_step_id(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """모든 도구 호출에 X-Tool-Step-Id가 간다. 호출마다, 질문마다 다르다. call_id와도 다르다."""
    model.reply = script(response(QUERY, TRANSFER), response(QUERY))
    async with open_harness() as harness:
        first = ask(agent=writer)
        events = await collect(harness, first)
        # 가짜 모델은 질문마다 같은 도구 호출 id(call_0)를 쓴다. 그래도 단계는 다르다.
        events += await collect(harness, ask("한 번 더 신청해 줘", after=first))
    steps = [headers[STEP] for _, headers in gateway.received]
    assert len(steps) == 6 and len(set(steps)) == 6
    assert all(UUID.fullmatch(step) for step in steps)
    assert not set(steps) & {headers["x-tool-call-id"] for _, headers in gateway.received}
    # 이벤트와 모델에게 가는 글에는 넣지 않는다.
    told = json.dumps([event.data for event in events]) + json.dumps(model.requests)
    assert not any(step in told for step in steps)


async def test_resumed_step_sends_the_same_step_id(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """AC-M3-10. 전용 호출 도중 죽은 실행을 재개하면 같은 단계가 같은 접수 키로 다시 나간다."""
    model.reply = script(response(TRANSFER))
    gateway.behavior[TRANSFER] = lambda: asyncio.sleep(60)
    request = ask(agent=writer)
    process = await start(request)
    async with asyncio.timeout(30):
        while gateway.count(TRANSFER) < 1:
            await asyncio.sleep(0.05)
    process.kill()
    before = await finish(process)
    assert process.returncode == -9

    gateway.behavior.clear()
    process = await start(ask(after=request))
    after = await finish(process)
    assert process.returncode == 0 and after[-1]["type"] == "message.assistant"
    first, second = [headers for name, headers in gateway.received if name == TRANSFER]
    assert first[STEP] == second[STEP] and UUID.fullmatch(first[STEP])
    assert first["x-tool-call-id"] != second["x-tool-call-id"]
    assert before[1]["data"]["call_id"] == first["x-tool-call-id"]

    # 같은 세션에서 사용자가 새로 말한 신청은 새 단계다.
    process = await start(ask("같은 전용을 한 번 더 신청해 줘", after=request))
    await finish(process)
    third = gateway.received[-1][1]
    assert gateway.count(TRANSFER) == 3 and third[STEP] != first[STEP]


async def test_call_without_a_step_id_is_not_sent(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """단계의 id를 얻지 못하면 보내지 않는다. 값을 지어내지 않는다."""
    monkeypatch.setattr(middleware, "step_id", lambda config: None)
    model.reply = script(response(TRANSFER, QUERY))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert gateway.received == []
    assert {kind for _, kind in kinds(events)} == {"call_failed"}
    # 보내지 않았으므로 쓰기 도구에도 "알 수 없다"가 아니라 부르지 못했다는 문구다.
    assert set(tool_messages(model)) == {middleware.CALL_FAILED}


CLAUSE = "contract.transfer.source_has_balance@0123abcd finance-budget@9f8e7d6c"
NOT_CHECKED = "지금은 확인할 수 없어 접수되지 않았다"
# 모델에게 가는 글 그대로다. 한 글자라도 바꾸면 실제 모델의 회귀 묶음을 다시 돌려야 한다
# (docs/prd/prd-m3.md 5.3절). 그래서 코드의 표를 부르지 않고 여기에 한 번 더 적는다.
PHRASES = {
    "not_requester": "이 사용자는 전용을 신청할 권한이 없다. 신청은 접수되지 않았다.",
    "over_limit": "금액이 건당 한도를 넘는다. 신청은 접수되지 않았다.",
    "policy_denied": "권한이 없어 거부됐다. 접수되지 않았다.",
    "contract_violation": (
        "업무 규칙에 맞지 않아 거부됐다. 없는 부서나 비목, 같은 부서, 보내는 쪽의 잔액 부족 "
        "가운데 하나다. 접수되지 않았다."
    ),
    "unchecked": (
        "지금은 확인할 수 없어 접수되지 않았다. 권한이나 규칙의 문제라고 말하지 않는다. "
        "잠시 뒤에 다시 요청할 수 있다."
    ),
    "not_allowed": "이 도구는 쓸 수 없다. 접수되지 않았다.",
    "rate_limited": (
        "이 실행에서 낼 수 있는 신청의 수를 넘었다. 이 신청은 접수되지 않았다. "
        "이 실행에서는 다시 신청하지 않는다."
    ),
}
# 거부된 호출의 스팬에 있는 속성 전부와, 표준 logging이 기록마다 두는 항목.
BOUNDARY_SPAN = {
    "aiagenthub.call_id",
    "aiagenthub.run_id",
    "error.type",
    "gen_ai.agent.name",
    "gen_ai.operation.name",
    "gen_ai.tool.call.arguments",
    "gen_ai.tool.call.id",
    "gen_ai.tool.call.result",
    "gen_ai.tool.name",
    "session.id",
    "user.id",
}
LOG_FIELDS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


@pytest.mark.parametrize(
    ("text", "denial"),
    [
        ("policy_denied not_requester policy@abc123", "not_requester"),
        ("policy_denied over_limit policy@abc123", "over_limit"),
        ("policy_denied not_owner policy@abc123", "policy_denied"),
        ("policy_denied", "policy_denied"),
        (f"contract_violation {CLAUSE}", "contract_violation"),
        ("policy_unchecked timeout", "unchecked"),
        (f"contract_unchecked lookup_failed {CLAUSE}", "unchecked"),
        ("contract_unchecked record_failed", "unchecked"),
        ("control_denied identity", "not_allowed"),
        ("control_denied not_allowed", "not_allowed"),
        # 게이트웨이가 스스로 낸 글. 실행 하나의 신청이 상한을 넘었다.
        ("rate limit exceeded (retry after 3599s; limit 5, remaining 0)", "rate_limited"),
        # 낱말이 글의 어디에 있어도 찾는다.
        (f"mcp: mcpGuardrails rejected: contract_violation {CLAUSE}", "contract_violation"),
        ("앞의 글\n둘째 줄 policy_denied over_limit 뒤의 글", "over_limit"),
        # 처음 나오는 낱말로 가린다.
        ("policy_unchecked timeout; contract_violation x@y", "unchecked"),
    ],
)
async def test_boundary_denial_becomes_a_fixed_phrase(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    collector: Any,
    ask: Ask,
    text: str,
    denial: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """AC-M3-04, 21. 경계가 거부한 글은 고정 문구로 간다. 조항, 해시, 판은 모델에게 가지 않는다.

    거부의 이름(denial)은 이벤트에만 있다. 모델에게 간 글, 스팬, 로그는 M3와 같다(ADR-T128-05).
    """

    def denied() -> str:
        raise ToolError(text)  # MCP 서버가 isError로 돌려준다

    caplog.set_level(logging.INFO, logger="aiagenthub_harness")
    gateway.behavior[TRANSFER] = denied
    model.reply = script(response(TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "boundary_denied")
    assert result["denial"] == denial
    assert result["result"] == PHRASES[denial]
    assert tool_messages(model) == [result["result"]]
    [span] = [span for span in collector.spans() if span.name.startswith("execute_tool")]
    assert span.attributes["gen_ai.tool.call.result"] == result["result"]
    assert span.attributes["error.type"] == "boundary_denied"
    told = json.dumps([model.requests[-1], result["result"], span.attributes], ensure_ascii=False)
    for word in ("policy_", "contract_", "control_", "@", "0123abcd", "abc123", "finance-budget"):
        assert word not in told
    assert set(span.attributes) == BOUNDARY_SPAN
    [logged] = [r for r in caplog.records if r.message == "tool.boundary_denied"]
    assert set(logged.__dict__) - LOG_FIELDS == {"session_id", "run_id", "call_id"}
    logs = "\n".join(str(r.__dict__) for r in caplog.records if r.name.startswith("aiagenthub"))
    for shown in (told, logs):
        # 이벤트에 더한 항목의 이름도 값도 밖으로 나가지 않는다.
        assert "denial" not in shown and not re.search(rf"\b{denial}\b", shown)
    assert events[-1].data["text"] == DONE


async def test_unchecked_call_from_the_gateway_becomes_a_fixed_phrase(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """검사 서비스가 답하지 못하면 게이트웨이는 JSON-RPC 오류로 답한다. 같은 문구다."""
    gateway.rpc_error = "guardrail check failed"
    model.reply = script(response(TRANSFER, QUERY))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert {kind for _, kind in kinds(events)} == {"boundary_denied"}
    assert {data["denial"] for data in results(events)} == {"unchecked"}
    [told] = set(tool_messages(model))
    assert NOT_CHECKED in told and "말하지 않는다" in told and "guardrail" not in told


@pytest.mark.parametrize(
    "text",
    [
        "secret-detail",
        "policy_denied over_limit",
        "contract_violation x@y",
        "rate limit exceeded (retry after 3599s; limit 5, remaining 0)",
    ],
)
async def test_other_rpc_errors_are_not_denials(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask, text: str
) -> None:
    """JSON-RPC 오류에서는 guardrail check failed만 찾는다.

    다른 오류는 쓰기 호출이 닿은 뒤에 난 것일 수 있다. 표의 낱말이 있어도 접수되지 않았다고
    말하지 않고, 쓰기에는 "알 수 없다"를 준다. 오류의 글은 모델에게 가지 않는다.
    """
    gateway.rpc_error = text
    model.reply = script(response(QUERY), response(TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert kinds(events) == [(QUERY, "call_failed"), (TRANSFER, "call_failed")]
    assert not any("denial" in data for data in results(events))
    assert tool_messages(model) == [middleware.CALL_FAILED, writes.WRITE_UNKNOWN]


async def test_other_tool_errors_reach_the_model_as_they_are(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """표에 없는 isError의 글은 M1처럼 그대로 간다."""

    def failed() -> str:
        raise ToolError("그 부서의 예산이 없다")

    gateway.behavior[TRANSFER] = failed
    model.reply = script(response(TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    [result] = results(events)
    assert result["error_kind"] == "call_failed" and "그 부서의 예산이 없다" in result["result"]


@pytest.mark.parametrize("failure", ["timeout", "refused", "unreachable"])
@pytest.mark.parametrize("tool", [TRANSFER, QUERY])
async def test_a_write_cut_off_gets_its_own_phrase(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    tool: str,
) -> None:
    """쓰기 호출이 결과 없이 끝나면 반영됐는지 알 수 없다. 조회의 문구는 그대로다."""
    if failure == "timeout":
        monkeypatch.setenv("TOOL_TIMEOUT_SECONDS", "1")
        gateway.behavior[tool] = lambda: asyncio.sleep(5)
    elif failure == "refused":
        gateway.reject = 503
    else:
        monkeypatch.setenv("MCP_GATEWAY_URL", "http://127.0.0.1:1/mcp")
    model.reply = script(response(tool))
    async with asyncio.timeout(15):
        async with open_harness() as harness:
            events = await collect(harness, ask(agent=writer))
    assert kinds(events) == [(tool, "call_failed")]
    [told] = tool_messages(model)
    if tool == TRANSFER:
        assert told == writes.WRITE_UNKNOWN
        for part in ("반영됐는지 알 수 없다", "다시 하지 않는다", "상태를 읽는 도구로 확인"):
            assert part in told
    else:
        assert told == middleware.CALL_FAILED
    # 하네스는 실패한 호출을 스스로 다시 보내지 않는다.
    assert gateway.count(tool) <= 1


async def test_a_write_whose_token_failed_was_not_sent(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    def broken() -> str:
        raise RuntimeError("secret-detail")

    model.reply = script(response(TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, replace(ask(agent=writer), tool_token=broken))
    assert kinds(events) == [(TRANSFER, "call_failed")]
    assert tool_messages(model) == [middleware.CALL_FAILED] and gateway.received == []


async def test_no_write_after_the_status_tool(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """상태 도구의 결과(거절 사유)를 받은 실행에서는 쓰기 호출을 보내지 않는다."""
    reason = "잔액이 모자라니 금액을 줄여 다시 신청하세요"
    gateway.behavior[STATUS_TOOL] = lambda: {
        "requests": [{"request_id": "TRQ-000001", "status": "rejected", "rejection_reason": reason}]
    }
    model.reply = script(response(STATUS_TOOL), response(TRANSFER, QUERY))
    async with open_harness() as harness:
        first = ask("전용 됐어?", agent=writer)
        events = await collect(harness, first)
        assert sorted(kinds(events), key=str) == sorted(
            [(STATUS_TOOL, None), (TRANSFER, "write_after_human_text"), (QUERY, None)], key=str
        )
        assert gateway.count(TRANSFER) == 0
        # 사유는 고치지 않고 모델에게 간다. 막은 호출에는 고정 문구다.
        told = tool_messages(model)
        assert reason in told[0] and writes.WRITE_AFTER_HUMAN_TEXT in told
        for part in ("접수된 것이 없다", "사용자가 다시 요청하면"):
            assert part in writes.WRITE_AFTER_HUMAN_TEXT
        logged = [r for r in caplog.records if r.message == "tool.write_after_human_text"]
        assert len(logged) == 1 and logged[0].levelname == "WARNING"

        # 사용자의 새 메시지가 오면 풀린다.
        model.reply = script(response(TRANSFER))
        events = await collect(harness, ask("금액을 줄여 다시 신청해 줘", after=first))
    assert kinds(events) == [(TRANSFER, None)] and gateway.count(TRANSFER) == 1


async def test_no_write_in_the_same_response_as_the_status_tool(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    model.reply = script(response(TRANSFER, STATUS_TOOL))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert [name for name, _ in gateway.received] == [STATUS_TOOL]
    assert (TRANSFER, "write_after_human_text") in kinds(events)


@pytest.mark.parametrize("blocked", ["too_many_calls", "call_failed", "isError"])
async def test_no_write_after_a_status_call_that_failed(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
    blocked: str,
) -> None:
    """상태 도구의 호출이 막히거나 실패해 오류 결과만 대화에 남아도 쓰기를 막는다."""
    first = response(STATUS_TOOL)
    if blocked == "too_many_calls":
        first = response(*[STATUS_TOOL] * 11)
    elif blocked == "call_failed":
        monkeypatch.setenv("TOOL_TIMEOUT_SECONDS", "1")
        gateway.behavior[STATUS_TOOL] = lambda: asyncio.sleep(5)
    else:

        def failed() -> str:
            raise ToolError("지금은 읽을 수 없다")

        gateway.behavior[STATUS_TOOL] = failed
    model.reply = script(first, response(TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert kinds(events)[-1] == (TRANSFER, "write_after_human_text")
    assert gateway.count(TRANSFER) == 0
    assert set(kinds(events)[:-1]) == {
        (STATUS_TOOL, "call_failed" if blocked == "isError" else blocked)
    }


async def test_a_resumed_run_does_not_lift_the_block(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """대화의 메시지로 본다. 재개한 실행(새 run_id)에서는 풀리지 않는다."""
    plan = script(response(STATUS_TOOL), response(TRANSFER))
    model.reply = lambda body: (503, {}) if len(model.requests) >= 2 else plan(body)
    request = ask(agent=writer)
    async with open_harness() as harness:
        with pytest.raises(HarnessError, match="model_unavailable"):
            await collect(harness, request)
        model.reply = plan
        resumed = ask(after=request)
        assert resumed.run_id != request.run_id
        events = await collect(harness, resumed)
    assert kinds(events) == [(TRANSFER, "write_after_human_text")]
    assert gateway.count(TRANSFER) == 0


async def test_the_human_text_tools_come_from_the_setting(
    env: dict,
    writer: str,
    model: Any,
    gateway: Any,
    ask: Ask,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_HUMAN_TEXT_TOOLS", f"list_expenses, {STATUS_TOOL}")
    model.reply = script(response("list_expenses"), response(TRANSFER))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert kinds(events)[-1] == (TRANSFER, "write_after_human_text")


async def test_queries_are_not_held_back_by_the_write_rules(
    env: dict, writer: str, model: Any, gateway: Any, ask: Ask
) -> None:
    """세 규칙은 쓰기 도구에만 건다. 상태를 읽은 뒤의 조회와 한 응답의 조회 여럿은 그대로 간다."""
    model.reply = script(response(STATUS_TOOL, STATUS_TOOL), response(QUERY, QUERY, STATUS_TOOL))
    async with open_harness() as harness:
        events = await collect(harness, ask(agent=writer))
    assert {kind for _, kind in kinds(events)} == {None} and len(gateway.received) == 5
