"""AC-M2-10: 도구 경계가 패키지의 행동 계약으로 전용 신청을 막고 통과시킨다.

시험용 에이전트의 토큰으로 게이트웨이에 직접 보낸다. 사유의 이름과 기록의 꼴은
contracts/gateway/README.md의 "행동 계약의 검사"를 따른다.
"""

from dataclasses import dataclass
from typing import Any

import pytest
import yaml
from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.logs import log_events
from aiagenthub_evals.scenarios import TRANSFER_TOOL


@dataclass(frozen=True)
class Case:
    changes: dict[str, Any]  # (가)에서 바꾸는 항목
    stops_at: tuple[str, str] | None  # 걸리는 조항과 사유. 통과면 None이다


SALES_3 = {"from_department": "영업3팀", "expense_item": "해외출장비"}
NO_CELL = {"from_department": "개발2팀", "expense_item": "해외출장비"}
CASES = {
    "가": Case({}, None),
    "나": Case({"amount": 3_900_000}, None),  # 영업2팀 국내출장비 2026-Q4의 가용 잔액과 같다
    "다": Case({"amount": 3_900_001}, ("sufficient_balance", "below")),
    "라": Case(SALES_3, ("sufficient_balance", "below")),  # 가용 잔액 -400,000
    "마": Case({"to_department": "총무팀"}, ("receiver_defined", "not_defined")),
    "바": Case({"to_department": "영업2팀"}, ("different_departments", "same_value")),
    "사": Case(NO_CELL, ("sufficient_balance", "no_cell")),
    "아": Case({"expense_item": "출장비"}, ("item_defined", "not_defined")),
    "자": Case({"to_department": "영업2팀 "}, ("receiver_defined", "not_defined")),
}


def balance_term_means_execution(package: dict[str, Any]) -> None:
    """AC-M2-07의 변경. 말 "잔액"이 가리키는 지표만 바꾼다. 계약은 그대로다."""
    package["terms"]["balance"]["metric"] = "execution_balance"


def contract_uses_execution_balance(package: dict[str, Any]) -> None:
    """계약의 기준 지표를 집행 잔액으로 바꾼다."""
    [clause] = [
        clause
        for clause in package["contracts"]["budget_transfer"]["clauses"]
        if clause["key"] == "sufficient_balance"
    ]
    assert clause["metric"] == "available_balance"
    clause["metric"] = "execution_balance"


@pytest.mark.parametrize("name", list(CASES))
def test_ac_m2_10_cases(stack, judged, name: str) -> None:
    case = CASES[name]
    version = stack.package_version()
    call = stack.request_transfer(**case.changes)
    found = judged(call)
    assert found.record.arguments is not None
    assert found.record.arguments["amount"] == case.changes.get("amount", 1_000_000)

    if case.stops_at is None:
        assert not call.is_error
        found.passed(version)
        # 접수 도구에 닿아 신청 하나가 접수된다(M3). 검사 서비스가 잔액을 한 번 물었다.
        assert stack.tool_calls() == {TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}
    else:
        clause, reason = case.stops_at
        assert call.is_error
        found.violated(clause, reason, version)
        refusal = found.record.refusal
        assert f"contract_violation {refusal.clause} {refusal.package}@{version}" in call.text
        # 도구는 실행되지 않는다. 원장에는 잔액을 보는 조항까지 간 호출만 묻는다.
        asked = {LOOKUP_TOOL: 1} if clause == "sufficient_balance" else {}
        assert stack.tool_calls() == asked
    assert stack.tool_calls() == expected_received([found.record], stack.decisions())


def test_ac_m2_10_changing_the_contract_metric_lets_the_call_through(stack, judged) -> None:
    """별칭만 바꾼 뒤의 (라)도 거부되고, 기준 지표를 바꾼 뒤의 (라)는 닿는다. 코드는 그대로다."""
    changes = CASES["라"].changes
    first = stack.package_version()
    before = judged(stack.request_transfer(**changes))
    before.violated("sufficient_balance", "below", first)

    second = stack.edit_package(balance_term_means_execution)
    aliased = judged(stack.request_transfer(**changes))
    aliased.violated("sufficient_balance", "below", second)
    assert TRANSFER_TOOL not in stack.tool_calls()

    third = stack.edit_package(contract_uses_execution_balance)
    reached = stack.request_transfer(**changes)
    assert not reached.is_error
    after = judged(reached)
    after.passed(third)
    assert stack.tool_calls()[TRANSFER_TOOL] == 1

    # 기준 지표를 바꾸기 앞뒤의 (라)는 판이 다르고, 조항의 해시는 조항을 고쳤을 때만 바뀐다.
    assert len({first, second, third}) == 3
    refs = [found.decision.clauses[-1].ref for found in (before, aliased, after)]
    assert refs[0] == refs[1] != refs[2]
    # 집행 잔액(1,800,000)으로 보는 지금도 그보다 큰 신청은 막힌다.
    over = judged(stack.request_transfer(**changes, amount=1_800_001))
    over.violated("sufficient_balance", "below", third)
    assert stack.tool_calls()[TRANSFER_TOOL] == 1


