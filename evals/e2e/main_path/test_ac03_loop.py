"""AC-03: 도구를 세 번 부른 뒤 답하는 루프가 끝까지 돈다."""

import json

from aiagenthub_evals.audit import expected_received
from aiagenthub_evals.fake_model import SALES_1, call

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
ANSWER = "표식-ac03: 세 가지를 확인하고 드리는 답입니다."


def test_ac03_three_tool_calls_then_the_answer(stack) -> None:
    stack.model.script([[call(tool, SALES_1)] for tool in TOOLS], ANSWER)
    api = stack.api()
    session_id = api.start(QUESTION)
    session = api.wait(session_id)

    assert session["status"] == "completed"
    [run] = session["runs"]
    assert (run["status"], run["answer"]) == ("completed", ANSWER)

    requests = stack.model.requests()
    assert [request["status"] for request in requests] == [200] * 4
    assert stack.tool_calls() == dict.fromkeys(TOOLS, 1)
    # M2 구성에서도 도구 호출은 셋이다. 검사 서비스가 원장에 따로 묻지 않았다.
    records = stack.audit(session_id, at_least=3)
    assert stack.decisions() == []
    assert stack.tool_calls() == expected_received(records, [])

    events = list(api.events(session_id))
    assert [event["type"] for event in events] == [
        "message.user",
        "run.started",
        *["tool.started", "tool.completed"] * 3,
        "message.assistant",
        "run.completed",
    ]
    done = [event["data"] for event in events if event["type"] == "tool.completed"]
    assert [(item["tool"], item["status"]) for item in done] == [(tool, "ok") for tool in TOOLS]
    budget = json.loads(done[0]["result"])
    assert (budget["spent"], budget["available"]) == (6_450_000, -750_000)

    # 루프가 도구 결과를 모델에게 돌려줬다. 마지막 요청에 셋이 차례로 있다.
    returned = [m["content"] for m in requests[-1]["body"]["messages"] if m["role"] == "tool"]
    assert returned == [item["result"] for item in done]
