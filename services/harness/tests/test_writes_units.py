"""쓰기 도구의 규칙에서 외부 구성요소 없이 보는 것: 낱말 찾기, 응답 세기, 단계의 id, 설정."""

import json
import logging
import re
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_harness import writes
from aiagenthub_harness.settings import load_settings
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from mcp.types import Tool

ROOT = Path(__file__).resolve().parents[3]
AGENT_DEFS = Path(__file__).resolve().parent / "agent-defs"
VALID = {
    "DATABASE_URL": "postgresql://runtime:db-secret@db/app",
    "MODEL_BASE_URL": "http://model/v1",
    "MODEL_NAME": "m",
    "MODEL_API_KEY": "key-secret",
    "MCP_GATEWAY_URL": "http://gateway:9102/mcp",
    "AGENT_DEFS_DIR": str(AGENT_DEFS),
    "TOOL_CONTRACTS_DIR": str(ROOT / "contracts/tools"),
    "CONTEXT_PACKAGES_DIR": str(ROOT / "packages/context"),
}
STEP = "9d2b0fc3-590d-afe6-4593-fd6ce887c47c"
TRANSFER = "request_budget_transfer"
STATUS = "get_transfer_requests"
HUMAN_TEXT = frozenset({STATUS})


def tool(name: str, annotations: dict[str, Any] | None) -> Tool:
    spec = {"name": name, "inputSchema": {"type": "object"}, "annotations": annotations}
    return Tool.model_validate(spec)


TOOLS = {
    "get_budget_status": tool("get_budget_status", {"readOnlyHint": True}),
    TRANSFER: tool(TRANSFER, {"readOnlyHint": False}),
    STATUS: tool(STATUS, {"readOnlyHint": True}),
}


def asks(*names: str) -> AIMessage:
    calls = [{"name": name, "args": {}, "id": f"call_{i}"} for i, name in enumerate(names)]
    return AIMessage("", tool_calls=calls)


def result(name: str, status: str = "success") -> ToolMessage:
    return ToolMessage("결과", name=name, tool_call_id="call_0", status=status)


def test_defaults_and_limits_of_the_settings() -> None:
    settings = load_settings(VALID)
    assert settings.max_tool_calls_per_response == 10
    assert settings.human_text_tools == {STATUS}
    given = {"AGENT_MAX_TOOL_CALLS_PER_RESPONSE": "50", "AGENT_HUMAN_TEXT_TOOLS": " a ,b"}
    settings = load_settings({**VALID, **given})
    assert settings.max_tool_calls_per_response == 50
    assert settings.human_text_tools == {"a", "b"}
    # 수의 빈 값은 다른 수처럼 기본값이다(구성이 빈 글로 넘길 수 있다).
    assert load_settings({**VALID, "AGENT_MAX_TOOL_CALLS_PER_RESPONSE": ""}) == load_settings(VALID)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", "0"),
        ("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", "51"),
        ("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", "-1"),
        ("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", "wrong-secret"),
        # 사람이 쓴 글의 규칙을 끄는 길은 없다. 빈 값은 시작 실패다.
        ("AGENT_HUMAN_TEXT_TOOLS", ""),
        ("AGENT_HUMAN_TEXT_TOOLS", " "),
        ("AGENT_HUMAN_TEXT_TOOLS", ","),
        ("AGENT_HUMAN_TEXT_TOOLS", "get_transfer_requests,"),
        ("AGENT_HUMAN_TEXT_TOOLS", "a,,b"),
    ],
)
def test_wrong_settings_do_not_start(
    name: str, value: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR), pytest.raises(ValueError, match=name) as caught:
        load_settings({**VALID, name: value})
    assert "wrong-secret" not in str(caught.value)
    assert [(r.message, r.__dict__["variable"]) for r in caplog.records] == [
        ("config.invalid", name)
    ]


def test_a_name_missing_from_the_tools_still_starts() -> None:
    """목록의 이름이 도구 계약에 있는지는 여기서 견주지 않는다(T-096이 make check에 둔다)."""
    settings = load_settings({**VALID, "AGENT_HUMAN_TEXT_TOOLS": "no_such_tool"})
    assert settings.human_text_tools == {"no_such_tool"}


@pytest.mark.parametrize(
    ("annotations", "expected"),
    [
        ({"readOnlyHint": True}, False),
        ({"readOnlyHint": False}, True),
        ({"readOnlyHint": None}, True),
        ({"idempotentHint": True}, True),
        ({}, True),
        (None, True),
    ],
)
def test_a_tool_is_a_write_unless_marked_read_only(
    annotations: dict[str, Any] | None, expected: bool
) -> None:
    assert writes.is_write(tool("이름은_보지_않는다", annotations)) is expected


def test_the_write_tools_of_the_contract() -> None:
    """도구 계약에서 쓰기 도구로 읽히는 것은 전용 신청 하나다."""
    path = ROOT / "contracts/tools/expense-ledger.json"
    tools = [Tool.model_validate(t) for t in json.loads(path.read_text("utf-8"))["tools"]]
    assert [t.name for t in tools if writes.is_write(t)] == [TRANSFER]


