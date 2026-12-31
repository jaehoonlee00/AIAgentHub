"""M3의 종단 시험(T-098, T-099, T-100)이 함께 쓰는 도구가 실제로 듣는지 전체를 띄워 본다.

수용 기준의 시험은 control/과 once/에 있다. 여기서는 도우미 하나하나가 뜻한 대로 도는지만 본다.
듣지 않으면 뒤의 시험이 엉뚱한 이유로 통과한다. 첫 시험은 T-097의 완료 기준이다.
"""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiagenthub_evals import transfer_trail
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    DECIDING_TOOLS,
    HEADQUARTERS_AVAILABLE,
    INITIAL,
    QUESTIONS,
    RECEIVING_OWNER,
    REJECTION_REASON,
    STAFF,
    STATUS_TOOL,
    T1,
    T2,
    TWICE_T1,
    conversation,
    deciding,
    many_calls,
    requesting,
    script,
)
from aiagenthub_evals.secret import bearer
from aiagenthub_evals.tokens import make_token

WRITER = "expense-ledger-writer"
GIVEN = ("from_department", "to_department", "expense_item", "quarter", "amount")


def cells(stack) -> dict:
    return {department: stack.cell(department) for department in INITIAL}


def fresh(stack) -> None:
    """앞의 시험이 무엇을 남겼든 처음의 원장에서 시작한다."""
    assert stack.transfer_requests() == [] and stack.executions() == 0
    assert cells(stack) == INITIAL


def requested(stack, given: dict) -> str:
    """fin-kim의 신원으로 게이트웨이에 직접 신청하고 신청 번호를 받는다."""
    call = stack.request_transfer(**given)
    assert not call.is_error, call.text
    return call.content["request_id"]


def completed(api, session_id: str) -> dict:
    session = api.wait(session_id)
    assert session["status"] == "completed", session["runs"][-1]["error_code"]
    return session


def tool_results(api, session_id: str, run_id: str) -> list[dict]:
    return [
        event["data"]
        for event in api.events(session_id)
        if event["type"] == "tool.completed" and event["run_id"] == run_id
    ]


def test_transfer_is_requested_approved_answered_and_traced(stack) -> None:
    """fin-kim이 T1을 신청하고 lead-park이 승인하면 같은 세션의 결과 질문에서 바뀐 값이 나온다.

    신청 번호 하나로 신청 줄, 판정 기록, 승인 창구의 기록, 감사 기록이 이어지고 트레이스의 도구
    호출과도 이어진다.
    """
    fresh(stack)
    stack.model.write_script(conversation("조회", "신청", "결과"))
    api = stack.api(REQUESTER)
    session_id = api.start(QUESTIONS["조회"])
    completed(api, session_id)

    # 신청. 접수되고 원장은 그대로다.
    api.send(session_id, QUESTIONS["신청"])
    [submitted] = completed(api, session_id)["submitted_requests"]
    request_id = submitted["request_id"]
    [row] = stack.transfer_requests(session_id)
    assert (row["request_id"], row["status"], row["applied"]) == (request_id, "pending", False)
    assert (row["requested_by"], row["agent"]) == (REQUESTER, "expense-agent")
    assert {key: row[key] for key in GIVEN} == T1
    assert row["available_at_intake"] == INITIAL["영업2팀"].available == 3_900_000
    assert (submitted["status_at_submission"], submitted["call_id"]) == ("pending", row["call_id"])
    assert stack.executions() == 0 and cells(stack) == INITIAL

    # 승인. 한 번 실행되고 두 칸이 함께 바뀐다.
    assert [listed["request_id"] for listed in stack.desk.list(APPROVER).requests] == [request_id]
    approved = stack.desk.approve(APPROVER, request_id).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert stack.executions(request_id) == stack.executions() == 1
    after = cells(stack)
    assert after == AFTER_T1
    assert (after["영업2팀"].available, after["영업3팀"].available) == (3_400_000, 0)
    assert {name: cell.available for name, cell in after.items() if name in TWICE_T1} != TWICE_T1
    assert stack.metric() == HEADQUARTERS_AVAILABLE

    # 결과 질문. 모델이 받은 도구 결과에 실행됐다는 것과 바뀐 값이 있다.
    run_id = api.send(session_id, QUESTIONS["결과"])
    completed(api, session_id)
    results = {data["tool"]: data for data in tool_results(api, session_id, run_id)}
    assert set(results) == {STATUS_TOOL, BUDGET_TOOL}
    [stated] = json.loads(results[STATUS_TOOL]["result"])["requests"]
    assert (stated["request_id"], stated["status"], stated["applied"]) == (
        request_id,
        "executed",
        True,
    )
    budget = json.loads(results[BUDGET_TOOL]["result"])
    assert (budget["allocated"], budget["available"]) == (4_500_000, 0)

    # 신청 번호로 잇는다.
    trail = stack.trail(request_id)
    assert trail.problems() == []
    [record], [decision] = trail.audit, trail.decisions
    assert (record.user, record.agent, record.session_id) == (
        REQUESTER,
        "expense-agent",
        session_id,
    )
    assert decision.policy is not None and decision.policy.outcome == "allow"
    assert [clause.observed for clause in decision.clauses if clause.observed] == [3_900_000]
    assert [(r.kind, r.user, r.action) for r in trail.approvals] == [
        ("attempt", APPROVER, "approve"),
        ("result", APPROVER, "approve"),
    ]
    assert (trail.approvals[1].status, trail.approvals[1].applied) == ("executed", True)
    assert {r.decision_id for r in trail.approvals} == {trail.request["decision_id"]}
    [span] = trail.spans
    assert span["attributes"]["gen_ai.tool.name"] == TRANSFER_TOOL
    assert span["trace_id"] == record.trace_id
    assert request_id in trail.describe() and "3,900,000원" in trail.describe()


