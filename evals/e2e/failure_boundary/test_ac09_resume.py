"""AC-09: 실행 중에 SIGKILL로 죽어도, 저장된 결과를 다시 조회하지 않고 이어서 끝낸다.

단계 2에서는 운영자가 ops-han의 로그인 토큰으로 재개한다(docs/prd/prd-m3.md 5.1절).
"""

import pytest
from aiagenthub_evals.audit import expected_received


@pytest.mark.both_stages
def test_ac09_resume_after_sigkill(stack, interrupted) -> None:
    session = interrupted.session
    assert session["status"] == "completed"

    # 첫 도구는 전체를 통틀어 한 번이다. 둘째는 죽기 전과 재개 뒤에 한 번씩 불렸다.
    assert stack.tool_calls() == {
        "get_budget_status": 1,
        "list_expenses": 2,
        "check_expense_policy": 1,
    }
    [stored] = interrupted.of(interrupted.first_run, "tool.completed")
    again = interrupted.of(interrupted.resumed_run, "tool.completed")
    assert [(item["tool"], item["status"]) for item in again] == [
        ("list_expenses", "ok"),
        ("check_expense_policy", "ok"),
    ]

    # 재개 뒤의 모델은 저장된 첫 결과를 그대로 받는다.
    after = stack.model.requests()[interrupted.model_calls_before_kill :]
    assert len(after) == 2
    for request in after:
        results = [m["content"] for m in request["body"]["messages"] if m["role"] == "tool"]
        assert results[0] == stored["result"]

    # 질문한 사람과 재개한 사람은 세션 기록에 따로 남는다.
    first, resumed = session["runs"]
    assert (first["run_id"], first["status"]) == (interrupted.first_run, "interrupted")
    assert (first["subject"], first["requested_by"]) == ("finance-01", "finance-01")
    assert (resumed["run_id"], resumed["status"]) == (interrupted.resumed_run, "completed")
    assert resumed["resumes_run_id"] == interrupted.first_run
    assert (resumed["subject"], resumed["requested_by"]) == ("finance-01", stack.operator)

    # 도구 경계에서는 재개 뒤에도 질문한 사람이다.
    records = stack.audit(interrupted.session_id, at_least=4)
    assert len(records) == 4
    assert stack.decisions() == []
    assert stack.tool_calls() == expected_received(records, [])
    assert {record.user for record in records} == {"finance-01"}
    assert [
        (record.tool, record.outcome)
        for record in records
        if record.run_id == interrupted.resumed_run
    ] == [("list_expenses", "success"), ("check_expense_policy", "success")]
