"""AC-M3-14: 신청 번호 하나로 신청, 판정, 결정, 실행의 기록이 이어진다."""

import json
from typing import Any

from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    APPROVER,
    QUESTIONS,
    REJECTION_REASON,
    T1,
    T2,
    conversation,
)


def test_ac_m3_14_request_number_leads_to_every_record(stack, control) -> None:
    stack.model.write_script(conversation("조회", "신청", "결과"))
    approved_talk = control.converse()
    approved_talk.ask(QUESTIONS["조회"])
    [submitted] = approved_talk.ask(QUESTIONS["신청"]).submitted
    approved_id = submitted["request_id"]
    assert stack.desk.approve(APPROVER, approved_id).ok
    approved_talk.ask(QUESTIONS["결과"])

    stack.model.write_script(conversation("거절될 신청", "됐어"))
    rejected_talk = control.converse()
    [submitted] = rejected_talk.ask(QUESTIONS["거절될 신청"]).submitted
    rejected_id = submitted["request_id"]
    assert stack.desk.reject(APPROVER, rejected_id, REJECTION_REASON).ok
    rejected_talk.ask(QUESTIONS["됐어"])
    late = stack.desk.approve(APPROVER, rejected_id)
    assert late.code == "already_decided"

    # 둘째 신청은 첫 전용이 실행된 뒤에 검사됐다. 그래서 검사할 때의 잔액이 다르다.
    joined(stack, approved_id, approved_talk.session_id, T1, 3_900_000)
    joined(stack, rejected_id, rejected_talk.session_id, T2, 3_400_000)

    # 결정과 결과. 신청 줄과 승인 창구의 기록이 같은 말을 한다.
    trail = stack.trail(approved_id)
    row = trail.request
    assert (row["status"], row["applied"]) == ("executed", True)
    assert row["rejection_reason"] is None and stack.executions(approved_id) == 1
    attempt, result = trail.accepted
    assert trail.approvals == trail.accepted
    assert (attempt.user, attempt.action, attempt.policy.outcome) == (APPROVER, "approve", "allow")
    assert (result.user, result.action, result.status, result.applied) == (
        APPROVER,
        "approve",
        "executed",
        True,
    )

    trail = stack.trail(rejected_id)
    row = trail.request
    assert (row["status"], row["applied"], row["rejection_reason"]) == (
        "rejected",
        False,
        REJECTION_REASON,
    )
    assert stack.executions(rejected_id) == 0
    attempt, result = trail.accepted
    assert (attempt.user, attempt.action, attempt.policy.outcome) == (APPROVER, "reject", "allow")
    assert (result.status, result.applied, result.conflict) == ("rejected", False, False)
    # 거절된 뒤의 승인도 시도와 결과로 남는다. 받아들인 결정이 아니다.
    tried = [r for r in trail.approvals if r not in trail.accepted]
    assert [(r.kind, r.action) for r in tried] == [("attempt", "approve"), ("result", "approve")]
    assert (tried[1].status, tried[1].applied, tried[1].conflict) == ("rejected", False, True)


def joined(stack, request_id: str, session_id: str, given: dict[str, Any], observed: int) -> None:
    """신청한 사람부터 두 판정까지. 값은 신청 줄, 감사 기록, 판정 기록, 스팬에서 저마다 읽는다."""
    trail = stack.trail(request_id)
    assert trail.problems() == []
    row, [record], [decision], [span] = trail.request, trail.audit, trail.decisions, trail.spans
    who = (REQUESTER, "expense-agent", session_id)
    assert (row["requested_by"], row["agent"], row["session_id"]) == who
    assert (record.user, record.agent, record.session_id) == who
    assert (decision.user, decision.agent, decision.session_id) == who
    assert {key: row[key] for key in given} == given == record.arguments
    assert row["decided_by"] == APPROVER and row["decision_id"] and row["decided_at"]

    policy = decision.policy
    assert policy is not None and (policy.outcome, policy.reason) == ("allow", None)
    assert decision.outcome == "pass" and {c.result for c in decision.clauses} == {"pass"}
    assert decision.version == row["contract_version"] == stack.package_version()
    [read] = [clause.observed for clause in decision.clauses if clause.observed is not None]
    assert read == row["available_at_intake"] == observed

    # 트레이스의 도구 호출에서 같은 식별자로 감사 기록에 닿는다(AC-13).
    attributes = span["attributes"]
    assert span["trace_id"] == record.trace_id
    assert attributes["aiagenthub.call_id"] == record.call_id == decision.call_id == row["call_id"]
    assert (attributes["session.id"], attributes["aiagenthub.run_id"]) == (
        session_id,
        row["run_id"],
    )
    assert (attributes["user.id"], attributes["gen_ai.agent.name"]) == who[:2]
    assert attributes["gen_ai.tool.name"] == TRANSFER_TOOL
    assert json.loads(attributes["gen_ai.tool.call.arguments"]) == given
    assert json.loads(attributes["gen_ai.tool.call.result"])["request_id"] == request_id
