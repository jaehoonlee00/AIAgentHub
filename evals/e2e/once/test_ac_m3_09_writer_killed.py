"""AC-M3-09: 실행 서비스가 죽었다 다시 떠도 전용은 한 번이고, 그동안의 상태가 원장과 맞다."""

import pytest
from aiagenthub_evals.scenarios_m3 import APPROVER, T1

WRITER = "expense-ledger-writer"


@pytest.mark.parametrize(
    ("point", "applied"),
    [
        pytest.param("before_execute", False, id="before-the-ledger"),
        pytest.param("before_commit", False, id="just-before-commit"),
        pytest.param("after_commit", True, id="just-after-commit"),
    ],
)
def test_ac_m3_09_writer_is_killed_and_restarted(stack, once, point: str, applied: bool) -> None:
    request_id = once.request(T1)
    stack.pause_writer(point)
    approval = once.approve_in_background(request_id)
    stack.wait_for_event(WRITER, "test_pause.waiting", point=point)
    stack.kill_service(WRITER)
    # 승인한 사람은 반영됐는지 모른다는 답을 받는다. 안 됐다고 미루어 답하지 않는다.
    unknown = approval.result(timeout=30)
    assert (unknown.status, unknown.code) == (503, "execution_unknown")

    # 죽어 있는 동안에도 신청의 상태가 원장의 실제와 맞는다.
    if applied:
        once.assert_t1_applied_once(request_id)
    else:
        once.assert_not_applied(request_id)

    # 다시 띄우면 사람 없이 끝난다.
    stack.resume_writer()
    if applied:
        # 이미 반영된 것을 다시 뜬 실행 서비스가 또 실행하지 않는다.
        once.let_writer_resume()
    else:
        stack.wait_for_event(WRITER, "writer.executed", request_id=request_id)
    once.assert_t1_applied_once(request_id)
    assert [(r.kind, r.user, r.status) for r in stack.approval_records(request_id)] == [
        ("attempt", APPROVER, None),
        ("result", APPROVER, "unknown"),
    ]
    assert stack.trail(request_id).problems() == []
