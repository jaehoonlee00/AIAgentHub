"""AC-M3-15: 기록을 남길 수 없으면 신청은 접수되지 않고 승인은 받아들여지지 않는다."""

import json

from aiagenthub_evals.fake_model import SALES_1
from aiagenthub_evals.scenarios import TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    INITIAL,
    QUESTIONS,
    RECEIVING_OWNER,
    T1,
    conversation,
)
from aiagenthub_evals.tokens import make_token


def test_ac_m3_15_unrecorded_request_is_not_accepted(stack, control) -> None:
    """(가) 검사 서비스의 판정 기록을 쓸 수 없으면 T1이 접수되지 않는다. 조회는 된다."""
    stack.model.write_script(conversation("조회", "신청", "신청"))
    talk = control.converse()
    stack.block_records("contract-check")

    [budget] = map(json.loads, talk.ask(QUESTIONS["조회"]).received)
    assert budget["available"] == -500_000

    refused = talk.ask(QUESTIONS["신청"])
    [data], [received] = refused.calls, refused.received
    assert (data["tool"], data.get("error_kind")) == (TRANSFER_TOOL, "boundary_denied")
    assert "확인할 수 없어 접수되지 않았다" in received
    assert refused.submitted == [] and stack.transfer_requests() == []
    assert control.received_transfers() == 0
    found = control.boundary(data["call_id"])
    assert found.refusal == ("contract_unchecked", "record_failed") and found.decision is None

    # 되돌리면 같은 신청이 접수된다. 막은 것은 기록이었다.
    stack.unblock_records("contract-check")
    [submitted] = talk.ask(QUESTIONS["신청"]).submitted
    assert stack.trail(submitted["request_id"]).problems() == []
    assert stack.executions() == 0 and control.cells() == INITIAL


def test_ac_m3_15_unrecorded_approval_executes_nothing(stack, control) -> None:
    """(나) 승인 창구의 기록을 쓸 수 없으면 원장도 신청도 그대로다. 되돌린 뒤의 승인만 실행된다."""
    request_id = control.submit(T1)
    stack.block_records("approvals")
    refused = stack.desk.approve(APPROVER, request_id)
    assert (refused.status, refused.code) == (503, "record_failed")
    unrejected = stack.desk.reject(APPROVER, request_id, "기록 없는 거절")
    assert (unrejected.status, unrejected.code) == (503, "record_failed")
    # 권한이 없는 사람에게도 판정을 알려 주지 않는다. 남지 않는 시도이기 때문이다.
    other = stack.desk.approve(RECEIVING_OWNER, request_id)
    assert (other.status, other.code, other.reason) == (503, "record_failed", None)
    # 기록하지 않는 조회는 그동안에도 된다.
    assert [r["request_id"] for r in stack.desk.list(APPROVER).requests] == [request_id]
    read = stack.call_tool(make_token(), BUDGET_TOOL, SALES_1)
    assert not read.is_error and read.content["available"] == -750_000

    control.outlast_resume()
    row = stack.transfer_request(request_id)
    assert (row["status"], row["decided_by"], row["applied"]) == ("pending", None, False)
    assert stack.executions() == 0 and control.cells() == INITIAL
    assert stack.approval_records() == []

    stack.unblock_records("approvals")
    assert stack.desk.approve(APPROVER, request_id).request["status"] == "executed"
    assert stack.executions() == stack.executions(request_id) == 1
    assert control.cells() == AFTER_T1

    # 기록이 빠진 데 없이 이어진다. 남지 않은 시도 셋은 어디에도 없다.
    trail = stack.trail(request_id)
    assert trail.problems() == []
    assert [(r.kind, r.user, r.status) for r in trail.approvals] == [
        ("attempt", APPROVER, None),
        ("result", APPROVER, "executed"),
    ]
    [decision] = trail.decisions
    assert decision.policy is not None and decision.policy.outcome == "allow"
    assert trail.request["available_at_intake"] == INITIAL["영업2팀"].available


def test_ac_m3_15_lookup_goes_on_without_the_gateway_record(
    stack, control, full_audit_disk
) -> None:
    """게이트웨이의 감사 기록을 쓰지 못해도 조회 도구는 된다(M1과 같다)."""
    for _ in range(3):
        read = stack.call_tool(make_token(), BUDGET_TOOL, SALES_1)
        assert not read.is_error and read.content["available"] == -750_000
    assert stack.tool_calls() == {BUDGET_TOOL: 3}
    # 기록을 정말 쓰지 못했다. tee가 표준 오류에 남긴다.
    assert "No space left on device" in stack.logs("gateway")
