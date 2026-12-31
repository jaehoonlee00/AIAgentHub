"""AC-M3-10: 전용 신청의 호출 앞뒤에서 하네스가 죽어도 재개가 새 신청을 만들지 않는다."""

import pytest
from aiagenthub_evals.scenarios import TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    APPROVER,
    BUDGET_TOOL,
    INITIAL,
    QUESTIONS,
    T1,
    budget,
    request,
    script,
)

LEDGER = "expense-ledger"


@pytest.mark.parametrize(
    ("moment", "sent"),
    [
        pytest.param("before_intake", 2, id="before-the-request-is-stored"),
        pytest.param("before_answer", 2, id="stored-but-answer-not-received"),
        pytest.param("after_call", 1, id="after-the-call"),
    ],
)
def test_ac_m3_10_resume_makes_no_new_request(
    stack, once, talk, intake_proxy, moment: str, sent: int
) -> None:
    """sent는 MCP 서버가 받은 전용 신청의 호출 수다. 끝난 호출은 재개가 다시 보내지 않는다."""
    # 신청한 뒤 조회를 하나 더 한다. "끝난 뒤"는 이 조회가 도는 동안이다.
    turn = {"steps": [[request(T1)], [budget("영업3팀")]], "answer": "접수됐습니다."}
    stack.model.write_script(script(turn))
    if moment == "before_answer":
        intake_proxy("hold")
        talk.start(QUESTIONS["신청"])
        stack.wait_for_event(LEDGER, "transfer.accepted", session_id=talk.session_id)
    else:
        delayed = TRANSFER_TOOL if moment == "before_intake" else BUDGET_TOOL
        stack.delay_tool(delayed, 45)
        talk.start(QUESTIONS["신청"])
        stack.wait_for_event(LEDGER, "tool.received", tool=delayed)

    # 뜻한 때에 죽였다.
    stored = 0 if moment == "before_intake" else 1
    ended = 1 if moment == "after_call" else 0

    def while_dead() -> None:
        assert len(stack.transfer_requests()) == stored
        if moment != "before_answer":
            stack.stop_delay()

    session = talk.kill_and_resume(while_dead)
    assert [run["status"] for run in session["runs"]] == ["interrupted", "completed"]
    runs = [run["run_id"] for run in session["runs"]]

    # 신청은 1건이다. 다시 보낸 호출은 같은 접수 키를 달고 있었다.
    [row] = stack.transfer_requests()
    request_id = row["request_id"]
    assert (row["session_id"], row["status"]) == (talk.session_id, "pending")
    assert row["run_id"] == runs[1 - stored]
    assert [s["request_id"] for s in session["submitted_requests"]] == [request_id]
    [result] = talk.results(TRANSFER_TOOL)
    assert result["status"] == "ok" and request_id in result["result"]
    assert stack.tool_calls()[TRANSFER_TOOL] == sent
    calls = [r for r in stack.audit(talk.session_id, at_least=sent) if r.tool == TRANSFER_TOOL]
    assert {call.step_id for call in calls} == {row["step_id"]}
    assert {call.run_id for call in calls} == set(runs[: 2 - ended])
    assert stack.executions() == 0 and once.cells() == INITIAL

    # 승인하면 한 번 실행된다.
    approved = stack.desk.approve(APPROVER, request_id).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert len(stack.transfer_requests()) == 1
    once.assert_t1_applied_once(request_id)
    assert stack.trail(request_id).problems() == []
