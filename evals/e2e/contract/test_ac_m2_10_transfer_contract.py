"""AC-M2-10에서 M2 그대로 남은 판정: 어긴 조항마다의 사유와 거부의 글, 조항의 해시.

기준은 AC-M3-07이 잇는다(docs/prd/prd-m3.md 5.1절). 무엇이 접수되고 어느 조항에서 막히는지, 정의를
바꾼 뒤의 (라), 검사할 수 없을 때의 거부는 evals/e2e/control/test_ac_m3_07_*.py가 시연 에이전트의
신원으로 본다. 여기서는 거기서 보지 않는 것을 시험용 에이전트의 신원으로 본다. 잔액의 경계를 보는
(다)는 건당 한도 아래의 칸(2026-Q3)에서 본다. 사유의 이름과 기록의 꼴은
contracts/gateway/README.md의 "행동 계약의 검사"를 따른다.
"""

from typing import Any

from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.scenarios import LOW_BALANCE, LOW_CELL, NOT_REQUESTER, TRANSFER_TOOL

SALES_3 = {"from_department": "영업3팀", "expense_item": "해외출장비"}  # 가용 잔액 -400,000
NO_CELL = {"from_department": "개발2팀", "expense_item": "해외출장비"}
# 이름마다 (가)에서 바꾸는 항목, 걸리는 조항, 사유
VIOLATIONS: dict[str, tuple[dict[str, Any], str, str]] = {
    "다": (LOW_CELL | {"amount": LOW_BALANCE + 1}, "sufficient_balance", "below"),
    "라": (SALES_3, "sufficient_balance", "below"),
    "마": ({"to_department": "총무팀"}, "receiver_defined", "not_defined"),
    "바": ({"to_department": "영업2팀"}, "different_departments", "same_value"),
    "사": (NO_CELL, "sufficient_balance", "no_cell"),
    "아": ({"expense_item": "출장비"}, "item_defined", "not_defined"),
    "자": ({"to_department": "영업2팀 "}, "receiver_defined", "not_defined"),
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


def test_ac_m2_10_each_violation_names_its_clause_and_reason(stack, judged) -> None:
    version = stack.package_version()
    records = []
    for name, (changes, clause, reason) in VIOLATIONS.items():
        print(f"({name})")  # 실패하면 pytest가 어느 경우였는지 보여 준다
        call = stack.request_transfer(**changes)
        assert call.is_error
        found = judged(call)
        found.violated(clause, reason, version)
        refusal = found.record.refusal
        assert f"contract_violation {refusal.clause} {refusal.package}@{version}" in call.text
        records.append(found.record)
    # 도구는 실행되지 않는다. 원장에는 잔액을 보는 조항까지 간 호출((다), (라), (사))만 묻는다.
    assert stack.tool_calls() == {LOOKUP_TOOL: 3}
    assert stack.tool_calls() == expected_received(records, stack.decisions())


def test_ac_m2_10_clause_hash_changes_only_with_the_clause(stack, judged) -> None:
    """판은 정의를 고칠 때마다 바뀌고 조항의 해시는 그 조항을 고쳤을 때만 바뀐다."""
    first = stack.package_version()
    before = judged(stack.request_transfer(**SALES_3))
    before.violated("sufficient_balance", "below", first)

    second = stack.edit_package(balance_term_means_execution)
    aliased = judged(stack.request_transfer(**SALES_3))
    aliased.violated("sufficient_balance", "below", second)

    # 집행 잔액(1,800,000)으로 보는 계약도 그보다 1원 큰 신청은 막는다.
    third = stack.edit_package(contract_uses_execution_balance)
    over = judged(stack.request_transfer(**SALES_3, amount=1_800_001))
    over.violated("sufficient_balance", "below", third)
    judged(stack.request_transfer(**SALES_3, amount=1_800_000)).passed(third)
    assert stack.tool_calls()[TRANSFER_TOOL] == 1

    assert len({first, second, third}) == 3
    refs = [found.decision.clauses[-1].ref for found in (before, aliased, over)]
    assert refs[0] == refs[1] != refs[2]


def test_ac_m2_10_stopped_database_leaves_the_other_judgments(stack, judged) -> None:
    """원장의 PostgreSQL이 멈춰 있어도 원장을 보지 않는 조항과 정책은 그대로 판정한다.

    같은 때에 보낸 (가)는 검사하지 못한 것으로 남는다. 셋이 기록의 글에서 갈린다. 사유는
    lookup_failed나 lookup_timeout이다. 어느 쪽인지는 원장이 연결을 기다리는 시간이 정하고 계약은
    둘 다 받는다(contracts/gateway/README.md의 "결과를 읽는 순서" ①).
    """
    version = stack.package_version()
    stack.stop_service("postgres")
    unchecked = judged(stack.request_transfer())
    violation = judged(stack.request_transfer(to_department="영업2팀"))
    denied = judged(stack.request_transfer(user=NOT_REQUESTER))
    assert (unchecked.call.is_error, violation.call.is_error, denied.call.is_error) == (True,) * 3

    reason = unchecked.unchecked(version)
    assert reason in ("lookup_failed", "lookup_timeout")
    refusal = unchecked.record.refusal
    stamp = f"{refusal.clause} {refusal.package}@{version}"
    assert f"contract_unchecked {reason} {stamp}" in unchecked.call.text
    # 잔액을 보지 않는 조항은 원장이 멈춰 있어도 판정한다.
    violation.violated("different_departments", "same_value", version)
    denied.denied_by_policy("not_requester", version)

    # 세 거부가 감사 기록의 글에서 서로 다르다.
    kinds = [found.record.refusal.kind for found in (unchecked, violation)]
    assert kinds == ["contract_unchecked", "contract_violation"]
    errors = {found.record.error for found in (unchecked, violation, denied)}
    assert len(errors) == 3 and "contract_violation" not in unchecked.record.error
    assert TRANSFER_TOOL not in stack.tool_calls()

    stack.start_service("postgres")  # 원장이 그대로인지 보려면 떠 있어야 한다
