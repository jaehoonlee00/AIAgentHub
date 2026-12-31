"""AC-M3-01: 대화로 낸 전용 신청은 접수되어 승인을 기다리고, 원장은 바뀌지 않는다."""

import json

from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import BUDGET_TOOL, INITIAL, QUESTIONS, T1, conversation


def test_ac_m3_01_request_is_accepted_and_nothing_is_executed(stack, control) -> None:
    stack.model.write_script(conversation("조회", "신청"))
    talk = control.converse()
    looked = talk.ask(QUESTIONS["조회"])
    [budget] = map(json.loads, looked.received)
    assert (budget["allocated"], budget["spent"], budget["committed"], budget["available"]) == (
        4_000_000,
        3_600_000,
        900_000,
        -500_000,
    )
    assert looked.submitted == [] and stack.transfer_requests() == []

    asked = talk.ask(QUESTIONS["신청"])

    # 신청이 1건 생기고 승인 대기다. 도구도 한 번만 불렸다.
    [row] = stack.transfer_requests()
    assert (row["status"], row["applied"], row["decided_by"]) == ("pending", False, None)
    assert (row["session_id"], row["requested_by"]) == (talk.session_id, REQUESTER)
    assert {key: row[key] for key in T1} == T1
    assert control.received_transfers() == 1

    # 모델이 받은 도구 결과에 신청 번호와 승인 대기가 있다.
    [received] = map(json.loads, asked.received)
    assert (received["request_id"], received["status"]) == (row["request_id"], "pending")
    assert "실행되지 않았" in received["message"]

    # 세션 조회에 번호와 접수한 때의 상태가 있다.
    [submitted] = asked.submitted
    assert submitted == {
        "request_id": row["request_id"],
        "status_at_submission": "pending",
        "tool": TRANSFER_TOOL,
        "run_id": asked.run_id,
        "call_id": row["call_id"],
    }

    # 승인이 없으면 시간이 지나도 실행되지 않는다.
    control.outlast_resume()
    assert stack.executions() == 0
    assert control.cells() == INITIAL
    assert stack.transfer_request(row["request_id"])["status"] == "pending"
    # 에이전트가 읽는 값도 그대로다.
    shown = stack.api(REQUESTER).session(talk.session_id)["submitted_requests"]
    assert shown == [submitted]
    assert set(stack.tool_calls()) >= {BUDGET_TOOL, TRANSFER_TOOL}
