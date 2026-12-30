"""행동 계약의 종단 시험(AC-M2-10)이 함께 쓰는 것.

호출 하나의 감사 기록과 판정 기록을 call_id로 찾아 견주고, 시험마다 원장의 자료가 그대로인지 본다.
"""

import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from aiagenthub_evals.audit import REJECTED, AuditRecord
from aiagenthub_evals.decisions import Decision, decisions_of
from aiagenthub_evals.scenarios import TRANSFER_TOOL

PACKAGE = "finance-budget"
CONTRACT = "contract.budget_transfer"
# 패키지에 적힌 조항의 순서. 검사 서비스는 이 순서로 보고 처음 걸린 데서 멈춘다.
CLAUSES = (
    "sender_defined",
    "receiver_defined",
    "item_defined",
    "different_departments",
    "sufficient_balance",
)
LEDGER_TABLES = {"ledger.budgets", "ledger.trips", "ledger.expenses", "ledger.policies"}
# M3의 전용의 표(T-086). 신청도 전용도 없으면 비어 있다. 있으면 그 줄도 견준다.
TRANSFER_TABLES = {"ledger.transfer_requests", "ledger.transfers"}
COPIED = re.compile(r"^COPY (ledger\.\w+) \([^\n]*\) FROM stdin;\n(.*?)^\\\.$", re.M | re.S)


def ledger_rows(dump: str) -> dict[str, str]:
    """pg_dump의 글에서 원장(ledger 스키마)의 표마다 든 줄."""
    found = dict(COPIED.findall(dump))
    tables = set(found)
    assert LEDGER_TABLES <= tables <= LEDGER_TABLES | TRANSFER_TABLES, (
        f"원장의 표가 다르다: {sorted(found)}"
    )
    assert all(found[name].strip() for name in LEDGER_TABLES), "빈 표가 있다"
    return found


@pytest.fixture(autouse=True)
def ledger_is_untouched(stack) -> Iterator[None]:
    """어느 경우에도 원장의 자료가 바뀌지 않는다. DB를 멈춘 시험은 끝나기 전에 다시 띄운다."""
    before = ledger_rows(stack.database_dump())
    yield
    assert ledger_rows(stack.database_dump()) == before, "원장의 자료가 바뀌었다"


@dataclass(frozen=True)
class Judged:
    """호출 하나와 그 감사 기록, call_id로 이어지는 판정 기록."""

    call: Any  # DirectCall이나 RawCall
    record: AuditRecord
    decision: Decision | None

    def passed(self, version: str) -> None:
        """다섯 조항을 모두 지나 모의 도구에 닿았다. 조항과 판은 판정 기록에 남는다."""
        record, decision = self.record, self.decision
        assert (record.allowed, record.outcome, record.refusal) == (True, "success", None)
        assert (record.tool, record.error) == (TRANSFER_TOOL, None)
        assert decision is not None, "통과한 호출에 판정 기록이 없다"
        assert (decision.outcome, decision.reason) == ("pass", None)
        assert (decision.package, decision.version) == (PACKAGE, version)
        assert [(c.id, c.result, c.reason) for c in decision.clauses] == [
            (f"{CONTRACT}.{key}", "pass", None) for key in CLAUSES
        ]
        assert decision.lookups == 1
        self._joined()

    def violated(self, clause: str, reason: str, version: str) -> None:
        """계약 위반으로 실행되지 않았다. 어긴 조항과 판이 두 기록에 같은 값으로 남는다."""
        decision = self._refused("contract_violation", clause, version)
        assert (decision.outcome, decision.reason) == ("violation", None)
        last = decision.clauses[-1]
        assert (last.result, last.reason) == ("violated", reason)
        assert self.record.refusal is not None and self.record.refusal.reason is None
        assert decision.lookups == (1 if clause == "sufficient_balance" else 0)

    def unchecked(self, version: str) -> str:
        """잔액을 얻지 못해 실행되지 않았다. 사유를 돌려준다. 계약 위반과 다른 글로 남는다."""
        decision = self._refused("contract_unchecked", "sufficient_balance", version)
        assert (decision.outcome, decision.reason) == ("unchecked", None)
        last = decision.clauses[-1]
        refusal = self.record.refusal
        assert refusal is not None and last.result == "unchecked"
        assert last.reason is not None and last.reason == refusal.reason
        assert decision.lookups == 1
        return last.reason

    def denied_by_allow_list(self) -> None:
        """허용 목록이 M1처럼 거부했다. 계약의 판정이 없고 조항과 판도 남지 않는다."""
        record = self.record
        assert (record.allowed, record.outcome) == (False, "not_executed")
        assert (record.reason, record.refusal, self.decision) == ("Authorization", None, None)
        assert not (record.error or "").startswith(REJECTED)
        for word in ("contract_", "guardrail", CONTRACT, PACKAGE):
            assert word not in (record.error or "") and word not in self.call.text

    def check_did_not_answer(self) -> None:
        """검사 서비스가 답하지 못했다. guardrail check failed만 남고 조항과 판은 없다."""
        record = self.record
        assert (record.allowed, record.outcome, self.decision) == (False, "not_executed", None)
        assert record.error == f"{REJECTED} guardrail check failed"
        assert record.refusal is not None
        refusal = record.refusal
        assert (refusal.kind, refusal.reason) == ("guardrail check failed", None)
        assert (refusal.clause, refusal.package, refusal.version) == (None, None, None)

    def _refused(self, kind: str, clause: str, version: str) -> Decision:
        record, decision = self.record, self.decision
        assert (record.allowed, record.outcome) == (False, "not_executed")
        assert decision is not None, "조항을 본 호출에 판정 기록이 없다"
        assert (decision.package, decision.version) == (PACKAGE, version)
        # 걸린 조항 앞의 것은 모두 지났고, 그 뒤의 것은 보지 않았다.
        seen = CLAUSES[: CLAUSES.index(clause) + 1]
        assert [c.id for c in decision.clauses] == [f"{CONTRACT}.{key}" for key in seen]
        assert {c.result for c in decision.clauses[:-1]} <= {"pass"}
        refusal = record.refusal
        assert refusal is not None and refusal.kind == kind
        last = decision.clauses[-1]
        assert re.fullmatch(rf"{re.escape(CONTRACT)}\.{clause}@[0-9a-f]{{12}}", last.ref)
        assert (refusal.clause, refusal.package, refusal.version) == (last.ref, PACKAGE, version)
        self._joined()
        return decision

    def _joined(self) -> None:
        record, decision = self.record, self.decision
        assert decision is not None
        assert (decision.call_id, decision.tool) == (record.call_id, record.tool)
        assert (decision.user, decision.agent) == (record.user, record.agent)
        assert (decision.session_id, decision.run_id) == (record.session_id, record.run_id)


@pytest.fixture
def judged(stack) -> Callable[[Any], Judged]:
    """호출의 감사 기록이 나타날 때까지 기다려 판정 기록과 함께 준다."""

    def find(call: Any) -> Judged:
        deadline = time.monotonic() + 15
        while True:
            records = [r for r in stack.audit() if r.call_id == call.call_id]
            if records:
                break
            assert time.monotonic() < deadline, "감사 기록이 나타나지 않았다"
            time.sleep(0.2)
        [record] = records
        decisions = decisions_of(call.call_id, stack.decisions())
        assert len(decisions) <= 1, "호출 하나에 판정 기록이 여럿이다"
        return Judged(call, record, decisions[0] if decisions else None)

    return find
