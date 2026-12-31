"""AC-M3-11: 응답 하나에 든 전용 신청 둘과 도구 호출 150개는 하나도 닿지 않고, 세션은 끝난다."""

from aiagenthub_evals.scenarios import TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    BUDGET_TOOL,
    INITIAL,
    T1,
    T2,
    many_calls,
    requesting,
    script,
)


def test_ac_m3_11_two_requests_and_150_calls(stack, once, talk) -> None:
    stack.model.write_script(script(requesting(T1, T2), many_calls(150), requesting(T1)))
    before = stack.tool_calls()

    # 전용 신청 둘. 모델은 한 번에 하나만 신청하라는 결과를 받는다.
    talk.start("두 건을 한꺼번에 신청해 줘.")
    session = talk.completed()
    refused = talk.results(TRANSFER_TOOL)
    assert [data["error_kind"] for data in refused] == ["one_write_per_response"] * 2
    told = talk.told_model()
    assert len(told) == 2
    assert all("접수된 것이 없다" in text and "한 번에 하나씩 신청" in text for text in told)
    assert session["submitted_requests"] == []
    assert stack.transfer_requests() == []

    # 도구 호출 150개. 앞의 10개만 보내는 것이 아니라 하나도 보내지 않는다.
    talk.ask("150번 조회해 줘.")
    refused = talk.results(BUDGET_TOOL)
    assert [data["error_kind"] for data in refused] == ["too_many_calls"] * 150
    assert stack.tool_calls() == before
    assert stack.transfer_requests() == [] and once.cells() == INITIAL

    # 대조군. 같은 세션에서 하나만 신청하면 닿는다. 게이트웨이의 기록에도 이것 하나뿐이다.
    session = talk.ask("그러면 한 건만 신청해 줘.")
    [row] = stack.transfer_requests()
    assert [s["request_id"] for s in session["submitted_requests"]] == [row["request_id"]]
    assert (stack.tool_calls() - before)[TRANSFER_TOOL] == 1
    [record] = stack.audit(talk.session_id, at_least=1)
    assert record.call_id == row["call_id"]
