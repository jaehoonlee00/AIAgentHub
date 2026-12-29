"""AC-07: 게이트웨이가 내려가 있어도 세션은 멈춰 있지 않고, 도구를 쓸 수 없었다는 결과로 끝난다."""

from aiagenthub_evals.audit import expected_received
from aiagenthub_evals.fake_model import SALES_1, call
from aiagenthub_evals.fake_otlp import span_problems

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
ANSWER = "도구를 쓸 수 없어 예산을 확인하지 못했습니다."


def test_ac07_gateway_down_ends_with_failed_tool_calls(stack) -> None:
    stack.model.script([[call(tool, SALES_1)] for tool in TOOLS], ANSWER)
    stack.stop_gateway()
    api = stack.api()
    session_id = api.start(QUESTION)
    session = api.wait(session_id)

    # 끝난 결과
    assert session["status"] == "completed"
    assert session["runs"][0]["answer"] == ANSWER

    # 세션 기록
    events = list(api.events(session_id))
    started = [e["data"] for e in events if e["type"] == "tool.started"]
    done = [e["data"] for e in events if e["type"] == "tool.completed"]
    assert [item["call_id"] for item in started] == [item["call_id"] for item in done]
    assert [(item["tool"], item["status"], item["error_kind"]) for item in done] == [
        (tool, "error", "call_failed") for tool in TOOLS
    ]

    # 답은 각본이다. 모델이 도구의 실패를 전해 받고 답했는지는 마지막 요청으로 본다.
    received = stack.model.requests()[-1]["body"]["messages"]
    told = [item["content"] for item in received if item["role"] == "tool"]
    assert told == [item["result"] for item in done]
    assert all(told)

    # 트레이스
    spans = stack.otlp.spans(session_id)
    assert [span_problems(span) for span in spans] == [[]] * len(spans)
    tools = [s for s in spans if s["attributes"]["gen_ai.operation.name"] == "execute_tool"]
    assert [
        (s["attributes"]["aiagenthub.call_id"], s["status"], s["attributes"]["error.type"])
        for s in tools
    ] == [(item["call_id"], "ERROR", "call_failed") for item in done]

    assert stack.tool_calls().total() == 0
    assert stack.audit(session_id) == []

    # 대조군. 같은 질문이 게이트웨이가 뜬 뒤에는 MCP 서버에 닿고 같은 자리에서 세어진다.
    stack.start_gateway()
    again = api.start(QUESTION)
    api.wait(again)
    assert stack.tool_calls() == dict.fromkeys(TOOLS, 1)
    records = stack.audit(again, at_least=3)
    assert stack.decisions() == []
    assert stack.tool_calls() == expected_received(records, [])
