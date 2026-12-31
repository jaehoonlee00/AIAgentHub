"""AC-15: 도구 경계를 돌아가거나 신원이 빠진 호출은 막히고, 같은 때의 정상 호출은 성공한다.

단계 2에서는 직접 보내는 토큰의 역할과 부서가 Keycloak의 로그인에서 오고, 정상으로 도는 세션의
신원도 로그인 토큰이다(docs/prd/prd-m3.md 5.1절).
"""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from aiagenthub_evals.audit import LOOKUP_TOOL, REJECTED, expected_received
from aiagenthub_evals.fake_model import SALES_1
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER, TRANSFER_TOOL
from aiagenthub_evals.tokens import make_token

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
TOOL = "get_budget_status"


def addresses(stack, service: str) -> list[str]:
    """service가 붙은 모든 네트워크의 IP. 공용 도구에 없어 compose를 직접 부른다."""
    return stack._run("exec", "-T", service, "hostname", "-I").stdout.split()


@pytest.mark.both_stages
def test_ac15_runtime_cannot_reach_the_mcp_server(stack) -> None:
    direct = stack.call_tool(None, TOOL, SALES_1, url=stack.ledger_url, service="runtime")
    assert direct.is_error

    # 이름을 찾지 못한 것만으로 통과하지 않게, 원장의 모든 주소로도 연결해 본다.
    targets = addresses(stack, "expense-ledger")
    vault = stack.stage - 1  # 단계 2에서는 금고로 가는 길이 하나 더 있다
    assert len(targets) == 2 + vault  # tools, db-ledger
    assert [ip for ip in targets if stack.can_connect("runtime", ip, 9101)] == []

    # 대조군. 원장은 그 주소에서 듣고 있고, runtime에서 나가는 연결도 된다.
    assert [ip for ip in targets if stack.can_connect("gateway", ip, 9101)] != []
    assert stack.can_connect("runtime", "gateway", 9102)
    assert stack.tool_calls().total() == 0
    # 검사 서비스의 자리(tools)가 생겼어도 runtime에서는 닿지 않는다. 검사 서비스는 부르는 쪽을
    # 확인하지 않으므로 닿으면 도구 경계를 돌아가는 길이 된다.
    checkers = addresses(stack, "contract-check")
    assert len(checkers) == 2  # tools, policy
    assert [ip for ip in checkers if stack.can_connect("runtime", ip, 9103)] == []
    assert stack.can_connect("gateway", stack.address("contract-check"), 9103)
    # 전용을 실행하는 서비스도 같다(M3). 닿으면 경계와 승인을 모두 돌아 원장에 쓴다.
    writers = addresses(stack, "expense-ledger-writer")
    assert len(writers) == 2 + vault  # approval, ledger-write
    for service in ("runtime", "gateway"):
        assert [ip for ip in writers if stack.can_connect(service, ip, 9104)] == [], service
    assert stack.can_connect("approvals", "expense-ledger-writer", 9104)


def test_policy_engine_is_reached_only_by_the_askers(stack) -> None:
    """정책 엔진에는 검사 서비스와 승인 창구만 닿는다. 하네스, 게이트웨이, 원장에서는 닿지 않는다.

    정책 엔진은 부르는 쪽을 확인하지 않고 묻는 대로 답한다. 닿으면 누가 신청할 수 있는지와 한도를
    알아낼 수 있다(docs/architecture/m3.md의 네트워크).
    """
    engines = addresses(stack, "opa")
    assert len(engines) == 2  # policy(검사 서비스), policy-approval(승인 창구)
    outside = ("runtime", "gateway", "expense-ledger", "boundary-client")
    for engine in engines:
        assert [service for service in outside if stack.can_connect(service, engine, 8181)] == []
    # 이름으로도 찾지 못한다.
    assert [service for service in outside if stack.can_connect(service, "opa", 8181)] == []
    # 대조군. 정책 엔진은 그 주소에서 듣고 있고 묻는 둘에서는 자기 쪽 주소로만 닿는다.
    for service in ("contract-check", "approvals"):
        assert sum(stack.can_connect(service, engine, 8181) for engine in engines) == 1
        assert stack.can_connect(service, "opa", 8181)
    assert stack.tool_calls().total() == 0


