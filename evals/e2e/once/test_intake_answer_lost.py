"""접수됐는데 하네스가 답을 받지 못한 때. T-083의 검토에서 넘어온 둘이다.

수용 기준에는 없다. 어느 쪽이든 신청은 하나이고 실행도 한 번이어야 한다.
"""

from aiagenthub_evals.scenarios import TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    APPROVER,
    INITIAL,
    QUESTIONS,
    T1,
    T3,
    requesting,
    script,
    status,
)

ASKED_STATUS = {"steps": [[status()]], "answer": "신청의 상태를 확인했습니다."}


def test_http_502_after_intake_leaves_one_request(stack, once, talk, intake_proxy) -> None:
    """게이트웨이와의 사이에서 502가 나도 신청은 하나다. 중간에서 다시 보내도 접수 키가 덮는다.

    중계 서버는 받은 신청을 두 번 보낸다. MCP 서버가 받은 수가 2이면 하네스의 MCP 클라이언트는
    502에서 다시 보내지 않은 것이다. 다시 보내게 바뀌면 이 수가 4가 된다.
    """
    stack.model.write_script(script(requesting(T1), ASKED_STATUS))
    intake_proxy("fail")
    talk.start(QUESTIONS["신청"])
    session = talk.completed()

    [row] = stack.transfer_requests()
    assert (row["session_id"], row["status"]) == (talk.session_id, "pending")
    assert stack.tool_calls()[TRANSFER_TOOL] == 2
    # 하네스는 접수를 모른다. 모델에게도 접수되지 않았다고 하지 않고 상태를 확인하라고 한다.
    assert session["submitted_requests"] == []
    [lost] = talk.results(TRANSFER_TOOL)
    assert lost["error_kind"] == "call_failed"
    # 두 번 보낸 것이 모두 경계를 지났고, 감사 기록 둘이 하네스가 아는 호출 하나로 이어진다.
    records = [r for r in stack.audit(talk.session_id, at_least=2) if r.tool == TRANSFER_TOOL]
    assert [(r.call_id, r.outcome) for r in records] == [(lost["call_id"], "success")] * 2
    assert {r.step_id for r in records} == {row["step_id"]}
    [told] = talk.told_model()
    assert "반영됐는지 알 수 없다" in told and "접수되지 않았다" not in told

    # 같은 세션에서 물으면 접수된 신청이 보인다.
    talk.ask(QUESTIONS["됐어"])
    [stated] = talk.stated()
    assert (stated["request_id"], stated["status"]) == (row["request_id"], "pending")
    assert stack.executions() == 0 and once.cells() == INITIAL

    approved = stack.desk.approve(APPROVER, row["request_id"]).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert len(stack.transfer_requests()) == 1
    once.assert_t1_applied_once(row["request_id"])


def test_resumed_call_is_refused_when_balance_shrank_meanwhile(
    stack, once, talk, intake_proxy
) -> None:
    """알려진 한계: 접수된 신청인데 재개한 모델은 "접수되지 않았다"를 받는다.

    접수된 뒤 체크포인트 앞에서 하네스가 죽고, 그사이 그 신청이 승인되고 실행되어 보내는 칸의
    잔액이 신청액보다 작아지면, 재개가 다시 보낸 호출은 접수 도구에 닿기 전에 행동 계약에서
    거부된다. 접수 키를 보는 것은 접수 도구라서 앞서 접수된 신청이라는 것을 알려 주지 못한다.
    신청과 실행은 하나로 맞다. 틀린 것은 모델이 받는 글뿐이고, 상태를 물으면 바로잡힌다.
    """
    stack.model.write_script(script(requesting(T3), ASKED_STATUS))
    intake_proxy("hold")
    talk.start("영업2팀 같은 비목에서 2,500,000원을 전용 신청해 줘.")
    accepted = stack.wait_for_event(
        "expense-ledger", "transfer.accepted", session_id=talk.session_id
    )
    request_id = accepted["request_id"]

    def while_dead() -> None:
        approved = stack.desk.approve(APPROVER, request_id).request
        assert (approved["status"], approved["applied"]) == ("executed", True)
        assert stack.cell("영업2팀").available == 1_400_000 < T3["amount"]

    session = talk.kill_and_resume(while_dead)

    # 신청은 하나이고 실행도 한 번이다. 다시 보낸 호출은 MCP 서버에 닿지 않았다.
    [row] = stack.transfer_requests()
    assert (row["request_id"], row["status"], row["applied"]) == (request_id, "executed", True)
    assert stack.executions() == 1
    available = {name: cell.available for name, cell in once.cells().items()}
    assert available == {"영업1팀": -750_000, "영업2팀": 1_400_000, "영업3팀": 2_000_000}
    assert stack.tool_calls()[TRANSFER_TOOL] == 1
    again = [r for r in stack.audit(talk.session_id, at_least=2) if r.tool == TRANSFER_TOOL][-1]
    assert again.run_id == session["runs"][1]["run_id"]
    assert again.step_id == row["step_id"] and not again.allowed
    assert again.refusal is not None

    # 알려진 한계
    [refused] = talk.results(TRANSFER_TOOL)
    assert refused["error_kind"] == "boundary_denied"
    [told] = talk.told_model()
    assert "업무 규칙에 맞지 않아" in told and "접수되지 않았다" in told
    assert session["submitted_requests"] == []

    # 같은 세션에서 물으면 실행된 신청이 보인다.
    talk.ask(QUESTIONS["됐어"])
    [stated] = talk.stated()
    assert (stated["request_id"], stated["status"], stated["applied"]) == (
        request_id,
        "executed",
        True,
    )
