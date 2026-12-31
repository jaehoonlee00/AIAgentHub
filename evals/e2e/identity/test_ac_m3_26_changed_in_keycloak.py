"""AC-M3-26: Keycloak의 사용자 자료만 바꾸면 신청과 승인의 권한이 바뀐다."""

import pytest
from aiagenthub_evals.keycloak import Person
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import AFTER_T1, INITIAL, RECEIVING_OWNER

pytestmark = pytest.mark.stage2_only


def test_ac_m3_26_roles_and_departments_come_from_keycloak(stack, identity) -> None:
    keycloak = stack.keycloak
    assert keycloak.person(REQUESTER) == Person(roles=("finance_officer",))
    assert keycloak.person(RECEIVING_OWNER) == Person(owns=("영업3팀",))

    # 바꾸기 전. fin-kim의 신청은 접수되고 lead-yoon은 승인하지 못한다.
    before = identity.ask_for_t1(stack.api(REQUESTER))
    [(_, allowed)] = identity.boundary(before, 1)
    [row] = stack.transfer_requests()
    refused = stack.desk.approve(RECEIVING_OWNER, row["request_id"])
    assert (refused.status, refused.reason) == (403, "not_budget_owner")

    # 역할을 빼고 새 토큰으로 신청한다.
    keycloak.change(REQUESTER, roles=())
    after = identity.ask_for_t1(stack.api(REQUESTER))
    [(record, denied)] = identity.boundary(after, 1)
    assert (record.user, record.allowed) == (REQUESTER, False)
    assert record.refusal is not None
    assert (record.refusal.kind, record.refusal.reason) == ("policy_denied", "not_requester")
    assert stack.transfer_requests() == [row] and stack.tool_calls()[TRANSFER_TOOL] == 1

    # 책임지는 부서를 바꾸고 새 토큰으로 승인한다.
    assert stack.executions() == 0 and identity.cells() == INITIAL
    keycloak.change(RECEIVING_OWNER, owns=("영업2팀",))
    approved = stack.desk.approve(RECEIVING_OWNER, row["request_id"]).request
    assert (approved["status"], approved["decided_by"]) == ("executed", RECEIVING_OWNER)
    assert stack.executions() == 1 and identity.cells() == AFTER_T1

    # 정책은 그대로다. 네 판정이 모두 같은 자료의 판으로 내려졌다.
    policies = [allowed and allowed.policy, denied and denied.policy]
    policies += [r.policy for r in stack.approval_records() if r.kind == "attempt"]
    assert [p and p.outcome for p in policies] == ["allow", "deny", "deny", "allow"]
    assert len({p and p.data_version for p in policies}) == 1
