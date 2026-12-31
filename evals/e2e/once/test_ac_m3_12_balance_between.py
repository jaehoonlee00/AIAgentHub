"""AC-M3-12: 접수와 실행 사이에 잔액이 줄면 실행하는 자리에서 다시 보고 실행하지 않는다."""

from aiagenthub_evals.scenarios_m3 import APPROVER, HEADQUARTERS_AVAILABLE, INITIAL, T3, T4


def test_ac_m3_12_second_transfer_fails_for_lack_of_balance(stack, once) -> None:
    third, fourth = once.request(T3), once.request(T4)
    # 둘 다 처음의 잔액으로 접수됐다. 기다리는 신청은 잔액을 잡아 두지 않는다.
    assert [row["available_at_intake"] for row in stack.transfer_requests()] == [3_900_000] * 2
    assert stack.executions() == 0 and once.cells() == INITIAL

    executed = stack.desk.approve(APPROVER, third).request
    assert (executed["status"], executed["applied"]) == ("executed", True)
    assert stack.cell("영업2팀").available == 1_400_000

    failed = stack.desk.approve(APPROVER, fourth).request
    assert (failed["status"], failed["applied"]) == ("failed", False)
    assert failed["failure_reason"] == "insufficient_balance"

    def assert_only_third_applied() -> None:
        assert (stack.executions(third), stack.executions(fourth), stack.executions()) == (1, 0, 1)
        available = {name: cell.available for name, cell in once.cells().items()}
        assert available == {"영업1팀": -750_000, "영업2팀": 1_400_000, "영업3팀": 2_000_000}
        assert available["영업2팀"] >= 0
        assert stack.metric() == HEADQUARTERS_AVAILABLE
        assert once.stated(third) == ("executed", True)
        assert once.stated(fourth) == ("failed", False)

    assert_only_third_applied()
    # 끝난 상태다. 승인을 다시 보내거나 실행 서비스가 남은 실행을 찾아도 실행되지 않는다.
    assert stack.desk.approve(APPROVER, fourth).request["status"] == "failed"
    once.let_writer_resume()
    assert_only_third_applied()
    assert stack.trail(third).problems() == stack.trail(fourth).problems() == []