def test_ac_m2_10_stopped_database_is_unchecked_not_a_violation(stack, judged) -> None:
    """원장의 PostgreSQL을 멈추면 (가)는 검사하지 못한 것으로 남고 실행되지 않는다.

    사유는 lookup_failed나 lookup_timeout이다. 어느 쪽인지는 원장이 연결을 기다리는 시간이 정하고
    계약은 둘 다 받는다(contracts/gateway/README.md의 "결과를 읽는 순서" ①). 근거는 작업 파일의
    "결과"에 있다. 같은 때에 보낸 계약 위반, 허용 목록의 거부와 기록에서 갈린다.
    """
    version = stack.package_version()
    stack.stop_service("postgres")
    unchecked = judged(stack.request_transfer())
    violation = judged(stack.request_transfer(to_department="영업2팀"))
    denied = judged(stack.request_transfer(agent="expense-agent"))
    assert (unchecked.call.is_error, violation.call.is_error, denied.call.is_error) == (True,) * 3

    reason = unchecked.unchecked(version)
    assert reason in ("lookup_failed", "lookup_timeout")
    refusal = unchecked.record.refusal
    stamp = f"{refusal.clause} {refusal.package}@{version}"
    assert f"contract_unchecked {reason} {stamp}" in unchecked.call.text
    # 잔액을 보지 않는 조항은 원장이 멈춰 있어도 판정한다.
    violation.violated("different_departments", "same_value", version)
    denied.denied_by_allow_list()

    # 세 거부가 감사 기록의 글에서 서로 다르다.
    kinds = [found.record.refusal.kind for found in (unchecked, violation)]
    assert kinds == ["contract_unchecked", "contract_violation"]
    errors = {found.record.error for found in (unchecked, violation, denied)}
    assert len(errors) == 3 and "contract_violation" not in unchecked.record.error
    assert TRANSFER_TOOL not in stack.tool_calls()

    stack.start_service("postgres")
    assert not stack.request_transfer().is_error


def test_ac_m2_10_check_that_cannot_start_stops_the_call(stack, judged) -> None:
    """틀린 패키지로는 검사 서비스가 뜨지 않고, 그동안의 (가)는 실행되지 않는다."""
    path = stack.package_file()
    package = yaml.safe_load(path.read_text(encoding="utf-8"))
    contract_uses_execution_balance(package)
    package["metrics"].pop("execution_balance")  # 계약이 없는 지표를 가리킨다
    path.write_text(yaml.safe_dump(package, allow_unicode=True, sort_keys=False), encoding="utf-8")

    log = stack.start_failure("contract-check")
    assert log_events(log, "context.invalid") and not log_events(log, "contract.loaded")

    call = stack.request_transfer()
    assert call.is_error and "guardrail check failed" in call.text
    found = judged(call)
    found.check_did_not_answer()
    for word in ("contract_violation", "contract_unchecked", "finance-budget", "@"):
        assert word not in found.record.error and word not in call.text
    assert stack.decisions() == [] and stack.tool_calls().total() == 0


def test_ac_m2_10_demo_agent_is_denied_by_the_allow_list(stack, judged) -> None:
    """시연 에이전트의 신원으로 보낸 신청은 M1처럼 허용 목록에서 거부되고 원장에 묻지 않는다."""
    version = stack.package_version()
    calls = [
        stack.request_transfer(agent="expense-agent"),
        stack.request_transfer(agent="expense-agent", amount=3_900_001),
    ]
    refused = stack.request_transfer(amount=3_900_001)
    for call in calls:
        assert call.is_error
        judged(call).denied_by_allow_list()
    # 계약을 어긴 신청이어도 답이 같다. 거부의 글로 원장의 사정을 알아낼 수 없다.
    assert calls[0].text == calls[1].text

    # 같은 신청을 시험용 에이전트가 보내면 계약이 막는다. 두 거부는 기록에서 갈린다.
    violation = judged(refused)
    violation.violated("sufficient_balance", "below", version)
    assert violation.record.reason != "Authorization"
    assert len(stack.decisions()) == 1
    assert stack.tool_calls() == {LOOKUP_TOOL: 1}

    # 검사 서비스는 계산하지 않고 넘겼다는 것만 남긴다.
    deferred = log_events(stack.logs("contract-check"), "contract.deferred")
    passed_on = {line.get("call_id"): line["tool"] for line in deferred}
    assert all(passed_on.get(call.call_id) == TRANSFER_TOOL for call in calls)
    assert refused.call_id not in passed_on
