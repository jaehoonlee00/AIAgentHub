"""물은 지표를 주지 않는 도구의 호출은 게이트웨이에 닿지 않는다(ADR-T079-01).

"잔액"이 집행 잔액을 가리키게 바꾼 판에서 가짜 모델이 M1의 도구(`get_budget_status`)를 부른다.
이 도구는 가용 잔액만 주므로, 보내면 옛 뜻의 값으로 답하게 된다. 진짜 게이트웨이와 원장을 붙여
막힌 호출이 감사 기록과 MCP 서버에 없는지, 이어지는 시맨틱 조회가 바꾼 뜻의 값을 주는지 본다.

볼 경우의 목록은 docs/backlog/T-079-old-meaning-tool-after-alias-change-design.md의 "결과"에
있다. 도구 목록에 조회 도구가 없는 에이전트(12번)와 셈하다 난 예외는 하네스의 시험
(services/harness/tests/test_context.py)이 본다. 고정 문구를 실제 모델이 따르는지는 여기서 재지
못한다.
"""

from typing import Any

import pytest
from aiagenthub_evals.fake_model import call
from aiagenthub_evals.scenarios import QUERY, QUESTIONS, TURNS, query

STATUS = "get_budget_status"
BLOCKED = "not_provided"
SALES_1 = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
SALES_2 = {**SALES_1, "department": "영업2팀"}
SALES_3 = {"department": "영업3팀", "expense_item": "해외출장비", "quarter": "2026-Q4"}
RATE = "영업1팀 2026년 4분기 국내출장비 집행률은?"
NO_WORD = "영업1팀 2026년 4분기 국내출장비 예산 현황 알려 줘"
NOBODY = "영업9팀 2026년 4분기 국내출장비 잔액이 얼마야?"


def balance_means_execution(package: dict[str, Any]) -> None:
    package["terms"]["balance"]["metric"] = "execution_balance"


def turn(*steps: dict[str, Any]) -> dict[str, Any]:
    """도구를 하나씩 차례로 부르는 한 차례."""
    return {"steps": [[step] for step in steps], "answer": "확인했습니다."}


def completed(asked: Any) -> list[dict[str, Any]]:
    return [e["data"] for e in asked.events if e["type"] == "tool.completed"]


def kinds(asked: Any) -> list[tuple[str, str | None]]:
    return [(done["tool"], done.get("error_kind")) for done in completed(asked)]


def pairs_match(asked: Any) -> bool:
    """막은 호출도 tool.started와 tool.completed의 짝을 남긴다."""
    started = [e["data"]["call_id"] for e in asked.events if e["type"] == "tool.started"]
    return sorted(started) == sorted(done["call_id"] for done in completed(asked))


def told(asked: Any) -> list[str]:
    """마지막 모델 요청에 든 도구 결과의 글."""
    return [m["content"] for m in asked.requests[-1]["body"]["messages"] if m["role"] == "tool"]


def test_the_old_meaning_tool_is_not_sent_and_the_lookup_gives_the_new_value(stack, ask) -> None:
    """바꾼 판의 Q5. M1의 도구는 막히고, 사용자가 쓴 말로 한 조회가 집행 잔액을 준다."""
    stack.edit_package(balance_means_execution)
    script = {"turns": [turn(call(STATUS, SALES_3), query("잔액", "영업3팀", "해외출장비"))]}
    asked = ask("Q5", script=script)

    assert kinds(asked) == [(STATUS, BLOCKED), (QUERY, None)] and pairs_match(asked)
    refused, _ = completed(asked)
    assert refused["status"] == "error"
    # 모델이 받은 것은 고정 문구다. 옛 뜻의 금액도 도구와 지표의 이름도 없다.
    fixed, looked_up = told(asked)
    assert fixed == refused["result"]
    for word in ("300,000", "300000", "400,000", "400000", STATUS, QUERY, "잔액", "available"):
        assert word not in fixed, word
    assert "2100000" in looked_up
    # 이어지는 조회는 바꾼 뜻으로 풀린다.
    [result] = asked.results
    assert (result["value"], result["metric"]["ref"]) == (2_100_000, "metric.execution_balance")
    # 게이트웨이의 감사 기록과 MCP 서버에는 조회 하나뿐이다.
    assert [record.tool for record in stack.audit(asked.session_id, at_least=1)] == [QUERY]
    assert stack.tool_calls() == {QUERY: 1}
    # 막은 호출도 스팬을 남긴다.
    spans = stack.otlp.spans(asked.session_id)
    [blocked_span] = [s for s in spans if s["attributes"].get("error.type") == BLOCKED]
    assert blocked_span["attributes"]["gen_ai.tool.name"] == STATUS
    assert blocked_span["attributes"]["gen_ai.tool.call.result"] == fixed


