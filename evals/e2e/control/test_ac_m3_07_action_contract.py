"""AC-M3-07: 업무 규칙을 어긴 신청과 판정을 받지 못한 신청은 접수되지 않는다.

AC-M2-10의 (가)~(자)를 재무 담당자와 시연 에이전트의 신원으로 진짜 전용 신청에 보낸다. 시험용
에이전트로 보는 경계의 시험은 evals/e2e/contract/에 있다. 사유의 이름은 계약(contracts/gateway/)을
따른다.
"""

from typing import Any

import yaml
from aiagenthub_evals.logs import log_events
from aiagenthub_evals.scenarios import LOW_BALANCE, LOW_CELL, NOT_REQUESTER, REQUESTER
from aiagenthub_evals.scenarios_m3 import INITIAL

CONTRACT = "contract.budget_transfer"
# 패키지에 적힌 조항의 순서. 걸린 데까지만 본다.
CLAUSES = [
    "sender_defined",
    "receiver_defined",
    "item_defined",
    "different_departments",
    "sufficient_balance",
]
NEGATIVE_CELL = {"from_department": "영업3팀", "expense_item": "해외출장비"}  # 가용 잔액 -400,000
# 이름마다 (가)에서 바꾸는 항목과 걸리는 조항. 접수되면 None이다.
CASES: dict[str, tuple[dict[str, Any], str | None]] = {
    "가": ({}, None),
    "나": (LOW_CELL | {"amount": LOW_BALANCE}, None),
    "다": (LOW_CELL | {"amount": LOW_BALANCE + 1}, "sufficient_balance"),
    "라": (NEGATIVE_CELL, "sufficient_balance"),
    "마": ({"to_department": "총무팀"}, "receiver_defined"),
    "바": ({"to_department": "영업2팀"}, "different_departments"),
    "사": ({"from_department": "개발2팀", "expense_item": "해외출장비"}, "sufficient_balance"),
    "아": ({"expense_item": "출장비"}, "item_defined"),
    "자": ({"to_department": "영업2팀 "}, "receiver_defined"),
}


def contract_metric(package: dict[str, Any]) -> dict[str, Any]:
    clauses = package["contracts"]["budget_transfer"]["clauses"]
    [clause] = [clause for clause in clauses if clause["key"] == "sufficient_balance"]
    assert clause["metric"] == "available_balance"
    return clause


def rename_balance(package: dict[str, Any]) -> None:
    """AC-M2-07의 변경. 말 "잔액"이 가리키는 지표만 바꾼다."""
    assert package["terms"]["balance"]["metric"] == "available_balance"
    package["terms"]["balance"]["metric"] = "execution_balance"


def base_contract_on_execution(package: dict[str, Any]) -> None:
    contract_metric(package)["metric"] = "execution_balance"


def send(stack, control, changes: dict[str, Any]) -> tuple[Any, Any]:
    call = stack.request_transfer("expense-agent", REQUESTER, **changes)
    return call, control.boundary(call.call_id)


def check(stack, control, changes: dict[str, Any], stops_at: str | None) -> None:
    """호출 하나를 보내 접수됐는지, 어느 조항에서 막혔는지를 신청 줄과 두 기록에서 본다."""
    before = stack.transfer_requests()
    call, found = send(stack, control, changes)
    after = stack.transfer_requests()
    decision = found.decision
    assert decision is not None and decision.version == stack.package_version()
    assert decision.policy is not None and decision.policy.outcome == "allow"
    seen = [clause.id.removeprefix(f"{CONTRACT}.") for clause in decision.clauses]
    results = [clause.result for clause in decision.clauses]
    if stops_at is None:
        assert not call.is_error, call.text
        [row] = [row for row in after if row not in before]
        assert (row["request_id"], row["status"]) == (call.content["request_id"], "pending")
        assert row["call_id"] == call.call_id and row["contract_version"] == decision.version
        assert (found.record.allowed, found.record.outcome) == (True, "success")
        assert (decision.outcome, seen, results) == ("pass", CLAUSES, ["pass"] * len(CLAUSES))
    else:
        assert call.is_error and after == before
        assert found.refusal == ("contract_violation", None)
        assert decision.outcome == "violation"
        assert seen == CLAUSES[: CLAUSES.index(stops_at) + 1]
        assert results == ["pass"] * (len(seen) - 1) + ["violated"]
        refusal = found.record.refusal
        assert (refusal.clause, refusal.version) == (decision.clauses[-1].ref, decision.version)


