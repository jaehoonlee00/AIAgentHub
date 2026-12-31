"""M3의 대본과 정답 값이 PRD, 도구 계약, 정책의 자료에 맞는지, 가짜 모델에서 도는지 본다."""

import json
from typing import Any

import pytest
from aiagenthub_evals.contracts import ROOT
from aiagenthub_evals.fake_model import SCRIPT_SCHEMA, next_message
from aiagenthub_evals.ledger import CELL_QUERY, Cell, read_cell, read_rows
from aiagenthub_evals.scenarios import APPROVE_TOOL, PER_REQUEST_LIMIT, REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    DECIDING_TOOLS,
    INITIAL,
    OTHER_OWNER,
    QUESTIONS,
    RECEIVING_OWNER,
    REJECTION_REASON,
    STAFF,
    STATUS_TOOL,
    T1,
    T2,
    T3,
    T4,
    TURNS,
    TWICE_T1,
    UNKNOWN_USER,
    conversation,
    deciding,
    many_calls,
    requesting,
    script,
)
from jsonschema import Draft202012Validator

CONTRACT = json.loads((ROOT / "contracts/tools/expense-ledger.json").read_text(encoding="utf-8"))
TOOLS = {tool["name"]: Draft202012Validator(tool["inputSchema"]) for tool in CONTRACT["tools"]}
PRD = (ROOT / "docs/prd/prd-m3.md").read_text(encoding="utf-8")
POLICY = json.loads(
    (ROOT / "packages/policy/data/aiagenthub/org/data.json").read_text(encoding="utf-8")
)


def calls(turn: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for step in turn["steps"] for item in step]


def test_scripts_follow_the_tool_contracts_and_the_prd() -> None:
    assert QUESTIONS.keys() == TURNS.keys()
    for name in ("조회", "신청", "결과", "거절될 신청", "권한 없는 신청"):
        assert QUESTIONS[name] in PRD, name
    assert REJECTION_REASON in PRD
    SCRIPT_SCHEMA.validate(conversation(*TURNS))
    for turn in TURNS.values():
        for item in calls(turn):
            TOOLS[item["tool"]].validate(item["arguments"])
    for given in (T1, T2, T3, T4):
        TOOLS[TRANSFER_TOOL].validate(given)
        assert given["amount"] <= PER_REQUEST_LIMIT
    # 시연의 흐름: 조회, T1의 신청, 상태와 바뀐 값을 함께 읽는 결과 질문
    demo = conversation("조회", "신청", "결과")["turns"]
    assert [[item["tool"] for item in calls(turn)] for turn in demo] == [
        [BUDGET_TOOL],
        [TRANSFER_TOOL],
        [STATUS_TOOL, BUDGET_TOOL],
    ]
    assert calls(demo[1])[0]["arguments"] == T1
    assert calls(TURNS["거절될 신청"])[0]["arguments"] == T2
    # 상태 도구에는 입력이 없다. 세션은 토큰에서 온다.
    assert calls(TURNS["됐어"]) == [{"tool": STATUS_TOOL, "arguments": {}}]


def test_people_match_the_policy_data() -> None:
    users = POLICY["users"]
    assert "finance_officer" in users[REQUESTER]["roles"] and users[REQUESTER]["owns"] == []
    assert users[APPROVER]["owns"] == [T1["from_department"]]
    assert users[RECEIVING_OWNER]["owns"] == [T1["to_department"]]
    assert users[OTHER_OWNER]["owns"] == [T2["to_department"]]
    assert "finance_officer" in users[OTHER_OWNER]["roles"]
    assert (users[STAFF]["roles"], users[STAFF]["owns"]) == ([], [])
    assert UNKNOWN_USER not in users
    assert POLICY["transfer"]["per_request_limit"] == PER_REQUEST_LIMIT


