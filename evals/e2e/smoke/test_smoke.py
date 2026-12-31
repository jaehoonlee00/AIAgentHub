"""따로 만든 모듈이 이어지는지 질문 하나로 확인한다.

수용 기준마다의 시험은 main_path/와 failure_boundary/에 있다.
"""

import json

from aiagenthub_evals.audit import expected_received
from aiagenthub_evals.fake_otlp import span_problems
from aiagenthub_evals.secret import bearer

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]


def test_one_question_goes_through_every_module(stack) -> None:
    api = stack.api("finance-01")
    session_id = api.start(QUESTION)
    session = api.wait(session_id)
    assert session["status"] == "completed"
    assert "-750,000원" in session["runs"][0]["answer"]

    # 답은 가짜 모델의 각본이다. 진짜 원장을 거쳤는지는 도구 결과로 본다.
    done = [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]
    assert [(call["tool"], call["status"]) for call in done] == [(tool, "ok") for tool in TOOLS]
    budget, expenses, policy = (json.loads(call["result"]) for call in done)
    assert (budget["spent"], budget["available"]) == (6_450_000, -750_000)
    assert "TR-103" in json.dumps(expenses)
    assert "TR-102" in json.dumps(policy)

    records = stack.audit(session_id, at_least=3)
    assert [(r.tool, r.allowed, r.outcome) for r in records] == [
        (tool, True, "success") for tool in TOOLS
    ]
    assert {(r.user, r.agent) for r in records} == {("finance-01", "expense-agent")}
    assert [r.call_id for r in records] == [call["call_id"] for call in done]
    assert stack.tool_calls() == dict.fromkeys(TOOLS, 1)
    # 시연 에이전트의 대화에는 검사 서비스의 조회가 없다. 받은 호출은 허용된 감사 기록뿐이다.
    assert stack.decisions() == []
    assert stack.tool_calls() == expected_received(records, [])

    assert [r["authorization"] for r in stack.model.requests()] == [bearer(stack.model_key)] * 4
    spans = stack.otlp.spans(session_id)
    assert len(spans) == 8  # 실행 1, 모델 4, 도구 3
    assert [span_problems(span) for span in spans] == [[]] * 8
    assert stack.otlp.rejected() == []
