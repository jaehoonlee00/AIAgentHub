"""AC-M3-08: 같은 승인을 차례로, 또 동시에 두 번 보내도 전용은 한 번이다."""

from threading import Barrier

from aiagenthub_evals.logs import log_events
from aiagenthub_evals.scenarios_m3 import APPROVER, INITIAL, T1

WRITER = "expense-ledger-writer"


def assert_both_accepted_as_one(stack, request_id: str, answers: list) -> None:
    """두 승인 모두 실행된 신청을 받고, 신청 줄에 적힌 결정은 그 가운데 하나다."""
    decided = stack.transfer_request(request_id)["decision_id"]
    for answer in answers:
        assert (answer.request["status"], answer.request["applied"]) == ("executed", True)
        assert answer.request["decision_id"] == decided
    records = stack.approval_records(request_id)
    attempts = [record.decision_id for record in records if record.kind == "attempt"]
    assert len(set(attempts)) == len(attempts) == 2 and decided in attempts
    assert stack.trail(request_id).problems() == []


def test_ac_m3_08_same_approval_twice(stack, once) -> None:
    # 차례로 두 번
    first = once.request(T1)
    answers = [stack.desk.approve(APPROVER, first) for _ in range(2)]
    assert_both_accepted_as_one(stack, first, answers)
    once.assert_t1_applied_once(first)

    # 처음의 원장에서 동시에 두 번. 먼저 닿은 것이 커밋 앞에서 3초 멈추므로 뒤의 것과 반드시 겹친다.
    stack.reset_ledger()
    assert stack.executions() == 0 and once.cells() == INITIAL
    stack.pause_writer("before_commit", 3)
    second = once.request(T1)
    paused = len(log_events(stack.logs(WRITER), "test_pause.waiting"))
    together = Barrier(2)

    def approve():
        together.wait(10)
        return stack.desk.approve(APPROVER, second)

    sent = [once.submit(approve) for _ in range(2)]
    answers = [future.result(timeout=40) for future in sent]
    assert_both_accepted_as_one(stack, second, answers)
    once.assert_t1_applied_once(second)

    # 원장에 적는 데까지 간 것은 하나이고, 남은 실행을 잇는 일도 다시 실행하지 않는다.
    once.let_writer_resume()
    assert len(log_events(stack.logs(WRITER), "test_pause.waiting")) == paused + 1
    once.assert_t1_applied_once(second)