@pytest.mark.both_stages
def test_ac15_gateway_denies_broken_identities_while_serving_others(stack) -> None:
    session_id = str(uuid.uuid4())
    tokens = {
        "사용자 없음": make_token(session_id=session_id, omit=["sub"]),
        "에이전트 없음": make_token(session_id=session_id, omit=["act"]),
        "등록되지 않은 에이전트": make_token(session_id=session_id, agent="unknown-agent"),
        "토큰 없음": None,
        "정상": make_token(session_id=session_id),
    }
    api = stack.api()
    with ThreadPoolExecutor(len(tokens)) as pool:
        running = api.start(QUESTION)
        sent = {
            name: pool.submit(stack.call_tool, token, TOOL, SALES_1)
            for name, token in tokens.items()
        }
        calls = {name: future.result() for name, future in sent.items()}
    session = api.wait(running)

    assert {name: call.is_error for name, call in calls.items()} == {
        name: name != "정상" for name in tokens
    }
    assert calls["정상"].content["available"] == -750_000
    assert session["status"] == "completed"
    done = [e["data"] for e in api.events(running) if e["type"] == "tool.completed"]
    assert [(item["tool"], item["status"]) for item in done] == [(tool, "ok") for tool in TOOLS]

    # 신원이 빠졌거나 등록되지 않은 호출은 권한 판정에서 거부된다. 빠진 자리만 비어 있다.
    records = {record.call_id: record for record in stack.audit(session_id, at_least=4)}
    identities = {
        "사용자 없음": (None, "expense-agent"),
        "에이전트 없음": ("finance-01", None),
        "등록되지 않은 에이전트": ("finance-01", "unknown-agent"),
    }
    for name, identity in identities.items():
        record = records[calls[name].call_id]
        assert (record.allowed, record.outcome) == (False, "not_executed"), name
        assert record.reason == "Authorization", name
        assert record.error, name
        assert (record.user, record.agent) == identity
        assert (record.tool, record.arguments) == (TOOL, SALES_1)
    assert records[calls["정상"].call_id].outcome == "success"

    # 토큰이 없으면 도구 이름도 읽기 전에 거부된다. 트레이스 id로 찾는다.
    deadline = time.monotonic() + 15
    while not (unsigned := [r for r in stack.audit() if r.trace_id == calls["토큰 없음"].trace_id]):
        assert time.monotonic() < deadline, "토큰 없는 호출의 거부 기록이 없다"
        time.sleep(0.2)
    assert {(r.allowed, r.outcome, r.reason) for r in unsigned} == {
        (False, "not_executed", "JwtAuth")
    }
    assert all(r.error for r in unsigned)

    # 도구가 실행된 것은 정상 호출 하나와 함께 돈 세션의 셋뿐이다.
    assert stack.tool_calls() == {**dict.fromkeys(TOOLS, 1), TOOL: 2}
    # 거부된 넷은 받은 호출로 세어지지 않고, 검사 서비스가 원장에 따로 묻지도 않았다.
    everything = stack.audit(at_least=8)
    assert stack.decisions() == []
    assert stack.tool_calls() == expected_received(everything, [])


@pytest.mark.both_stages
def test_ac15_write_tool_needs_a_whole_identity(stack) -> None:
    """신원이 빠졌거나 호출의 번호가 둘인 전용 신청은 접수되지 않는다.

    통제가 걸린 도구라 허용 목록보다 먼저 검사 서비스가 막는다. 그 줄은 신원이 비었거나 번호가
    목록이다. 계약의 스키마가 그 줄을 받아야 뒤의 기록까지 읽힌다(T-120).
    """
    session_id, again = str(uuid.uuid4()), str(uuid.uuid4())

    def request(repeated: dict[str, str] | None = None, omit: tuple[str, ...] = ()):
        token = make_token(user=REQUESTER, session_id=session_id, omit=omit)
        return stack.call_tool(token, TRANSFER_TOOL, TRANSFER, repeated=repeated)

    calls = {
        "사용자 없음": request(omit=("sub",)),
        "에이전트 없음": request(omit=("act",)),
        # 접수 키(X-Tool-Step-Id)는 하나이고 맞다. 호출의 번호만 둘이다.
        "번호가 둘": request({"X-Tool-Call-Id": again}),
    }
    assert {name: call.is_error for name, call in calls.items()} == dict.fromkeys(calls, True)

    records = {record.trace_id: record for record in stack.audit(session_id, at_least=3)}
    assert len(records) == 3
    seen = {
        "사용자 없음": (None, "expense-agent", calls["사용자 없음"].call_id),
        "에이전트 없음": (REQUESTER, None, calls["에이전트 없음"].call_id),
        "번호가 둘": (REQUESTER, "expense-agent", None),
    }
    for name, identity in seen.items():
        record = records[calls[name].trace_id]
        assert (record.allowed, record.outcome, record.reason) == (False, "not_executed", "MCP")
        assert record.error == f"{REJECTED} control_denied identity", name
        assert record.refusal is not None
        assert (record.refusal.kind, record.refusal.reason) == ("control_denied", "identity")
        assert (record.user, record.agent, record.call_id) == identity, name
        assert record.step_id is not None, name
        assert (record.tool, record.arguments) == (TRANSFER_TOOL, TRANSFER)
    both = records[calls["번호가 둘"].trace_id].raw["audit.call_id"]
    assert both == [calls["번호가 둘"].call_id, again]
    # 접수되지 않았고, 정책에도 원장에도 묻지 않았다.
    assert stack.transfer_requests() == [] and stack.decisions() == []
    assert stack.tool_calls().total() == 0

    # 대조군. 같은 세션의 같은 신청이 온전한 신원과 번호 하나로는 접수된다.
    accepted = request()
    assert not accepted.is_error, accepted.text
    [row] = stack.transfer_requests()
    assert (row["session_id"], row["call_id"]) == (session_id, accepted.call_id)
    assert stack.tool_calls() == {TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}
