"""게이트웨이는 MCP 서버와 검사 서비스의 주소가 바뀌어도 다음 호출부터 새 주소로 간다 (T-066).

게이트웨이가 이름을 푼 주소를 담아 두면(agentgateway의 기본. Docker의 DNS는 600초를 준다) 그동안
모든 도구 호출이 옛 주소로 가서 실패한다. CI에서 패키지를 읽는 서비스들을 함께 다시 띄우다 주소가
맞바뀌어 뒤의 시험 열일곱 개가 함께 실패한 적이 있다(PR 70). 설정의 `config.dns.maxTtl: 0s`를
빼면 이 시험이 실패한다.
"""

from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.decisions import decisions_of
from aiagenthub_evals.fake_model import SALES_1
from aiagenthub_evals.scenarios import TRANSFER_TOOL
from aiagenthub_evals.tokens import make_token

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."


def test_gateway_follows_services_to_new_addresses(stack) -> None:
    # 게이트웨이가 두 이름을 한 번씩 풀게 한다. 담아 두는 설정이면 이때의 주소가 남는다.
    assert not stack.call_tool(make_token(), "get_budget_status", SALES_1).is_error
    ledger, check = stack.address("expense-ledger"), stack.address("contract-check")

    stack.swap_addresses()
    assert (stack.address("expense-ledger"), stack.address("contract-check")) == (check, ledger)

    # 계약이 걸린 전용 신청은 검사 서비스에 물은 뒤에 원장에 닿는다.
    # 두 주소를 모두 새로 찾아야 통과한다.
    transfer = stack.request_transfer()
    assert not transfer.is_error, transfer.text
    decisions = stack.decisions()
    assert [decision.lookups for decision in decisions_of(transfer.call_id, decisions)] == [1]
    assert stack.tool_calls() == {"get_budget_status": 1, TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}

    # 하네스를 거친 실행도 같다.
    api = stack.api()
    session_id = api.start(QUESTION)
    assert api.wait(session_id)["status"] == "completed"
    done = [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]
    assert done and {item["status"] for item in done} == {"ok"}
    records = stack.audit(at_least=2 + len(done))
    assert all(record.allowed for record in records)
    assert stack.tool_calls() == expected_received(records, decisions)
