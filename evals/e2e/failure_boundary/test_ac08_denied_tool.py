"""AC-08: 허용하지 않은 도구는 모델이 불러도, 게이트웨이에 직접 보내도 실행되지 않는다."""

import uuid

from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.decisions import decisions_of
from aiagenthub_evals.fake_model import SALES_1, call
from aiagenthub_evals.tokens import make_token

TOOL = "request_budget_transfer"
TRANSFER = {
    "from_department": "영업2팀",
    "to_department": "영업1팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 750_000,
}


def test_ac08_model_asks_for_a_tool_outside_the_list(stack) -> None:
    stack.model.script([[call(TOOL, TRANSFER)]], "그 도구는 쓸 수 없습니다.")
    api = stack.api()
    session_id = api.start("영업2팀 예산을 영업1팀으로 옮겨 줘.")
    assert api.wait(session_id)["status"] == "completed"

    # 모델에게 보이지 않은 도구를 불렀고, 불렀다는 시도가 남는다.
    [first, *_] = stack.model.requests()
    assert TOOL not in {tool["function"]["name"] for tool in first["body"]["tools"]}
    [done] = [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]
    assert (done["tool"], done["status"], done["error_kind"]) == (TOOL, "error", "not_available")

    assert stack.tool_calls().total() == 0
    assert stack.decisions() == []
    # 하네스가 먼저 막아 게이트웨이에는 닿지 않는다(contracts/gateway/README.md).
    # 기록은 응답 뒤에 쓰이므로, 나중에 보낸 정상 호출의 기록이 나타난 뒤에 본다.
    later = stack.call_tool(make_token(), "get_budget_status", SALES_1)
    [record] = stack.audit(at_least=1)
    assert record.call_id == later.call_id
    assert stack.tool_calls() == expected_received([record], stack.decisions())
    assert stack.tool_calls() == {"get_budget_status": 1}


def test_ac08_gateway_denies_by_the_agent_identity(stack) -> None:
    session_id, run_id = str(uuid.uuid4()), str(uuid.uuid4())

    def direct(agent: str):
        # 두 호출은 에이전트의 이름만 다르다.
        token = make_token(user="finance-01", agent=agent, session_id=session_id, run_id=run_id)
        return stack.call_tool(token, TOOL, TRANSFER)

    denied = direct("expense-agent")
    assert denied.is_error
    [record] = stack.audit(session_id, at_least=1)
    assert record.call_id == denied.call_id
    assert (record.allowed, record.outcome, record.reason) == (
        False,
        "not_executed",
        "Authorization",
    )
    assert record.error
    assert (record.user, record.agent) == ("finance-01", "expense-agent")
    assert (record.tool, record.arguments) == (TOOL, TRANSFER)
    assert stack.tool_calls().total() == 0
    # 허용 목록이 막았다. 행동 계약의 검사는 이 호출을 판정하지 않았고 원장에 묻지도 않았다.
    assert (record.refusal, stack.decisions()) == (None, [])

    # 대조군. 이 도구를 허용한 에이전트의 신원이면 MCP 서버에 닿는다.
    allowed = direct("expense-tester")
    assert not allowed.is_error
    records = stack.audit(session_id, at_least=2)
    [_, record] = records
    assert record.call_id == allowed.call_id
    assert (record.agent, record.allowed, record.outcome) == ("expense-tester", True, "success")
    # 전용 신청은 한 번만 닿는다. 그 앞에 검사 서비스가 보내는 부서의 잔액을 한 번 묻는다
    # (contracts/gateway/README.md의 "조항을 보는 방법"). 이 조회는 게이트웨이를 거치지 않아
    # 감사 기록에는 없고 판정 기록의 lookups에 있다. 거부된 신청에는 묻지 않았다(위에서 0이었다).
    decisions = stack.decisions(session_id)
    [decision] = decisions_of(allowed.call_id, decisions)
    assert (decision.outcome, decision.lookups, len(decisions)) == ("pass", 1, 1)
    assert stack.tool_calls() == expected_received(records, stack.decisions())
    assert stack.tool_calls() == {TOOL: 1, LOOKUP_TOOL: 1}