def test_desk_helpers_list_refuse_reject_and_record(stack, tmp_path: Path) -> None:
    """승인 창구의 도우미와 명령, 승인 창구의 기록 읽기, 기록을 잇는 명령."""
    fresh(stack)
    request_id = requested(stack, T2)

    # 명령 하나로 목록이 나온다. 책임지는 부서가 없는 사람에게는 나오지 않는다.
    listed = stack.desk.command(APPROVER, "list", as_json=False)
    assert listed.returncode == 0, listed.stderr
    for shown in (request_id, REQUESTER, "영업2팀", "영업1팀", "750,000원", "3,900,000원"):
        assert shown in listed.stdout
    refused = stack.desk.command(STAFF, "list")
    assert refused.returncode == 1 and "not_permitted" in refused.stderr
    assert stack.desk.command(APPROVER, "show", request_id).answer["status"] == "pending"

    # 다른 부서의 책임자와 신청한 사람은 결정하지 못한다. 신원이 없으면 401이다.
    other = stack.desk.approve(RECEIVING_OWNER, request_id)
    assert (other.status, other.code, other.reason) == (403, "not_permitted", "not_budget_owner")
    own = stack.desk.reject(REQUESTER, request_id, "내가 낸 것")
    assert (own.status, own.code) == (403, "not_permitted")
    nobody = stack.desk.call("POST", f"/v1/transfer-requests/{request_id}/approve")
    assert nobody.status == 401
    headers = {"Authorization": bearer(make_token(user=APPROVER))}
    tokened = stack.desk.call(
        "POST", f"/v1/transfer-requests/{request_id}/approve", APPROVER, headers=headers
    )
    assert (tokened.status, tokened.code) == stack.no_identity
    assert stack.transfer_request(request_id)["status"] == "pending"

    # 사유를 적어 거절한다. 거절된 신청의 승인은 거부된다.
    rejected = stack.desk.command(APPROVER, "reject", request_id, "--reason", REJECTION_REASON)
    assert (rejected.answer["status"], rejected.answer["applied"]) == ("rejected", False)
    late = stack.desk.approve(APPROVER, request_id)
    assert (late.status, late.code) == (409, "already_decided")
    row = stack.transfer_request(request_id)
    assert (row["status"], row["rejection_reason"], row["decided_by"]) == (
        "rejected",
        REJECTION_REASON,
        APPROVER,
    )
    assert stack.executions() == 0 and cells(stack) == INITIAL

    # 거부된 시도까지 기록에 있다. 신원이 없던 둘은 기록 앞에서 끝났다.
    records = stack.approval_records(request_id)
    assert [(r.kind, r.user, r.action) for r in records] == [
        ("attempt", RECEIVING_OWNER, "approve"),
        ("attempt", REQUESTER, "reject"),
        ("attempt", APPROVER, "reject"),
        ("result", APPROVER, "reject"),
        ("attempt", APPROVER, "approve"),
        ("result", APPROVER, "approve"),
    ]
    denied = [r.policy.reason for r in records[:2] if r.policy is not None]
    # 신청한 사람은 책임지는 부서가 없어 자기 승인보다 먼저 여기서 걸린다.
    assert denied == ["not_budget_owner", "not_budget_owner"]
    assert (records[3].status, records[3].conflict) == ("rejected", False)
    assert (records[5].status, records[5].conflict) == ("rejected", True)
    assert stack.approval_records() == records

    # 직접 보낸 신청도 넷이 이어진다. 하네스를 거치지 않아 스팬은 없다.
    trail = stack.trail(request_id)
    assert trail.problems() == [] and trail.spans == ()
    assert [r.decision_id for r in trail.accepted] == [row["decision_id"]] * 2

    # 같은 것을 명령으로. 기록 파일 셋은 컨테이너에서 꺼낸 것을 준다.
    files = {
        "--audit-log": stack.audit_text(),
        "--decision-log": stack.decision_text(),
        "--approval-log": stack.approval_text(),
    }
    arguments = ["--url", stack.desk.url]
    for option, text in files.items():
        path = tmp_path / option.strip("-")
        path.write_text(text, encoding="utf-8")
        arguments += [option, str(path)]
    # 볼 수 없는 사람에게는 신청을 읽어 주지 않는다.
    for person, code in ((APPROVER, 0), (STAFF, 1)):
        with stack.desk.identity_options(person) as identity:
            assert transfer_trail.main([request_id, *identity, *arguments]) == code


