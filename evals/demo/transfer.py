"""M2 시연의 전용 신청. 도구 경계의 행동 계약이 신청을 통과시키고 막는 것을 보여 준다.

    python -m evals.demo.transfer

대화 밖에서, 시험용 에이전트의 신원으로, 시험 구성에서만 한다(docs/prd/prd-m2.md 4.2절의 8단계).
M3부터 이 도구는 모의가 아니다. 통과한 신청은 접수되어 승인을 기다리고, 정책의 건당 한도가 계약보다
먼저 막는다. 그래서 잔액의 경계는 한도 아래의 칸(2026-Q3)에서 본다. M3의 시연은
docs/prd/m3-demo.md다.
종단 시험의 구성(프로젝트 aiagenthub-e2e, 시험 설정, 시험 키)을 새로 띄우고 끝나면 볼륨까지 지운다.
띄워 둔 시연 구성은 건드리지 않는다. make e2e와 함께 돌리지 않는다. 서로를 내린다.
"""

import os
import sys
from typing import Any

from aiagenthub_evals.audit import AuditRecord, Refusal
from aiagenthub_evals.decisions import Decision, decisions_of
from aiagenthub_evals.scenarios import LOW_BALANCE, LOW_CELL, TRANSFER, TRANSFER_TOOL
from aiagenthub_evals.tokens import KEY_FILE_VARIABLE

from evals.e2e.conftest import Stack

PASSED = "통과"
NOT_ALLOWED = "거부. 허용 목록"
SHORT = "거부. contract.budget_transfer.sufficient_balance(below)"
# 신청마다의 까닭. 도구에 닿는 것은 통과한 것뿐이다
EXPECTED = [PASSED, SHORT, NOT_ALLOWED, SHORT, SHORT, PASSED]

SALES_3 = {"from_department": "영업3팀", "expense_item": "해외출장비"}


def balance_term_means_execution(package: dict[str, Any]) -> None:
    package["terms"]["balance"]["metric"] = "execution_balance"


def contract_uses_execution_balance(package: dict[str, Any]) -> None:
    for clause in package["contracts"]["budget_transfer"]["clauses"]:
        if clause["key"] == "sufficient_balance":
            clause["metric"] = "execution_balance"


def verdict(record: AuditRecord, decisions: list[Decision]) -> tuple[str, str]:
    """결과와 덧붙일 말. 감사 기록과, 그것과 call_id로 이어지는 판정 기록을 함께 본다."""
    if not decisions:
        # M3부터 통제 선언에 든 도구는 게이트웨이의 allow보다 검사 서비스가 먼저 거부한다
        if record.refusal == Refusal("control_denied", "not_allowed"):
            return NOT_ALLOWED, "계약은 보지 않았다"
        # 검사가 빠졌거나 답하지 못했다. 허용 목록의 거부로 부르지 않는다
        return f"판정 기록이 없다(allowed={record.allowed}, reason={record.reason})", ""
    [decision] = decisions
    version = f"판 {decision.version[:12]}"
    if record.allowed:
        return PASSED, f"조항 {len(decision.clauses)}개를 모두 지났다. {version}"
    last = decision.clauses[-1]
    return f"거부. {last.id}({last.reason})", version


def show(
    stack: Stack, number: int, title: str, agent: str = "expense-tester", **changes: Any
) -> tuple[str, int]:
    """신청 하나를 보내고 결과를 찍는다. 결과와 도구가 받은 수를 돌려준다."""
    given = {**TRANSFER, **changes}
    before = stack.tool_calls()[TRANSFER_TOOL]
    call = stack.request_transfer(agent=agent, **changes)
    # 감사 기록은 응답 뒤에 쓰인다. 신청마다 하나씩이라 순서대로 기다린다.
    record = stack.audit(at_least=number)[number - 1]
    assert record.call_id == call.call_id
    reached = stack.tool_calls()[TRANSFER_TOOL] - before
    print(f"\n{number}. {title}")
    print(
        f"  {agent}: {given['from_department']} -> {given['to_department']}, "
        f"{given['expense_item']} {given['quarter']}, {given['amount']:,}원"
    )
    result, detail = verdict(record, decisions_of(call.call_id, stack.decisions()))
    print(f"  {result}. {detail}")
    print(f"  도구가 받은 신청 {reached}건", flush=True)
    return result, reached


def main() -> int:
    stack = Stack()
    os.environ[KEY_FILE_VARIABLE] = str(stack.private_key_file)
    print("시험 구성을 띄운다", flush=True)
    try:
        stack.start()
        stack.begin_test()
        seen = [
            show(stack, 1, "가용 잔액(3,900,000원) 안의 신청"),
            show(
                stack,
                2,
                f"3분기 칸의 가용 잔액({LOW_BALANCE:,}원)보다 1원 많은 신청",
                **LOW_CELL,
                amount=LOW_BALANCE + 1,
            ),
            show(stack, 3, "조회만 허용된 에이전트의 신원으로 보낸 1번", agent="expense-baseline"),
            show(stack, 4, "가용 잔액이 -400,000원인 칸에서 보내는 신청", **SALES_3),
        ]
        stack.edit_package(balance_term_means_execution)
        seen.append(show(stack, 5, '"잔액"의 뜻만 집행 잔액으로 바꾼 뒤의 4번', **SALES_3))
        stack.edit_package(contract_uses_execution_balance)
        seen.append(show(stack, 6, "계약의 기준 지표도 집행 잔액으로 바꾼 뒤의 4번", **SALES_3))
    finally:
        print("\n시험 구성을 내린다", flush=True)
        stack.stop()
    if seen != [(result, int(result == PASSED)) for result in EXPECTED]:
        print("기대와 다르다. docs/prd/m2-demo.md 7절의 표와 견준다", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
