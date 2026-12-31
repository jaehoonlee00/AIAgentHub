"""행동 계약의 검사에서 설계가 확인하지 못하고 넘긴 것을 전체를 띄워 본다.

검사 서비스가 내려간 동안의 질문, 같은 키가 두 번 든 입력, 계약이 걸린 도구의 목록, 판정에 걸리는
시간이다. AC-M2-10의 경우들은 test_ac_m2_10_transfer_contract.py에, M3에서 그것을 이은 AC-M3-07의
경우들은 evals/e2e/control/test_ac_m3_07_action_contract.py에 있다.
"""

import json
import statistics
from typing import Any

import yaml
from aiagenthub_evals.audit import LOOKUP_TOOL
from aiagenthub_evals.logs import log_events
from aiagenthub_evals.scenarios import (
    LOW_BALANCE,
    LOW_CELL,
    PER_REQUEST_LIMIT,
    QUESTIONS,
    REQUESTER,
    TRANSFER,
    TRANSFER_TOOL,
)
from aiagenthub_evals.tokens import make_token

STATUS_TOOL = "get_budget_status"
# 계약이 걸려 있어야 하는 도구. 통제 선언에 든 도구도 같다(packages/policy/controls.yaml).
CONTRACTED_TOOLS = [TRANSFER_TOOL]
# 잔액의 경계를 건당 한도 아래에서 보는 칸의 신청. 금액만 겹쳐 적는다.
LOW = TRANSFER | LOW_CELL
OVER = LOW_BALANCE + 1
# 검사 서비스가 원장에 값을 묻고 기다리는 시간(contracts/common.md의 "시간 제한")
LOOKUP_LIMIT_SECONDS = 4.0


def arguments_with(key: str, *values: Any, base: dict[str, Any]) -> str:
    """key를 values의 순서대로 여러 번 적은 JSON 객체의 글. 나머지 항목은 base의 것이다."""
    rest = {name: value for name, value in base.items() if name != key}
    repeated = ", ".join(f"{json.dumps(key)}: {json.dumps(value)}" for value in values)
    return "{" + repeated + ", " + json.dumps(rest, ensure_ascii=False)[1:]


def loaded_tools(stack) -> tuple[list[str], list[str]]:
    """검사 서비스가 마지막으로 뜰 때 남긴, 계약이 걸린 도구와 통제가 걸린 도구의 목록."""
    [*_, loaded] = log_events(stack.logs("contract-check"), "contract.loaded")
    return loaded["tools"], loaded["controlled"]


def test_question_goes_on_while_the_check_is_down(stack) -> None:
    """검사 서비스가 내려가도 하네스를 거친 실행은 도구의 실패를 받고 끝까지 간다."""
    stack.stop_service("contract-check")
    api = stack.api()
    session_id = api.start(QUESTIONS["Q8"])
    session = api.wait(session_id)
    assert session["status"] == "completed" and session["runs"][0]["answer"]

    done = [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]
    # M3부터 하네스는 경계가 거부한 호출에 고정 문구를 준다(contracts/harness/README.md의
    # "경계가 거부한 호출의 글"). 검사하지 못한 것은 권한이나 규칙의 문제라고 말하지 않는다.
    kinds = [(call["status"], call["error_kind"]) for call in done]
    assert kinds == [("error", "boundary_denied")] * 3
    assert all("지금은 확인할 수 없어 접수되지 않았다" in call["result"] for call in done)
    assert not any("guardrail" in call["result"] for call in done)
    records = stack.audit(session_id, at_least=3)
    assert len(records) == 3
    assert {(r.allowed, r.outcome) for r in records} == {(False, "not_executed")}
    assert {r.refusal.kind for r in records} == {"guardrail check failed"}
    assert {r.tool for r in records} == {call["tool"] for call in done}
    assert stack.decisions() == [] and stack.tool_calls().total() == 0

    # 다시 띄우면 게이트웨이를 건드리지 않아도 이어진다.
    stack.start_service("contract-check")
    assert not stack.request_transfer().is_error


