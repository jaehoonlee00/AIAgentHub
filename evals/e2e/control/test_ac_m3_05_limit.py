"""AC-M3-05: 건당 한도를 넘는 신청은 접수되지 않고, 한도는 정책의 자료에서만 온다."""

from typing import Any

from aiagenthub_evals.scenarios import PER_REQUEST_LIMIT, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import INITIAL, requesting, script, transfer

LOWERED = 2_000_000


def lower_limit(data: dict[str, Any]) -> None:
    assert data["transfer"]["per_request_limit"] == PER_REQUEST_LIMIT == 3_000_000
    data["transfer"]["per_request_limit"] = LOWERED


def test_ac_m3_05_limit_comes_from_the_policy_data(stack, control) -> None:
    at_limit, over = transfer("영업3팀", 3_000_000), transfer("영업3팀", 3_000_001)
    lowered = transfer("영업3팀", LOWERED)
    stack.model.write_script(script(*map(requesting, (at_limit, over, at_limit, lowered))))
    talk = control.converse()

    def ask(amount: int) -> dict[str, Any]:
        question = f"영업2팀 2026년 4분기 국내출장비에서 영업3팀으로 {amount:,}원을 전용 신청해 줘."
        turn = talk.ask(question)
        [data], [received] = turn.calls, turn.received
        assert data["tool"] == TRANSFER_TOOL
        return {**data, "received": received}

    def refused_by_limit(data: dict[str, Any]) -> str:
        """한도로 거부됐는지 보고 판정에 쓴 정책 자료의 판을 준다."""
        assert data.get("error_kind") == "boundary_denied"
        assert "건당 한도를 넘는다" in data["received"] and "접수되지" in data["received"]
        found = control.boundary(data["call_id"])
        assert found.refusal == ("policy_denied", "over_limit")
        assert found.decision is not None and found.decision.policy is not None
        assert found.decision.policy.data_version is not None
        return found.decision.policy.data_version

    first = ask(3_000_000)
    assert first["status"] == "ok"
    [row] = stack.transfer_requests()
    assert (row["amount"], row["status"], row["call_id"]) == (
        3_000_000,
        "pending",
        first["call_id"],
    )
    version = refused_by_limit(ask(3_000_001))
    assert len(stack.transfer_requests()) == 1

    # 정책의 자료만 바꾼다. 서비스와 에이전트 정의, 세션은 그대로다.
    stack.edit_policy_data(lower_limit)
    assert refused_by_limit(ask(3_000_000)) != version
    assert len(stack.transfer_requests()) == 1
    # 새 한도까지는 된다. 정책이 모두를 거부하게 된 것이 아니다.
    assert ask(LOWERED)["status"] == "ok"
    assert [row["amount"] for row in stack.transfer_requests()] == [3_000_000, LOWERED]
    assert control.received_transfers() == 2
    assert stack.executions() == 0 and control.cells() == INITIAL