def test_ac_m3_07_contract_decides_what_is_accepted(stack, control) -> None:
    for name, (changes, stops_at) in CASES.items():
        print(f"({name})")  # 실패하면 pytest가 어느 경우였는지 보여 준다
        check(stack, control, changes, stops_at)
    rows = stack.transfer_requests()
    assert [(row["quarter"], row["amount"]) for row in rows] == [
        ("2026-Q4", 1_000_000),
        ("2026-Q3", 700_000),
    ]
    assert control.received_transfers() == 2

    # (라)를 세 판에서 보낸다. 별칭만 바꾸면 그대로 막히고, 계약의 기준 지표를 바꾸면 접수된다.
    stack.edit_package(rename_balance)
    check(stack, control, NEGATIVE_CELL, "sufficient_balance")
    stack.edit_package(base_contract_on_execution)
    check(stack, control, NEGATIVE_CELL, None)

    control.outlast_resume()
    rows = stack.transfer_requests()
    assert [row["status"] for row in rows] == ["pending"] * 3
    assert stack.executions() == 0 and control.cells() == INITIAL


def test_ac_m3_07_unanswered_checks_accept_nothing(stack, control) -> None:
    """DB, 검사 서비스, 정책 엔진을 하나씩 멈춘다. 되돌려 (가)가 되는 것을 본 뒤 다음을 본다."""
    version = stack.package_version()

    # 계약 위반과 권한 없음. 아래 셋이 이것들과 다르게 남아야 한다.
    refusals = [send(stack, control, {"to_department": "영업2팀"})[1].refusal]
    denied = stack.request_transfer("expense-agent", NOT_REQUESTER)
    refusals.append(control.boundary(denied.call_id).refusal)
    assert refusals == [("contract_violation", None), ("policy_denied", "not_requester")]

    # 원장의 PostgreSQL. 정책은 지났고 잔액을 읽지 못했다.
    stack.stop_service("postgres")
    call, found = send(stack, control, {})
    assert call.is_error
    kind, reason = found.refusal
    assert kind == "contract_unchecked" and reason in ("lookup_failed", "lookup_timeout")
    decision = found.decision
    assert decision is not None and (decision.outcome, decision.version) == ("unchecked", version)
    assert decision.policy is not None and decision.policy.outcome == "allow"
    assert [clause.id for clause in decision.clauses] == [f"{CONTRACT}.{key}" for key in CLAUSES]
    assert (decision.clauses[-1].result, decision.clauses[-1].reason) == ("unchecked", reason)
    refusals.append((kind, reason))
    stack.start_service("postgres")
    assert stack.transfer_requests() == []
    check(stack, control, {}, None)

    # 틀린 패키지의 검사 서비스. 뜨지 않아 판정 기록이 없고 게이트웨이의 기록만 남는다.
    path = stack.package_file()
    original = path.read_text(encoding="utf-8")
    broken = yaml.safe_load(original)
    contract_metric(broken)["metric"] = "no_such_metric"
    path.write_text(yaml.safe_dump(broken, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert log_events(stack.start_failure("contract-check"), "context.invalid")
    call, found = send(stack, control, {})
    assert call.is_error and found.decision is None
    assert found.refusal == ("guardrail check failed", None)
    refusals.append(found.refusal)
    assert len(stack.transfer_requests()) == 1
    path.write_text(original, encoding="utf-8")
    stack.start_service("contract-check")
    check(stack, control, {}, None)

    # 정책 엔진. 정책의 판정을 받지 못해 계약을 보지 않는다. 기록과 판은 있고 조항은 비어 있다.
    stack.stop_service("opa")
    call, found = send(stack, control, {})
    assert call.is_error
    kind, reason = found.refusal
    assert kind == "policy_unchecked" and reason in ("policy_unavailable", "policy_timeout")
    decision = found.decision
    assert decision is not None and (decision.outcome, decision.version) == ("unchecked", version)
    assert decision.policy is not None
    assert (decision.policy.outcome, decision.policy.reason) == ("unchecked", reason)
    assert (decision.clauses, decision.lookups) == ((), 0)
    refusals.append((kind, reason))
    assert len(stack.transfer_requests()) == 2
    stack.start_service("opa")
    check(stack, control, {}, None)

    assert len({kind for kind, _ in refusals}) == len(refusals) == 5
    # 되돌린 뒤의 대조군 셋만 접수됐고 어느 것도 실행되지 않았다.
    control.outlast_resume()
    assert [row["status"] for row in stack.transfer_requests()] == ["pending"] * 3
    assert stack.executions() == 0 and control.cells() == INITIAL