def test_the_response_is_the_last_model_message() -> None:
    messages = [
        HumanMessage("질문"),
        asks("get_budget_status"),
        result("get_budget_status"),
        asks(TRANSFER, "get_budget_status", TRANSFER, "no_such_tool"),
        result(TRANSFER),  # 같은 응답의 다른 호출이 먼저 끝나 있을 수 있다
    ]
    names = writes.response_calls(messages)
    assert names == [TRANSFER, "get_budget_status", TRANSFER, "no_such_tool"]
    # 쓰기 호출은 에이전트의 도구 목록에 있는 것만 센다.
    assert writes.write_calls(names, TOOLS) == 2
    assert writes.write_calls(names, {"get_budget_status": TOOLS["get_budget_status"]}) == 0
    with pytest.raises(LookupError):
        writes.response_calls([HumanMessage("질문")])


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        ([HumanMessage("질문"), asks(TRANSFER)], False),
        ([HumanMessage("질문"), asks(STATUS), result(STATUS), asks(TRANSFER)], True),
        # 같은 응답에 함께 있다.
        ([HumanMessage("질문"), asks(TRANSFER, STATUS)], True),
        # 오류로 끝난 결과도, 결과가 아직 없는 호출도 센다.
        ([HumanMessage("질문"), asks(STATUS), result(STATUS, "error"), asks(TRANSFER)], True),
        # 사용자의 새 메시지가 오면 풀린다.
        (
            [HumanMessage("질문"), asks(STATUS), result(STATUS), AIMessage("답")]
            + [HumanMessage("다시 신청해 줘"), asks(TRANSFER)],
            False,
        ),
        # 다른 조회 도구는 세지 않는다.
        ([HumanMessage("질문"), asks("get_budget_status"), result("get_budget_status")], False),
        # 사용자의 메시지를 읽지 못하면 대화 전체를 본다.
        ([asks(STATUS), result(STATUS), asks(TRANSFER)], True),
        ([result(STATUS)], True),
        ([], False),
    ],
)
def test_human_text_since_the_last_user_message(messages: list[Any], expected: bool) -> None:
    assert writes.human_text_given(messages, HUMAN_TEXT) is expected


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"configurable": {"checkpoint_ns": f"tools:{STEP}"}}, STEP),
        ({"configurable": {"checkpoint_ns": f"parent:1|tools:{STEP}"}}, STEP),
        ({"configurable": {"checkpoint_ns": f"model:{STEP}"}}, None),
        ({"configurable": {"checkpoint_ns": f"tools:{STEP.upper()}"}}, None),
        ({"configurable": {"checkpoint_ns": f"tools:{STEP}\n"}}, None),
        ({"configurable": {"checkpoint_ns": "tools:1"}}, None),
        ({"configurable": {"checkpoint_ns": ""}}, None),
        ({"configurable": {"checkpoint_ns": None}}, None),
        ({"configurable": {}}, None),
        ({"configurable": None}, None),
        ({}, None),
    ],
)
def test_step_id_is_read_and_never_made_up(config: dict[str, Any], expected: str | None) -> None:
    assert writes.step_id(config) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "그 부서의 예산이 없다",
        "policy denied",
        "POLICY_DENIED",
        "contract violation",
        "guardrail check",
        "rate limit",
        "Rate limit exceeded",
    ],
)
def test_other_texts_are_not_boundary_denials(text: str) -> None:
    assert writes.boundary_phrase(text) is None
    assert writes.boundary_denial(text) is None


def test_the_reason_must_be_a_whole_word() -> None:
    general = writes.boundary_phrase("policy_denied")
    assert general is not None and "권한이 없어 거부됐다" in general
    assert writes.boundary_phrase("policy_denied over_limit_x") == general
    assert writes.boundary_phrase("policy_denied  over_limit") == general
    assert writes.boundary_phrase("policy_denied not_requester.") != general


def test_denial_names_match_the_contract() -> None:
    """낱말마다의 이름이 계약의 표와 같고, 이벤트의 스키마에 있는 값을 모두 쓴다."""
    readme = (ROOT / "contracts/harness/README.md").read_text("utf-8")
    table = readme.split("| 낱말 | `denial` |\n|---|---|\n")[1].split("\n\n")[0]
    agreed = {}
    for row in table.splitlines():
        words, name = row.strip("| ").split(" | ")
        agreed |= dict.fromkeys(re.findall(r"`([^`]+)`", words), name.strip("`"))
    assert {word: writes.boundary_denial(word) for word in agreed} == agreed
    event = json.loads((ROOT / "contracts/harness/event.schema.json").read_text("utf-8"))
    [completed] = [
        case["properties"]["data"]
        for case in event["oneOf"]
        if case["properties"]["type"].get("const") == "tool.completed"
    ]
    assert set(agreed.values()) == set(completed["properties"]["denial"]["enum"])
    # 사유는 낱말 전체가 맞을 때만 본다. 문구와 같은 줄을 고른다.
    assert writes.boundary_denial("policy_denied over_limit_x") == "policy_denied"
    assert writes.boundary_denial("policy_unchecked; contract_violation") == "unchecked"


def test_fixed_phrases_carry_no_values() -> None:
    """문구에 사용자, 부서, 금액, 조항의 값이 없다. 거부의 문구는 모두 접수되지 않았다고 말한다."""
    texts = [
        "policy_denied not_requester",
        "policy_denied over_limit",
        "policy_denied",
        "contract_violation",
        "policy_unchecked",
        "contract_unchecked",
        "guardrail check failed",
        "control_denied",
        "rate limit exceeded (retry after 3599s; limit 5, remaining 0)",
    ]
    phrases = [writes.boundary_phrase(text) for text in texts]
    assert all(phrase is not None and "접수되지 않았다" in phrase for phrase in phrases)
    assert len(set(phrases)) == 7
    # 게이트웨이가 적은 기다릴 시간과 상한은 문구에 없다. 다시 신청하라는 말로 읽힌다.
    limited = phrases[-1]
    assert limited is not None
    assert not any(word in limited for word in ("retry", "3599", "5", "remaining"))
    fixed = [
        *phrases,
        writes.ONE_WRITE_PER_RESPONSE,
        writes.WRITE_AFTER_HUMAN_TEXT,
        writes.WRITE_UNKNOWN,
    ]
    for phrase in fixed:
        assert phrase is not None and not any(c.isdigit() or c in "@{}_" for c in phrase)