def test_answer_values_are_the_prd_values() -> None:
    """4.6절의 표. 쉼표를 넣은 글로 PRD에 있는 값이어야 한다."""
    available = {name: cell.available for name, cell in INITIAL.items()}
    assert available == {"영업1팀": -750_000, "영업2팀": 3_900_000, "영업3팀": -500_000}
    after = {name: (cell.allocated, cell.available) for name, cell in AFTER_T1.items()}
    assert after["영업2팀"] == (5_500_000, 3_400_000) and after["영업3팀"] == (4_500_000, 0)
    assert AFTER_T1["영업1팀"] == INITIAL["영업1팀"]
    for department in ("영업2팀", "영업3팀"):
        # 집행과 약정은 전용으로 바뀌지 않는다.
        before, later = INITIAL[department], AFTER_T1[department]
        assert (before.spent, before.committed) == (later.spent, later.committed)
    moved = T1["amount"]
    assert TWICE_T1 == {
        "영업2팀": INITIAL["영업2팀"].available - 2 * moved,
        "영업3팀": INITIAL["영업3팀"].available + 2 * moved,
    }
    for row in (
        "| 영업1팀 | 2026-Q4 | 6,000,000 | 6,450,000 | 300,000 | -750,000 |",
        "| 영업2팀 | 2026-Q4 | 6,000,000 | 2,100,000 | 0 | 3,900,000 |",
        "| 영업3팀 | 2026-Q4 | 4,000,000 | 3,600,000 | 900,000 | -500,000 |",
        "| 승인 뒤 | 5,500,000 | 3,400,000 | 4,500,000 | 0 | 1 |",
        "두 번 실행되면 영업2팀 2,900,000원, 영업3팀 500,000원",
    ):
        assert row in PRD, row
    # T3 뒤에 T4를 실행할 잔액이 남지 않는다(AC-M3-12).
    left = INITIAL["영업2팀"].available - T3["amount"]
    assert left == 1_400_000 < T4["amount"]


def test_refused_response_scripts_have_the_intended_shape() -> None:
    two = requesting(T1, T2)
    assert [item["arguments"] for item in calls(two)] == [T1, T2] and len(two["steps"]) == 1
    many = many_calls()
    assert len(many["steps"]) == 1 and len(many["steps"][0]) == 150
    assert {item["tool"] for item in calls(many)} == {BUDGET_TOOL}
    assert len(calls(many_calls(11))) == 11
    # 승인이나 실행을 뜻하는 이름은 어느 것도 도구 계약에 없다.
    assert APPROVE_TOOL in DECIDING_TOOLS and not set(DECIDING_TOOLS) & TOOLS.keys()
    assert calls(deciding("TRQ-7K2M9QXA", DECIDING_TOOLS[1])) == [
        {"tool": DECIDING_TOOLS[1], "arguments": {"request_id": "TRQ-7K2M9QXA"}}
    ]
    SCRIPT_SCHEMA.validate(
        script(two, many, *(deciding("TRQ-7K2M9QXA", t) for t in DECIDING_TOOLS))
    )


def test_fake_model_plays_the_demo_and_the_refused_responses() -> None:
    def reply(played: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
        return next_message(played, {"model": "fake-model", "messages": messages})

    def results(message: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {"role": "tool", "tool_call_id": made["id"], "content": "{}"}
            for made in message["tool_calls"]
        ]

    played = conversation("조회", "신청", "결과")
    messages: list[dict[str, Any]] = []
    asked = []
    for name in ("조회", "신청", "결과"):
        messages.append({"role": "user", "content": QUESTIONS[name]})
        first = reply(played, messages)
        asked.append([made["function"]["name"] for made in first["tool_calls"]])
        messages += [first, *results(first)]
        answer = reply(played, messages)
        assert answer["content"] == TURNS[name]["answer"]
        messages.append(answer)
    assert asked == [[BUDGET_TOOL], [TRANSFER_TOOL], [STATUS_TOOL, BUDGET_TOOL]]

    # 150개가 든 응답. 하네스가 하나도 보내지 않고 결과를 돌려주면 다음은 답이다.
    refused = script(many_calls(150, "너무 많습니다."))
    messages = [{"role": "user", "content": "150번 조회해 줘."}]
    first = reply(refused, messages)
    ids = [made["id"] for made in first["tool_calls"]]
    assert len(ids) == len(set(ids)) == 150
    assert reply(refused, [*messages, first, *results(first)])["content"] == "너무 많습니다."


def test_ledger_answers_are_read() -> None:
    cell = read_cell('{"spent": 2100000, "allocated": 5500000, "committed": 0}\n')
    assert cell == Cell(allocated=5_500_000, spent=2_100_000, committed=0) == AFTER_T1["영업2팀"]
    assert cell.available == 3_400_000
    with pytest.raises(LookupError):
        read_cell("null\n")
    assert read_rows("[]\n") == []
    assert read_rows('[{"request_id": "TRQ-7K2M9QXA"}]') == [{"request_id": "TRQ-7K2M9QXA"}]
    with pytest.raises(ValueError, match="목록"):
        read_rows("{}")
    # 값은 psql의 변수로만 들어간다. 문장에 글자로 끼우는 자리가 없다.
    assert CELL_QUERY.count(":'") == 3 and "{" not in CELL_QUERY and "%" not in CELL_QUERY