def test_repeated_amount_is_judged_by_the_value_that_would_run(stack, judged) -> None:
    """같은 키가 두 번 든 전용 신청. 검사 서비스는 게이트웨이가 넘긴 뒤의 값 하나로 판정한다."""
    version = stack.package_version()
    token = make_token(agent="expense-tester", user=REQUESTER)

    # 앞의 값이면 통과하고 뒤의 값이면 위반이다. 두 값 모두 건당 한도 아래라 정책은 지난다.
    sent = stack.send_arguments(token, TRANSFER_TOOL, arguments_with("amount", 1, OVER, base=LOW))
    assert sent.status == 200 and sent.result["isError"] is True
    found = judged(sent)
    found.violated("sufficient_balance", "below", version)
    assert found.record.arguments["amount"] == OVER
    assert TRANSFER_TOOL not in stack.tool_calls()

    # 순서를 뒤집으면 통과한다. 앞의 값을 보고 막는 것도 아니다.
    sent = stack.send_arguments(token, TRANSFER_TOOL, arguments_with("amount", OVER, 1, base=LOW))
    assert sent.status == 200 and sent.result.get("isError") is not True
    found = judged(sent)
    found.passed(version)
    assert found.record.arguments["amount"] == 1
    assert stack.tool_calls() == {TRANSFER_TOOL: 1, LOOKUP_TOOL: 2}

    # 보내는 부서가 겹쳐도 같다. 뒤의 부서(영업3팀)의 잔액으로 본다.
    repeated = arguments_with(
        "from_department", "영업2팀", "영업3팀", base=TRANSFER | {"expense_item": "해외출장비"}
    )
    found = judged(stack.send_arguments(token, TRANSFER_TOOL, repeated))
    found.violated("sufficient_balance", "below", version)
    assert found.record.arguments["from_department"] == "영업3팀"
    assert stack.tool_calls()[TRANSFER_TOOL] == 1


def test_amount_is_judged_as_the_gateway_passes_it_on(stack, judged) -> None:
    """금액은 게이트웨이가 넘긴 뒤의 값으로 판정되고 그 값으로 접수된다(T-113).

    agentgateway 1.8.1은 도구 입력의 수를 배정밀도로 읽은 뒤에 넘긴다. 글로는 한도에 못 미치거나
    한도를 넘는 금액도 배정밀도로 한도와 같으면 한도의 금액으로 지난다. 판정한 값과 접수된 값이
    같아 통제가 뚫리지는 않는다. 게이트웨이가 수를 글 그대로 넘기게 바뀌면 이 시험이 알린다.
    """
    version = stack.package_version()
    token = make_token(agent="expense-tester", user=REQUESTER)

    def send(amount: str) -> Any:
        # 금액만 글 그대로 적는다. 나머지는 AC-M2-10의 (가)다.
        rest = json.dumps({k: v for k, v in TRANSFER.items() if k != "amount"}, ensure_ascii=False)
        return stack.send_arguments(token, TRANSFER_TOOL, f'{{"amount": {amount}, {rest[1:]}')

    # 배정밀도로 읽으면 둘 다 건당 한도(3,000,000)와 같은 값이다.
    for amount in ("2999999.9999999999999999999", "3000000.0000000000000000001"):
        sent = send(amount)
        assert sent.status == 200 and sent.result.get("isError") is not True, amount
        found = judged(sent)
        found.passed(version)
        # 검사 서비스가 본 값, 감사 기록의 값, 접수 도구가 받은 값이 모두 한도의 정수다.
        assert found.record.arguments["amount"] == PER_REQUEST_LIMIT
        assert sent.result["structuredContent"]["status"] == "pending"
        assert sent.result["structuredContent"]["amount"] == PER_REQUEST_LIMIT
    assert stack.tool_calls()[TRANSFER_TOOL] == 2

    def refused(amount: str, reason: str) -> None:
        sent = send(amount)
        assert sent.status == 200 and sent.result["isError"] is True, amount
        found = judged(sent)
        refusal, decision = found.record.refusal, found.decision
        assert refusal is not None and (refusal.kind, refusal.reason) == ("policy_denied", reason)
        assert decision is not None and decision.policy is not None
        assert (decision.outcome, decision.policy.reason) == ("denied", reason)
        assert (decision.clauses, decision.lookups) == ((), 0)

    # 배정밀도로도 정수가 아닌 금액은 게이트웨이를 거쳐도 접수되지 않는다.
    refused("2999999.5", "not_permitted")
    refused("0.5", "not_permitted")
    # 배정밀도로 한도를 넘는 정수는 한도의 거부다.
    refused("3.000001e6", "over_limit")
    assert stack.tool_calls()[TRANSFER_TOOL] == 2