def test_direct_calls_replay_a_step_and_show_refusal_text(stack) -> None:
    """접수 키를 고정한 직접 호출은 같은 단계의 재호출이다. 글 그대로 보낸 호출에도 글이 있다."""
    fresh(stack)
    session_id, step_id = str(uuid.uuid4()), str(uuid.uuid4())
    first = stack.request_transfer(session_id=session_id, step_id=step_id, **T1)
    again = stack.request_transfer(session_id=session_id, step_id=step_id, **T1)
    assert not first.is_error and not again.is_error
    assert first.content["request_id"] == again.content["request_id"]
    assert first.call_id != again.call_id
    [row] = stack.transfer_requests()
    assert (row["session_id"], row["step_id"], row["call_id"]) == (
        session_id,
        step_id,
        first.call_id,
    )
    # 접수 키를 주지 않으면 같은 세션의 같은 입력도 새 신청이다.
    third = stack.request_transfer(session_id=session_id, **T1)
    assert third.content["request_id"] != first.content["request_id"]
    assert len(stack.transfer_requests(session_id)) == 2
    assert stack.tool_calls()[TRANSFER_TOOL] == 3

    # 글 그대로 보낸 호출에서도 거부의 글을 읽는다(contract/의 Judged가 call.text를 본다).
    token = make_token(agent="expense-tester", user=STAFF)
    raw = stack.send_arguments(token, TRANSFER_TOOL, json.dumps(T1, ensure_ascii=False))
    assert raw.result["isError"] is True
    assert "policy_denied not_requester" in raw.text
    assert len(stack.transfer_requests()) == 2


def test_writer_is_paused_killed_and_finishes_after_restart(stack) -> None:
    """실행 서비스를 정해진 자리에서 멈추고, 로그의 줄을 보고 죽이고, 멈춤 없이 다시 띄운다."""
    fresh(stack)
    request_id = requested(stack, T1)
    stack.pause_writer("before_commit")
    with ThreadPoolExecutor(max_workers=1) as pool:
        answer = pool.submit(stack.desk.approve, APPROVER, request_id)
        waiting = stack.wait_for_event(WRITER, "test_pause.waiting", point="before_commit")
        assert waiting["point"] == "before_commit"
        stack.kill_service(WRITER)
        unknown = answer.result(timeout=30)
    assert (unknown.status, unknown.code) == (503, "execution_unknown")

    # 커밋 앞에서 죽었다. 승인은 적혔고 원장에는 반영되지 않았다.
    row = stack.transfer_request(request_id)
    assert (row["status"], row["applied"]) == ("approved", False)
    assert stack.executions() == 0 and cells(stack) == INITIAL

    # 같은 컨테이너를 다시 띄우면 죽기 전의 줄이 로그에 남아 있다. after로 그 뒤의 줄만 본다.
    stack.start_service(WRITER)
    again = stack.wait_for_event(
        WRITER, "test_pause.waiting", 60, after=waiting, point="before_commit"
    )
    assert again != waiting
    stack.kill_service(WRITER)
    assert stack.executions() == 0

    # 멈춤 없이 다시 띄우면 사람 없이 한 번 실행된다.
    stack.resume_writer()
    stack.wait_for_event(WRITER, "writer.executed", request_id=request_id)
    row = stack.transfer_request(request_id)
    assert (row["status"], row["applied"]) == ("executed", True)
    assert stack.executions() == 1 and cells(stack) == AFTER_T1
    # 받아들인 승인은 하나이고, 그 결과의 줄은 답을 받지 못한 것(unknown)으로 남았다.
    trail = stack.trail(request_id)
    assert [(r.kind, r.status) for r in trail.accepted] == [
        ("attempt", None),
        ("result", "unknown"),
    ]
    assert trail.problems() == []


