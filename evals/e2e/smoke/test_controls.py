"""conftest.py의 도구가 실제로 듣는지 본다. 듣지 않으면 뒤의 종단 시험이 엉뚱한 이유로 통과한다.

test_smoke.py보다 먼저 돈다. 거기서 처음 상태로 되돌아간 것까지 확인된다.
"""

import time

from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.decisions import decisions_of
from aiagenthub_evals.fake_model import SALES_1, call
from aiagenthub_evals.scenarios import APPROVE_TOOL, REQUESTER
from aiagenthub_evals.tokens import make_token

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
TRANSFER = {
    "from_department": "영업2팀",
    "to_department": "영업1팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 750_000,
}


def test_kill_and_resume_with_a_delayed_tool(stack) -> None:
    stack.delay_tool("list_expenses", 30)
    session_id = stack.api("finance-01").start(QUESTION)
    deadline = time.monotonic() + 30
    while stack.tool_calls()["list_expenses"] == 0:
        assert time.monotonic() < deadline
        time.sleep(0.2)
    stack.kill_runtime()
    stack.stop_delay()  # 컨테이너를 다시 만들어도 앞서 센 호출이 남아야 한다.
    stack.start_runtime()

    operator = stack.api("ops-01")
    assert operator.session(session_id)["status"] == "interrupted"
    operator.resume(session_id)
    assert operator.wait(session_id)["status"] == "completed"
    assert stack.tool_calls() == {
        "get_budget_status": 1,
        "list_expenses": 2,
        "check_expense_policy": 1,
    }
    # 끊긴 호출까지 넷이 감사 기록에 있다. 세는 도구가 그 수를 같게 본다.
    records = stack.audit(session_id, at_least=4)
    assert stack.tool_calls() == expected_received(records, stack.decisions())


def test_stopped_gateway(stack) -> None:
    stack.stop_gateway()
    api = stack.api()
    session_id = api.start(QUESTION)
    assert api.wait(session_id)["status"] == "completed"
    done = [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]
    assert {call["error_kind"] for call in done} == {"call_failed"}
    assert stack.tool_calls().total() == 0
    assert stack.audit(session_id) == []

    stack.start_gateway()
    again = api.start(QUESTION)
    api.wait(again)
    assert stack.tool_calls().total() == 3
    records = stack.audit(again, at_least=3)
    assert stack.tool_calls() == expected_received(records, stack.decisions())


def test_second_model_and_changed_definition(stack) -> None:
    stack.use_second_model("other-model")
    with (stack.agent_def("expense-agent") / "AGENTS.md").open("a", encoding="utf-8") as file:
        file.write("\n표식-e2e\n")
    api = stack.api()
    api.wait(api.start(QUESTION))
    assert stack.model.requests() == []
    [first, *_] = stack.model_2.requests()
    assert first["body"]["model"] == "other-model"
    assert "표식-e2e" in str(first["body"]["messages"])


def test_direct_calls_at_the_boundary(stack) -> None:
    allowed = stack.call_tool(make_token(), "get_budget_status", SALES_1)
    assert not allowed.is_error and allowed.content["available"] == -750_000
    # 허용 규칙에 없는 도구. M2까지는 전용 신청이 그랬고 M3부터는 승인이 그렇다.
    denied = stack.call_tool(make_token(), APPROVE_TOOL, {"request_id": "TRQ-00000000"})
    assert denied.is_error
    # 전용 신청은 정책이 받아 주는 사람의 이름으로 보낸다.
    tester = stack.call_tool(
        make_token(agent="expense-tester", user=REQUESTER), "request_budget_transfer", TRANSFER
    )
    assert not tester.is_error

    written = stack.audit(at_least=3)
    records = {record.call_id: record for record in written}
    assert records[allowed.call_id].allowed and records[tester.call_id].allowed
    assert records[denied.call_id].reason == "Authorization"
    # 전용 신청은 한 번만 닿는다. 그 앞에 검사 서비스가 보내는 부서의 잔액을 한 번 묻는다
    # (contracts/gateway/README.md의 "조항을 보는 방법"). 거부된 신청에는 묻지 않는다.
    # 그 조회는 감사 기록에 없고 판정 기록의 lookups에 있다.
    decisions = stack.decisions()
    assert [decision.lookups for decision in decisions] == [1]
    assert decisions_of(tester.call_id, decisions) == decisions
    assert stack.tool_calls() == expected_received(written, decisions)
    assert stack.tool_calls() == {
        "get_budget_status": 1,
        "request_budget_transfer": 1,
        LOOKUP_TOOL: 1,
    }

    # 하네스의 자리에서는 원장에 닿지 않는다. 게이트웨이의 자리에서는 같은 주소에 닿는다.
    direct = stack.call_tool(
        None, "get_budget_status", SALES_1, url=stack.ledger_url, service="runtime"
    )
    assert direct.is_error
    assert not stack.can_connect("runtime", "expense-ledger", 9101)
    assert stack.can_connect("runtime", "gateway", 9102)
    assert stack.can_connect("gateway", "expense-ledger", 9101)


def test_test_agent_runs_through_the_api(stack) -> None:
    stack.model.script([[call("request_budget_transfer", TRANSFER)]])
    api = stack.api(REQUESTER)
    session_id = api.start("예산을 옮겨 줘.", agent_id="expense-tester")
    assert api.wait(session_id)["status"] == "completed"
    [record] = stack.audit(session_id, at_least=1)
    assert (record.agent, record.outcome) == ("expense-tester", "success")


def test_places_to_look_for_secrets(stack) -> None:
    session_id = stack.api().start(QUESTION)
    stack.api().wait(session_id)
    assert session_id in stack.database_dump()
    assert "migrate.finished" in stack.logs("migrate")
    assert {"postgres", "gateway", "migrate", "expense-ledger", "runtime"} <= set(stack.services())
