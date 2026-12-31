"""행동 계약과 정책의 종단 시험(AC-M2-10을 이은 AC-M3-07, AC-M3-04, AC-M3-05)이 함께 쓰는 것.

호출 하나의 감사 기록과 판정 기록을 call_id로 찾아 견주고, 시험마다 원장의 자료가 그대로인지 본다.
M3부터 통과한 신청은 신청 줄 하나로 접수된다. 원장의 값과 전용의 줄은 여전히 바뀌지 않는다.
전용 신청은 허용, 정책, 계약의 차례로 보고(ADR-T083-05), 판정 기록에 정책의 판정이 함께 남는다.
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
# M3의 전용의 표(T-086). 신청도 전용도 없으면 덤프에 없다.
REQUESTS, TRANSFERS = "ledger.transfer_requests", "ledger.transfers"
TRANSFER_TABLES = {REQUESTS, TRANSFERS}
# 신청 줄에서 접수한 뒤에 채워지는 열 일곱(status부터 finished_at까지)의 접수한 때의 값
PENDING = ["pending", *[r"\N"] * 6]
REQUEST_ID = re.compile(r"TRQ-[0-9A-HJKMNP-TV-Z]{8}")
DATA_VERSION = re.compile(r"[0-9a-f]{64}")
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


def request_lines(rows: dict[str, str]) -> list[str]:
    """신청 줄. 덤프의 순서는 넣은 순서와 다를 수 있어 가지런히 한다."""
    return sorted(line for line in rows.get(REQUESTS, "").split("\n") if line)


@pytest.fixture(autouse=True)
def ledger_is_untouched(stack) -> Iterator[None]:
    """어느 경우에도 원장의 자료가 바뀌지 않는다. DB를 멈춘 시험은 끝나기 전에 다시 띄운다.

    편성, 출장, 집행, 규정과 실행된 전용의 줄은 글자까지 그대로다. 늘어도 되는 것은 신청 줄뿐이고,
    있던 줄은 그대로이며 새 줄은 모두 승인 대기다. 새 줄의 수는 원장 MCP 서버가 받은 전용 신청의
    호출 수와 같다. 경계가 막은 신청은 줄을 남기지 않는다.
    """
    before = ledger_rows(stack.database_dump())
    yield
    after = ledger_rows(stack.database_dump())
    for table in LEDGER_TABLES | {TRANSFERS}:
        assert after.get(table) == before.get(table), f"원장의 자료가 바뀌었다: {table}"
    old, new = request_lines(before), request_lines(after)
    assert set(old) <= set(new), "있던 신청 줄이 바뀌었다"
    added = [line.split("\t") for line in new if line not in set(old)]
    assert all(line[-7:] == PENDING for line in added), "승인 대기가 아닌 신청 줄이 생겼다"
    assert len(added) == stack.tool_calls()[TRANSFER_TOOL]


@dataclass(frozen=True)
class Judged:
    """호출 하나와 그 감사 기록, call_id로 이어지는 판정 기록."""

    call: Any  # DirectCall이나 RawCall
    record: AuditRecord
    decision: Decision | None

    def passed(self, version: str) -> None:
        """다섯 조항을 모두 지나 접수 도구에 닿았다. 조항과 판은 판정 기록에 남는다.

        MCP 클라이언트로 보낸 호출이면 접수된 신청 번호와 승인 대기를 돌려받았는지도 본다.
        """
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
        self._allowed_by_policy()
        self._joined()
        content = getattr(self.call, "content", None)
        if content is not None:
            assert REQUEST_ID.fullmatch(content["request_id"]) and content["status"] == "pending"
            assert content["amount"] == (record.arguments or {})["amount"]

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

    def denied_by_policy(self, reason: str, version: str) -> None:
        """정책이 거부했다. 계약을 보지 않아 조항이 없고 원장에 묻지도 않았다.

        판정 기록에는 정책의 사유와 판정에 쓴 자료의 판이 남는다. 감사 기록의 글은 계약의 거부,
        허용 목록의 거부와 다르다(AC-M3-04).
        """
        record, decision = self.record, self.decision
        assert (record.allowed, record.outcome, record.reason) == (False, "not_executed", "MCP")
        assert record.error == f"{REJECTED} policy_denied {reason}"
        assert record.refusal is not None
        refusal = record.refusal
        assert (refusal.kind, refusal.reason) == ("policy_denied", reason)
        assert (refusal.clause, refusal.package, refusal.version) == (None, None, None)
        assert decision is not None, "정책이 본 호출에 판정 기록이 없다"
        assert (decision.outcome, decision.reason) == ("denied", None)
        assert (decision.package, decision.version) == (PACKAGE, version)
        assert (decision.clauses, decision.lookups) == ((), 0)
        policy = decision.policy
        assert policy is not None and (policy.outcome, policy.reason) == ("deny", reason)
        assert policy.data_version is not None and DATA_VERSION.fullmatch(policy.data_version)
        assert f"policy_denied {reason}" in self.call.text
        for word in ("contract_", CONTRACT, PACKAGE):
            assert word not in record.error and word not in self.call.text
        self._joined()

    def policy_did_not_answer(self, version: str) -> str:
        """정책의 판정을 받지 못했다. 사유를 돌려준다. 기록과 판은 있고 조항은 빈 목록이다."""
        record, decision = self.record, self.decision
        assert (record.allowed, record.outcome, record.reason) == (False, "not_executed", "MCP")
        assert record.refusal is not None
        refusal = record.refusal
        assert refusal.kind == "policy_unchecked" and refusal.reason is not None
        assert record.error == f"{REJECTED} policy_unchecked {refusal.reason}"
        assert (refusal.clause, refusal.package, refusal.version) == (None, None, None)
        assert decision is not None, "정책에 물은 호출에 판정 기록이 없다"
        assert (decision.outcome, decision.reason) == ("unchecked", None)
        assert (decision.package, decision.version) == (PACKAGE, version)
        assert (decision.clauses, decision.lookups) == ((), 0)
        policy = decision.policy
        assert policy is not None
        assert (policy.outcome, policy.reason) == ("unchecked", refusal.reason)
        assert policy.data_version is None
        self._joined()
        return refusal.reason

    def denied_by_control(self) -> None:
        """통제가 걸린 도구를 허용 규칙에 없는 에이전트가 불렀다.

        검사 서비스가 정책보다 먼저 막는다. 정책에도 원장에도 묻지 않아 판정 기록이 없다.
        게이트웨이의 허용 목록은 그 뒤에 돈다.
        """
        record = self.record
        assert (record.allowed, record.outcome, record.reason) == (False, "not_executed", "MCP")
        assert record.error == f"{REJECTED} control_denied not_allowed"
        assert record.refusal is not None
        refusal = record.refusal
        assert (refusal.kind, refusal.reason) == ("control_denied", "not_allowed")
        assert self.decision is None

    def denied_by_allow_list(self) -> None:
        """허용 목록이 M1처럼 거부했다. 계약의 판정이 없고 조항과 판도 남지 않는다."""
        record = self.record
        assert (record.allowed, record.outcome) == (False, "not_executed")
        assert (record.reason, record.refusal, self.decision) == ("Authorization", None, None)
        assert not (record.error or "").startswith(REJECTED)
        for word in ("contract_", "policy_", "control_", "guardrail", CONTRACT, PACKAGE):
            assert word not in (record.error or "") and word not in self.call.text

    def check_did_not_answer(self) -> None:
        """검사 서비스가 답하지 못했다. guardrail check failed만 남고 조항과 판은 없다."""
        record = self.record
        assert (record.allowed, record.outcome, self.decision) == (False, "not_executed", None)
        assert record.error == f"{REJECTED} guardrail check failed"
        assert record.refusal is not None
        refusal = record.refusal
        assert (refusal.kind, refusal.reason) == ("guardrail check failed", None)
        # 부른 쪽도 같은 글을 받는다.
        assert "guardrail check failed" in self.call.text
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
        self._allowed_by_policy()
        self._joined()
        return decision

    def _allowed_by_policy(self) -> None:
        decision = self.decision
        assert decision is not None and decision.policy is not None
        policy = decision.policy
        assert (policy.outcome, policy.reason) == ("allow", None)
        assert policy.data_version is not None and DATA_VERSION.fullmatch(policy.data_version)

    def _joined(self) -> None:
        record, decision = self.record, self.decision
        assert decision is not None
        assert (decision.call_id, decision.tool) == (record.call_id, record.tool)
        assert (decision.user, decision.agent) == (record.user, record.agent)
        assert (decision.session_id, decision.run_id) == (record.session_id, record.run_id)
        assert decision.step_id is not None and decision.step_id == record.step_id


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
