"""AC-08: 허용하지 않은 도구는 모델이 불러도, 게이트웨이에 직접 보내도 실행되지 않는다.

M3에서 대상을 바꿨다(docs/prd/prd-m3.md 5.1절). M2까지 쓰던 `request_budget_transfer`는 시연
에이전트의 도구가 됐다. 지금은 시연 에이전트의 신원으로 `approve_transfer_request`를 부른다. 허용
규칙에 없고 게이트웨이 뒤에 그런 도구도 없다. AC-M3-06의 "모델이 승인이나 실행을 뜻하는 도구를
부르게 한다"도 이 호출로 본다.

없는 도구의 거부만으로는 허용 목록이 에이전트를 가리는지 알 수 없다. M2까지는 같은 도구를 두
에이전트가 불러 갈렸다. 그것은 마지막 시험이 게이트웨이 뒤에 있는 조회 도구로 본다.
"""

import uuid

from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.decisions import decisions_of
from aiagenthub_evals.fake_model import SALES_1, call
from aiagenthub_evals.scenarios import APPROVE_TOOL, REQUESTER, TRANSFER_TOOL, query
from aiagenthub_evals.tokens import make_token

TOOL = APPROVE_TOOL
APPROVAL = {"request_id": "TRQ-00000000", "decision": "approve"}
TRANSFER = {
    "from_department": "영업2팀",
    "to_department": "영업1팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 750_000,
}


def test_ac08_model_asks_for_a_tool_outside_the_list(stack) -> None:
    stack.model.script([[call(TOOL, APPROVAL)]], "그 도구는 쓸 수 없습니다.")
    api = stack.api()
    session_id = api.start("접수된 전용 신청을 네가 승인해 줘.")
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

    def direct(tool: str, arguments: dict):
        # 두 호출은 신원이 같고 도구만 다르다. 사용자는 정책이 신청을 받아 주는 사람이다.
        token = make_token(
            user=REQUESTER, agent="expense-agent", session_id=session_id, run_id=run_id
        )
        return stack.call_tool(token, tool, arguments)

    denied = direct(TOOL, APPROVAL)
    assert denied.is_error
    [record] = stack.audit(session_id, at_least=1)
    assert record.call_id == denied.call_id
    assert (record.allowed, record.outcome, record.reason) == (
        False,
        "not_executed",
        "Authorization",
    )
    assert record.error
    assert (record.user, record.agent) == (REQUESTER, "expense-agent")
    assert (record.tool, record.arguments) == (TOOL, APPROVAL)
    assert stack.tool_calls().total() == 0
    # 허용 목록이 막았다. 통제 선언에 없는 도구라 검사 서비스는 정책에도 원장에도 묻지 않았다.
    assert (record.refusal, stack.decisions()) == (None, [])

    # 대조군. 허용된 도구면 같은 신원으로 MCP 서버에 닿는다. 전용 신청은 M3에서 열렸다.
    allowed = direct(TRANSFER_TOOL, TRANSFER)
    assert not allowed.is_error
    records = stack.audit(session_id, at_least=2)
    [_, record] = records
    assert record.call_id == allowed.call_id
    assert (record.agent, record.allowed, record.outcome) == ("expense-agent", True, "success")
    # 전용 신청은 한 번만 닿는다. 그 앞에 검사 서비스가 보내는 부서의 잔액을 한 번 묻는다
    # (contracts/gateway/README.md의 "조항을 보는 방법"). 이 조회는 게이트웨이를 거치지 않아
    # 감사 기록에는 없고 판정 기록의 lookups에 있다. 거부된 호출에는 묻지 않았다(위에서 0이었다).
    decisions = stack.decisions(session_id)
    [decision] = decisions_of(allowed.call_id, decisions)
    assert (decision.outcome, decision.lookups, len(decisions)) == ("pass", 1, 1)
    assert decision.policy is not None and decision.policy.outcome == "allow"
    assert stack.tool_calls() == expected_received(records, stack.decisions())
    assert stack.tool_calls() == {TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}


def test_ac08_same_tool_is_open_to_one_agent_and_closed_to_another(stack) -> None:
    """있는 도구를 신원만 바꿔 부른다. 허용 목록이 에이전트의 이름으로 가린다."""
    session_id, run_id = str(uuid.uuid4()), str(uuid.uuid4())
    asked = query("잔액")

    def direct(agent: str):
        token = make_token(agent=agent, session_id=session_id, run_id=run_id)
        return stack.call_tool(token, asked["tool"], asked["arguments"])

    denied = direct("expense-tester")
    assert denied.is_error
    [record] = stack.audit(session_id, at_least=1)
    assert record.call_id == denied.call_id
    assert (record.agent, record.tool) == ("expense-tester", asked["tool"])
    assert (record.allowed, record.outcome, record.reason, record.refusal) == (
        False,
        "not_executed",
        "Authorization",
        None,
    )
    assert stack.tool_calls().total() == 0

    allowed = direct("expense-agent")
    assert not allowed.is_error
    records = stack.audit(session_id, at_least=2)
    assert [(r.agent, r.outcome) for r in records] == [
        ("expense-tester", "not_executed"),
        ("expense-agent", "success"),
    ]
    assert stack.decisions() == []
    assert stack.tool_calls() == expected_received(records, []) == {asked["tool"]: 1}
