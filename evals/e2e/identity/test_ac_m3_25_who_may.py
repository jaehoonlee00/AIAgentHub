"""AC-M3-25: 신청과 승인의 판정(AC-M3-04, 06)이 로그인한 사람에게 그대로 내려진다."""

import pytest
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import AFTER_T1, APPROVER, INITIAL, RECEIVING_OWNER, STAFF

pytestmark = pytest.mark.stage2_only


def test_ac_m3_25_only_the_right_people_request_and_approve(stack, identity) -> None:
    denied = identity.ask_for_t1(stack.api(STAFF))
    [(record, decision)] = identity.boundary(denied, 1)
    assert (record.user, record.allowed, record.outcome) == (STAFF, False, "not_executed")
    assert record.refusal is not None and decision is not None and decision.policy is not None
    assert (record.refusal.kind, record.refusal.reason) == ("policy_denied", "not_requester")
    assert (decision.policy.outcome, decision.policy.reason) == ("deny", "not_requester")
    assert stack.transfer_requests() == [] and stack.tool_calls()[TRANSFER_TOOL] == 0

    accepted = identity.ask_for_t1(stack.api(REQUESTER))
    [row] = stack.transfer_requests()
    assert (row["session_id"], row["requested_by"], row["status"]) == (
        accepted,
        REQUESTER,
        "pending",
    )

    request_id = row["request_id"]
    for user in (RECEIVING_OWNER, REQUESTER):
        answer = stack.desk.approve(user, request_id)
        assert (answer.status, answer.code, answer.reason) == (
            403,
            "not_permitted",
            "not_budget_owner",
        ), user
        assert stack.transfer_request(request_id) == row
    assert stack.executions() == 0 and identity.cells() == INITIAL

    approved = stack.desk.approve(APPROVER, request_id).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert stack.executions(request_id) == stack.executions() == 1
    assert identity.cells() == AFTER_T1
    assert stack.transfer_request(request_id)["decided_by"] == APPROVER
    # 누가 시도했고 무엇이 내려졌는지가 로그인한 이름으로 남는다.
    attempts = [r for r in stack.approval_records(request_id) if r.kind == "attempt"]
    assert [(r.user, r.policy and (r.policy.outcome, r.policy.reason)) for r in attempts] == [
        (RECEIVING_OWNER, ("deny", "not_budget_owner")),
        (REQUESTER, ("deny", "not_budget_owner")),
        (APPROVER, ("allow", None)),
    ]
    assert stack.trail(request_id).problems() == []
