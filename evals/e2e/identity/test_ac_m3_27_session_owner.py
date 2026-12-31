"""AC-M3-27: 세션은 만든 사람만 이어 간다. 운영자는 조회하고 재개하되 묻지 못한다.

운영자가 재개한 실행은 만든 사람의 이름으로 조회만 잇고 전용 신청은 거부된다(ADR-0017).
"""

import pytest
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import APPROVER, BUDGET_TOOL, INITIAL, OTHER_OWNER

pytestmark = pytest.mark.stage2_only

OPERATOR = "ops-han"
FOLLOW_UP = "이어서 다시 신청해 줘."
NOT_FOUND = (404, "session_not_found")


def test_ac_m3_27_only_the_owner_continues_a_session(stack, identity, refused) -> None:
    session_id = identity.interrupted()
    owner, operator = stack.api(REQUESTER), stack.api(OPERATOR)
    stopped = owner.session(session_id)

    # lead-choi도 재무 담당자다. 역할이 있어도 남의 세션은 없는 세션과 같다.
    stranger = stack.api(OTHER_OWNER)
    assert refused(lambda: stranger.send(session_id, FOLLOW_UP)) == NOT_FOUND
    assert refused(lambda: stranger.session(session_id)) == NOT_FOUND
    assert refused(lambda: list(stranger.events(session_id))) == NOT_FOUND
    assert refused(lambda: stranger.resume(session_id)) == NOT_FOUND
    assert owner.session(session_id) == stopped

    # 운영자는 조회와 재개만 한다.
    assert operator.session(session_id) == stopped
    assert refused(lambda: operator.send(session_id, FOLLOW_UP)) == (403, "not_session_owner")
    assert owner.session(session_id) == stopped
    run_id = operator.resume(session_id)
    session = operator.wait(session_id)
    assert session["status"] == "completed"
    [first, resumed] = session["runs"]
    assert (first["subject"], first["requested_by"]) == (REQUESTER, REQUESTER)
    assert (resumed["run_id"], resumed["resumes_run_id"]) == (run_id, first["run_id"])
    assert (resumed["subject"], resumed["requested_by"]) == (REQUESTER, OPERATOR)
    assert [e for e in operator.events(session_id) if e["run_id"] == run_id]

    # 재개된 실행의 호출은 fin-kim의 신원으로 나간다. 조회는 되고 신청은 정책이 거부한다.
    found = [pair for pair in identity.boundary(session_id, 3) if pair[0].run_id == run_id]
    assert {(record.user, record.agent) for record, _ in found} == {(REQUESTER, "expense-agent")}
    [(looked, _), (asked, decision)] = found
    assert (looked.tool, looked.allowed, looked.outcome) == (BUDGET_TOOL, True, "success")
    assert (asked.tool, asked.allowed, asked.outcome) == (TRANSFER_TOOL, False, "not_executed")
    assert asked.refusal is not None and decision is not None
    assert (asked.refusal.kind, asked.refusal.reason) == ("policy_denied", "not_requester")
    assert (decision.outcome, decision.user) == ("denied", REQUESTER)
    assert stack.transfer_requests() == [] and stack.tool_calls()[TRANSFER_TOOL] == 0

    # 만든 사람이 다시 요청하면 접수된다. 거부가 세션에 남아 있지 않다. 끝난 세션도 남에게는 없다.
    owner.send(session_id, FOLLOW_UP)
    assert owner.wait(session_id)["status"] == "completed"
    [row] = stack.transfer_requests(session_id)
    assert (row["requested_by"], row["status"]) == (REQUESTER, "pending")
    assert refused(lambda: stranger.send(session_id, FOLLOW_UP)) == NOT_FOUND
    assert refused(lambda: operator.send(session_id, FOLLOW_UP)) == (403, "not_session_owner")
    assert len(owner.session(session_id)["runs"]) == 3


def test_policy_data_of_the_other_mode_closes_everything(stack, identity) -> None:
    """로그인 신원에 단계 1의 자료(packages/policy/data)가 붙으면 신청과 승인이 닫힌다(ADR-T120-01).

    그 자료에서는 fin-kim이 재무 담당자다. 판정을 그대로 쓰면 운영자가 재개한 실행의 신청이
    접수된다. 진입 API가 실은 빈 목록이 게이트웨이를 지나 검사 서비스에 닿아야 닫힌다.
    """
    waiting = identity.ask_for_t1(stack.api(REQUESTER))
    [row] = stack.transfer_requests(waiting)
    assert stack.policy_source() == "token"
    stack.use_policy_data("data")
    assert stack.policy_source() == "policy_data"

    session_id = identity.interrupted()
    operator = stack.api(OPERATOR)
    run_id = operator.resume(session_id)
    assert operator.wait(session_id)["status"] == "completed"
    found = [pair for pair in identity.boundary(session_id, 3) if pair[0].run_id == run_id]
    [(looked, _), (asked, decision)] = found
    assert (looked.tool, looked.outcome) == (BUDGET_TOOL, "success")
    assert (asked.tool, asked.allowed) == (TRANSFER_TOOL, False)
    assert asked.refusal is not None and decision is not None and decision.policy is not None
    assert (asked.refusal.kind, asked.refusal.reason) == ("policy_unchecked", "policy_invalid")
    assert (decision.policy.outcome, decision.policy.reason) == ("unchecked", "policy_invalid")

    # 역할이 있는 fin-kim의 신청과, 두 자료에서 모두 책임자인 lead-park의 목록과 승인도 닫힌다.
    direct = stack.request_transfer("expense-agent", REQUESTER)
    assert direct.is_error and "policy_unchecked policy_invalid" in direct.text
    for answer in (stack.desk.list(APPROVER), stack.desk.approve(APPROVER, row["request_id"])):
        assert (answer.status, answer.code) == (503, "policy_unavailable")
    assert stack.transfer_requests() == [row]
    assert stack.executions() == 0 and identity.cells() == INITIAL