def test_the_follow_up_of_the_m1_conversation_is_looked_up_in_the_changed_version(
    stack, ask
) -> None:
    """바꾼 판의 Q8과 Q8-2. Q8의 도구 셋은 보내고, Q8-2의 M1 도구는 막힌다."""
    stack.edit_package(balance_means_execution)
    follow_up = turn(call(STATUS, SALES_2), query("잔액", "영업2팀", "국내출장비", "Q4"))
    asked = ask("Q8", "Q8-2", script={"turns": [TURNS["Q8"], follow_up]})

    assert kinds(asked) == [
        (STATUS, None),
        ("list_expenses", None),
        ("check_expense_policy", None),
        (STATUS, BLOCKED),
        (QUERY, None),
    ]
    assert pairs_match(asked)
    result = asked.results[-1]
    assert (result["value"], result["metric"]["ref"]) == (3_900_000, "metric.execution_balance")
    assert stack.tool_calls() == {
        STATUS: 1,
        "list_expenses": 1,
        "check_expense_policy": 1,
        QUERY: 1,
    }
    assert len(stack.audit(asked.session_id, at_least=4)) == 4


@pytest.mark.parametrize(
    ("changed", "questions"),
    [
        (False, [RATE]),
        # 앞 질문의 지표가 남아 있으면 지표의 말이 없는 질문도 막힌다(ADR의 "받아들이는 것").
        (False, [RATE, "예산 현황 알려 줘"]),
        (False, ["영업1팀 2026년 4분기 국내출장비 초과액과 집행률은?"]),
        # "부족"은 "잔액"에 기댄다.
        (True, ["영업본부 2026년 4분기 국내출장비가 부족한 팀이 있어?"]),
    ],
)
def test_a_tool_that_lacks_an_asked_metric_does_not_reach_the_gateway(
    stack, ask, changed: bool, questions: list[str]
) -> None:
    if changed:
        stack.edit_package(balance_means_execution)
    *earlier, last = questions
    looked_up = [turn(query("집행률", "영업1팀", "국내출장비", "Q4")) for _ in earlier]
    asked = ask(*questions, script={"turns": [*looked_up, turn(call(STATUS, SALES_1))]})

    assert kinds(asked)[-1] == (STATUS, BLOCKED) and pairs_match(asked)
    assert told(asked)[-1] == completed(asked)[-1]["result"]
    assert STATUS not in stack.tool_calls()
    assert STATUS not in [record.tool for record in stack.audit(asked.session_id)]


@pytest.mark.parametrize(
    ("changed", "questions", "steps"),
    [
        # 첫 판의 Q8과 Q8-2. M1의 대화 그대로다.
        (False, ["Q8", "Q8-2"], None),
        # 바꾼 판의 Q8 첫 질문. "초과"가 기대는 지표는 M1의 도구가 모두 준다.
        (True, ["Q8"], None),
        # 없는 부서. 도구가 found: false로 답한다.
        (False, [NOBODY], [call(STATUS, {**SALES_1, "department": "영업9팀"})]),
        # 지표의 말이 한 번도 없는 세션은 M1처럼 답한다.
        (True, [NO_WORD], [call(STATUS, SALES_1)]),
        # 지표로 묶인 출력이 없는 도구는 물은 지표가 무엇이든 보낸다.
        (True, ["Q5"], [call("list_expenses", SALES_3), call("check_expense_policy", SALES_3)]),
        (False, [RATE], [call("list_expenses", SALES_1), call("check_expense_policy", SALES_1)]),
        # 조회 도구에는 이 규칙을 걸지 않는다.
        (True, ["Q5"], [query("잔액", "영업3팀", "해외출장비")]),
        (False, [RATE], [query("집행률", "영업1팀", "국내출장비", "Q4")]),
    ],
)
def test_calls_that_must_not_be_refused_reach_the_ledger(
    stack, ask, changed: bool, questions: list[str], steps: list[dict[str, Any]] | None
) -> None:
    if changed:
        stack.edit_package(balance_means_execution)
    script = {"turns": [turn(*steps)]} if steps else None
    asked = ask(*questions, script=script)

    done = completed(asked)
    assert done and [(d["status"], d.get("error_kind")) for d in done] == [("ok", None)] * len(done)
    assert stack.tool_calls().total() == len(done)
    assert len(stack.audit(asked.session_id, at_least=len(done))) == len(done)
    if questions == [NOBODY]:
        [result] = asked.results
        assert result["found"] is False


def test_the_lookup_of_a_metric_not_asked_is_still_refused(stack, ask) -> None:
    """ADR-T066-01의 규칙은 그대로다. 두 규칙의 실패 종류와 문구가 다르다."""
    stack.edit_package(balance_means_execution)
    script = {"turns": [turn(query("가용 잔액", "영업3팀", "해외출장비"), call(STATUS, SALES_3))]}
    asked = ask("Q5", script=script)

    assert kinds(asked) == [(QUERY, "not_asked"), (STATUS, BLOCKED)]
    not_asked, not_provided = (done["result"] for done in completed(asked))
    assert not_asked != not_provided
    assert stack.audit(asked.session_id) == [] and stack.tool_calls() == {}


def test_an_agent_without_context_still_gets_the_m1_tool(stack) -> None:
    """context가 없는 에이전트(expense-baseline)는 바꾼 판에서도 M1처럼 돈다."""
    stack.edit_package(balance_means_execution)
    stack.model.write_script({"turns": [turn(call(STATUS, SALES_3))]})
    api = stack.api()
    session_id = api.start(QUESTIONS["Q5"], "expense-baseline")
    assert api.wait(session_id)["status"] == "completed"
    done = [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]
    assert [(d["tool"], d["status"]) for d in done] == [(STATUS, "ok")]
    assert stack.tool_calls() == {STATUS: 1}