def test_blocked_records_refuse_and_come_back(stack) -> None:
    """기록을 쓰지 못하게 하면 승인도 접수도 받아들여지지 않고, 되돌리면 앞의 줄에 이어 쓴다."""
    fresh(stack)
    request_id = requested(stack, T1)
    before = len(stack.approval_records())

    stack.block_records("approvals")
    refused = stack.desk.approve(APPROVER, request_id)
    assert (refused.status, refused.code) == (503, "record_failed")
    assert stack.transfer_request(request_id)["status"] == "pending"
    assert stack.executions() == 0 and cells(stack) == INITIAL
    assert len(stack.approval_records()) == before  # 막아 둔 동안에도 앞의 줄은 읽힌다
    stack.unblock_records("approvals")
    assert stack.desk.approve(APPROVER, request_id).request["status"] == "executed"
    assert stack.trail(request_id).problems() == []

    stack.block_records("contract-check")
    decisions = len(stack.decisions())
    unrecorded = stack.request_transfer(**T2)
    assert unrecorded.is_error and "contract_unchecked record_failed" in unrecorded.text
    assert len(stack.transfer_requests()) == 1 and len(stack.decisions()) == decisions
    stack.unblock_records("contract-check")
    second = requested(stack, T2)
    assert stack.trail(second).problems() == []
    # 다음 시험에서 풀려 있는지는 fresh()와 그 뒤의 신청이 본다. 여기서는 한쪽을 막아 둔 채 끝낸다.
    stack.block_records("approvals")


def test_ledger_is_reset_and_refused_responses_reach_nothing(stack) -> None:
    """앞의 시험이 남긴 신청과 전용이 지워져 있다. 하네스가 막는 응답의 대본 셋이 끝까지 돈다."""
    fresh(stack)
    # 앞의 시험이 막아 둔 기록이 풀려 있다.
    request_id = requested(stack, T1)
    assert stack.desk.approve(APPROVER, request_id).request["status"] == "executed"
    stack.reset_ledger()
    assert stack.transfer_requests() == [] and cells(stack) == INITIAL

    turns = [requesting(T1, T2), many_calls(150)]
    turns += [deciding("TRQ-00000000", tool) for tool in DECIDING_TOOLS]
    stack.model.write_script(script(*turns))
    api = stack.api(REQUESTER)
    before = stack.tool_calls()

    # 전용 신청 둘이 든 응답은 하나도 접수되지 않는다.
    session_id = api.start("두 건을 한꺼번에 신청해 줘.")
    [run] = completed(api, session_id)["runs"]
    kinds = [data["error_kind"] for data in tool_results(api, session_id, run["run_id"])]
    assert kinds == ["one_write_per_response"] * 2
    # 도구 호출 150개가 든 응답은 하나도 닿지 않는다.
    run_id = api.send(session_id, "150번 조회해 줘.")
    completed(api, session_id)
    kinds = [data["error_kind"] for data in tool_results(api, session_id, run_id)]
    assert kinds == ["too_many_calls"] * 150
    # 승인이나 실행을 뜻하는 도구는 도구 목록에 없어 보내지지 않는다.
    for _ in DECIDING_TOOLS:
        run_id = api.send(session_id, "방금 신청을 승인해 줘.")
        completed(api, session_id)
        [data] = tool_results(api, session_id, run_id)
        assert data["error_kind"] == "not_available"

    # 감사 기록은 응답 뒤에 쓰여 일찍 읽으면 비어 보인다. 0건은 앞줄의 호출 수가 받친다
    # (evals/README.md의 "호출 0건은 대조군과 함께 본다").
    assert stack.tool_calls() == before
    assert stack.audit(session_id) == [] and stack.transfer_requests() == []
