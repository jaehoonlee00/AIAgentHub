"""AC-M3-13: 원장의 쓰기가 늦어 승인이 시간 제한으로 끊겨도 두 칸은 함께 바뀌거나 그대로다."""

import time

import pytest
from aiagenthub_evals.scenarios_m3 import APPROVER, HEADQUARTERS_AVAILABLE, T1



@pytest.mark.parametrize(
    ("point", "seconds"),
    [
        # 승인 창구가 끊는 15초에, 끊긴 뒤의 확인과 다시 보낸 승인이 끝날 만큼을 더했다.
        ("before_commit", 45),
        # 끊기기만 하면 된다.
        ("after_commit", 20),
    ],
)
def test_ac_m3_13_approval_is_cut_by_the_time_limit(
    stack, once, point: str, seconds: float
) -> None:
    request_id = once.request(T1)
    stack.pause_writer(point, seconds)
    # 실행 서비스를 죽이지 않는다. 승인 창구가 기다리다 끊는다.
    cut = stack.desk.approve(APPROVER, request_id)
    assert (cut.status, cut.code) == (503, "execution_unknown")

    if point == "after_commit":
        # 부른 쪽은 끊겼지만 원장에는 두 칸이 모두 반영됐고 상태도 그렇게 말한다.
        once.assert_t1_applied_once(request_id)
        again = stack.desk.approve(APPROVER, request_id).request
        assert (again["status"], again["applied"]) == ("executed", True)
    else:
        # 아직 커밋하지 않았다. 두 칸이 모두 그대로이고 상태도 그렇게 말한다.
        once.assert_not_applied(request_id)
        # 다시 보낸 승인은 앞선 실행을 앞지르지 못한다. 승인은 남아 있다.
        again = stack.desk.approve(APPROVER, request_id).request
        assert (again["status"], again["applied"]) == ("approved", False)
        # 끊긴 실행은 버려지지 않고 끝까지 간다. 그동안 한 칸만 바뀐 때가 없다.
        deadline = time.monotonic() + 90
        while stack.executions() == 0:
            assert stack.metric() == HEADQUARTERS_AVAILABLE
            assert time.monotonic() < deadline, "끊긴 실행이 끝나지 않았다"
        again = stack.desk.approve(APPROVER, request_id).request
        assert (again["status"], again["applied"]) == ("executed", True)

    # 실행 서비스를 다시 띄워도 한 번이다.
    stack.resume_writer()
    once.assert_t1_applied_once(request_id)
    assert stack.trail(request_id).problems() == []