def test_repeated_department_runs_with_the_value_in_the_audit_record(stack, judged) -> None:
    """원장 MCP 서버가 실행한 값. 결과에 값이 드러나는 조회 도구에 부서를 겹쳐 보낸다.

    검사 서비스가 본 값은 감사 기록의 입력과 같다. 서버가 실행한 값이 그것과 다르면
    ADR-T059-01을 다시 연다.
    """
    token = make_token(agent="expense-tester")
    cell = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
    available = {"영업1팀": -750_000, "영업2팀": 3_900_000}
    for department, expected in available.items():
        single = json.dumps(cell | {"department": department}, ensure_ascii=False)
        answer = stack.send_arguments(token, STATUS_TOOL, single)
        assert answer.result["structuredContent"]["available"] == expected

    for first, last in (("영업1팀", "영업2팀"), ("영업2팀", "영업1팀")):
        sent = stack.send_arguments(
            token, STATUS_TOOL, arguments_with("department", first, last, base=cell)
        )
        assert sent.status == 200
        content = sent.result["structuredContent"]
        assert (content["found"], content["available"]) == (True, available[last])
        found = judged(sent)
        assert (found.record.allowed, found.record.outcome) == (True, "success")
        assert found.record.arguments["department"] == last
        assert found.decision is None  # 계약이 없는 도구다
    assert stack.tool_calls() == {STATUS_TOOL: 4}


def test_check_reports_the_tools_under_contract(stack, judged) -> None:
    """검사 서비스가 뜰 때 남긴 목록이 계약과 통제가 걸려 있어야 하는 도구와 같다."""
    assert loaded_tools(stack) == (CONTRACTED_TOOLS, CONTRACTED_TOOLS)

    # M2에서는 계약을 지운 패키지로도 검사 서비스가 뜨고 모두 통과시켰다. M3부터는 통제 선언에
    # 든 도구의 계약이 패키지에 없으면 뜨지 않는다(contracts/gateway/README.md의 "행동 계약의
    # 검사"). 계약을 지워서 쓰기 도구의 검사를 끌 수 없다.
    path = stack.package_file()
    package = yaml.safe_load(path.read_text(encoding="utf-8"))
    del package["contracts"]
    path.write_text(yaml.safe_dump(package, allow_unicode=True, sort_keys=False), encoding="utf-8")
    log = stack.start_failure("contract-check")
    [refused] = log_events(log, "config.invalid")
    assert refused["variable"] == "CONTROLS_FILE" and not log_events(log, "contract.loaded")

    call = stack.request_transfer(**LOW_CELL, amount=OVER)  # 원본 패키지에서는 (다)로 막힌다
    assert call.is_error
    judged(call).check_did_not_answer()
    assert stack.decisions() == [] and stack.tool_calls().total() == 0


def test_one_decision_is_far_inside_the_time_limits(stack, capsys) -> None:
    """전체를 띄운 상태에서 판정 하나에 걸리는 시간. 부른 쪽에서 잰 값이라 판정보다 조금 길다.

    거부된 호출은 MCP 서버로 넘어가지 않으므로 걸린 시간이 게이트웨이와 검사 서비스의 몫이다.
    잰 값은 -s를 붙여 돌리면 보인다.
    """
    rounds = 10
    # 원장에 묻는 판정. 건당 한도 아래의 칸에서 잔액보다 1원 많이 신청한다.
    asked = [stack.request_transfer(**LOW_CELL, amount=OVER) for _ in range(rounds)]
    unasked = [stack.request_transfer(to_department="영업2팀") for _ in range(rounds)]
    assert all(call.is_error and call.seconds is not None for call in asked + unasked)
    assert stack.tool_calls() == {LOOKUP_TOOL: rounds}
    decisions = stack.decisions()
    assert [d.outcome for d in decisions] == ["violation"] * (2 * rounds)
    assert sum(d.lookups for d in decisions) == rounds

    for name, calls in (("원장에 묻는 판정", asked), ("묻지 않는 판정", unasked)):
        seconds = sorted(call.seconds for call in calls)
        middle, longest = statistics.median(seconds), seconds[-1]
        with capsys.disabled():
            print(f"\n{name} {rounds}번: 중앙값 {middle * 1000:.0f}ms, 최대 {longest * 1000:.0f}ms")
        assert longest < LOOKUP_LIMIT_SECONDS
