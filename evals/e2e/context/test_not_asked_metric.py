"""사용자가 묻지 않은 지표의 조회는 게이트웨이에 닿지 않는다(ADR-T066-01).

가짜 모델이 정의에 없는 말을 다른 지표로 바꿔 조회한다. 진짜 게이트웨이와 원장을 붙여,
막힌 호출이 감사 기록과 MCP 서버에 없는지 본다. 실제 모델로 재는 것은 T-068이다.
"""

from typing import Any

import pytest
from aiagenthub_evals.prompts import system_text
from aiagenthub_evals.scenarios import QUERY, QUESTIONS, TURNS, query

BLOCKED = "not_asked"


def said(request: dict[str, Any]) -> list[dict[str, Any]]:
    """모델이 받은 요청의 메시지."""
    return request["body"]["messages"]


def completed(asked: Any) -> list[dict[str, Any]]:
    return [e["data"] for e in asked.events if e["type"] == "tool.completed"]


@pytest.mark.parametrize("substitute", ["잔액", "가용 잔액", "집행률"])
def test_a_substituted_metric_does_not_reach_the_gateway(stack, ask, substitute: str) -> None:
    turn = {"steps": [[query(substitute)]], "answer": "불용액은 정의돼 있지 않습니다."}
    asked = ask("Q7", script={"turns": [turn]})

    [call] = completed(asked)
    assert (call["tool"], call["status"], call["error_kind"]) == (QUERY, "error", BLOCKED)
    assert asked.results == []  # 금액이 든 결과가 없다
    # 모델이 받은 것은 고정 문구다. 금액도 지표의 이름도 없다.
    [told] = [m["content"] for m in said(asked.requests[-1]) if m["role"] == "tool"]
    assert told == call["result"]
    assert "19,150,000" not in told and "19150000" not in told
    # 게이트웨이와 MCP 서버에는 호출이 없다.
    assert stack.audit(asked.session_id) == []
    assert stack.tool_calls() == {}
    # 대화의 조회 조건이 붙었다. 지표의 말이 없다는 줄이 있다.
    system = system_text(asked.requests[0])
    assert "## 이 대화의 조회 조건" in system
    assert "- 부서: 영업본부 (이번 질문)" in system and "정의된 지표의 말이 없다" in system


def test_the_users_own_word_reaches_the_ledger_and_is_undefined(stack, ask) -> None:
    asked = ask("Q7")
    [result] = asked.results
    assert result["status"] == "undefined"
    assert stack.tool_calls() == {QUERY: 1}


def test_a_follow_up_keeps_the_asked_metric_and_gets_the_scope(stack, ask) -> None:
    """앞 질문의 지표를 잇는 질문의 조회는 닿고, 앞 질문의 조건이 모델에게 간다."""
    follow_up = "영업2팀은?"
    script = {"turns": [TURNS["Q1"], {"steps": [[query("잔액", "영업2팀")]], "answer": "네."}]}
    asked = ask("Q1", follow_up, script=script)

    assert [call["status"] for call in completed(asked)] == ["ok", "ok"]
    assert stack.tool_calls() == {QUERY: 2}
    first, last = asked.requests[0], asked.requests[-1]
    assert "## 이 대화의 조회 조건" not in system_text(first)
    system = system_text(last)
    for line in (
        "- 부서: 영업2팀 (이번 질문)",
        "- 비목: 출장비 (앞 질문)",
        "- 연도: 2026 (앞 질문)",
        "- 기간: 하반기 (앞 질문)",
    ):
        assert line in system
    # 시스템 메시지에만 있다. 대화에는 사용자의 글 그대로다.
    users = [m["content"] for m in said(last) if m["role"] == "user"]
    assert users == [QUESTIONS["Q1"], follow_up]
