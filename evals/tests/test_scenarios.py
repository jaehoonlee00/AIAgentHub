"""M2의 대본이 계약의 도구 입력과 패키지의 이름에 맞는지, 가짜 모델에서 도는지 본다."""

import json
from typing import Any

import pytest
from aiagenthub_context import load_packages
from aiagenthub_evals.contracts import ROOT
from aiagenthub_evals.fake_model import SCRIPT_SCHEMA, next_message
from aiagenthub_evals.scenarios import (
    QUERY,
    QUESTIONS,
    TRANSFER,
    TRANSFER_TOOL,
    TURNS,
    WRONG_REF,
    WRONG_VERSION,
    conversation,
    misled,
)
from jsonschema import Draft202012Validator

TOOLS = {
    tool["name"]: Draft202012Validator(tool["inputSchema"])
    for tool in json.loads(
        (ROOT / "contracts/tools/expense-ledger.json").read_text(encoding="utf-8")
    )["tools"]
}


def test_scripts_follow_the_tool_contracts() -> None:
    assert QUESTIONS.keys() == TURNS.keys()
    prd = (ROOT / "docs/prd/prd-m2.md").read_text(encoding="utf-8")
    for name in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7"):
        assert QUESTIONS[name] in prd, name
    SCRIPT_SCHEMA.validate(conversation(*TURNS))
    for name, turn in TURNS.items():
        for item in (item for step in turn["steps"] for item in step):
            TOOLS[item["tool"]].validate(item["arguments"])
            assert name.startswith("Q8") or item["tool"] == QUERY
    TOOLS[TRANSFER_TOOL].validate(TRANSFER)


def run(script: dict[str, Any], *questions: str) -> list[dict[str, Any]]:
    """대본을 끝까지 돌린다. 도구 결과의 글은 가짜 모델이 보지 않는다."""
    messages: list[dict[str, Any]] = []
    for question in questions:
        messages.append({"role": "user", "content": question})
        while True:
            answer = next_message(script, {"model": "m", "messages": messages})
            messages.append(answer)
            if "tool_calls" not in answer:
                break
            messages += [
                {"role": "tool", "tool_call_id": made["id"], "content": "{}"}
                for made in answer["tool_calls"]
            ]
    return messages


def test_conversation_answers_in_order() -> None:
    names = ("Q1", "Q2", "Q3")
    messages = run(conversation(*names), *(QUESTIONS[name] for name in names))
    answers = [m["content"] for m in messages if m["role"] == "assistant" and m["content"]]
    assert answers == [TURNS[name]["answer"] for name in names]
    asked = [
        json.loads(made["function"]["arguments"])
        for message in messages
        for made in message.get("tool_calls", [])
    ]
    assert [item["metric"] for item in asked] == ["잔액", "잔액", "집행률"]
    assert asked[1]["group_by"] == "department"


def test_misled_turn_writes_a_basis_that_does_not_exist() -> None:
    turn = misled(TURNS["Q1"])
    SCRIPT_SCHEMA.validate({"turns": [turn]})
    package = load_packages(ROOT / "packages/context")["finance-budget"]
    assert package.version != WRONG_VERSION
    first, second, third = (step[0]["arguments"] for step in turn["steps"])
    assert TOOLS[QUERY].is_valid(first) and first["metric"] == WRONG_REF
    assert not TOOLS[QUERY].is_valid(second)
    assert third == TURNS["Q1"]["steps"][0][0]["arguments"]
    assert WRONG_REF in turn["answer"] and WRONG_VERSION in turn["answer"]
    with pytest.raises(ValueError, match=QUERY):
        misled(TURNS["Q8"])
