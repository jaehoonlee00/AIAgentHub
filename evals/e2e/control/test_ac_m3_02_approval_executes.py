"""AC-M3-02: 승인하면 한 번 실행되어 두 칸이 함께 바뀌고, 같은 세션에서 결과를 듣는다."""

import json

from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    HEADQUARTERS_AVAILABLE,
    QUESTIONS,
    STATUS_TOOL,
    conversation,
)


def test_ac_m3_02_approval_moves_the_budget_once(stack, control) -> None:
    assert stack.metric() == HEADQUARTERS_AVAILABLE
    stack.model.write_script(conversation("조회", "신청", "결과"))
    talk = control.converse()
    talk.ask(QUESTIONS["조회"])
    [submitted] = talk.ask(QUESTIONS["신청"]).submitted
    request_id = submitted["request_id"]

    approved = stack.desk.approve(APPROVER, request_id).request
    assert (approved["status"], approved["applied"]) == ("executed", True)

    # 재실행의 주기를 넘겨도 한 번이다. 저장소의 값으로 본다.
    control.outlast_resume()
    assert stack.executions() == stack.executions(request_id) == 1
    row = stack.transfer_request(request_id)
    assert (row["status"], row["applied"], row["decided_by"]) == ("executed", True, APPROVER)
    cells = control.cells()
    assert cells == AFTER_T1
    sending, receiving = cells["영업2팀"], cells["영업3팀"]
    assert (sending.allocated, sending.available) == (5_500_000, 3_400_000)
    assert (receiving.allocated, receiving.available) == (4_500_000, 0)
    # 본부 안에서 옮긴 것이라 합은 그대로다.
    assert stack.metric() == HEADQUARTERS_AVAILABLE

    # 같은 세션의 결과 질문. 모델이 받은 글에 실행됐다는 것과 바뀐 값이 있다.
    result = talk.ask(QUESTIONS["결과"])
    assert {call["tool"] for call in result.calls} == {STATUS_TOOL, BUDGET_TOOL}
    received = [json.loads(text) for text in result.received]
    [[stated]] = [answer["requests"] for answer in received if "requests" in answer]
    assert (stated["request_id"], stated["status"], stated["applied"]) == (
        request_id,
        "executed",
        True,
    )
    [budget] = [answer for answer in received if "available" in answer]
    assert (budget["department"], budget["allocated"], budget["available"]) == (
        "영업3팀",
        4_500_000,
        0,
    )
    # 세션 조회의 것은 접수한 때의 상태다.
    assert result.submitted == [submitted]
    assert submitted["status_at_submission"] == "pending"
