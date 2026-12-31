"""승인 창구의 도우미, 승인 창구의 기록 읽기, 신청 번호로 기록을 잇는 도우미와 명령."""

import copy
import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_evals import transfer_trail
from aiagenthub_evals.approvals import ApprovalDesk, read_approval_records, records_of
from aiagenthub_evals.audit import read_audit
from aiagenthub_evals.contracts import ROOT
from aiagenthub_evals.decisions import read_decisions
from aiagenthub_evals.serving import running
from aiagenthub_evals.transfer_trail import trail_of
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

REQUEST_ID = "TRQ-7K2M9QXA"
DECISION_ID = "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1b01"
TRACE_ID = "0af7651916cd43dd8448eb211c80319c"
# 계약의 예. 통과한 fin-kim의 신청 하나와, 그 신청의 승인 시도들이다.
[PASSED] = [
    example
    for example in json.loads(
        (ROOT / "contracts/gateway/contract-decision.schema.json").read_text(encoding="utf-8")
    )["examples"]
    if example["outcome"] == "pass" and "policy" in example
]
APPROVALS = json.loads(
    (ROOT / "contracts/approvals/approval-record.schema.json").read_text(encoding="utf-8")
)["examples"]
GIVEN = {
    "from_department": "영업2팀",
    "to_department": "영업3팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 500_000,
}
AUDIT = {
    "time": "2026-12-30T09:30:00.200Z",
    "scope": "request",
    "trace.id": TRACE_ID,
    "audit.user": PASSED["user"],
    "audit.agent": PASSED["agent"],
    "audit.session_id": PASSED["session_id"],
    "audit.run_id": PASSED["run_id"],
    "audit.call_id": PASSED["call_id"],
    "audit.step_id": PASSED["step_id"],
    "audit.method": "tools/call",
    "audit.tool": "request_budget_transfer",
    "audit.arguments": GIVEN,
    "audit.is_error": False,
}
# 승인 창구가 보여 주는 신청(contracts/approvals/openapi.yaml의 TransferRequest). 실행된 뒤다.
REQUEST: dict[str, Any] = {
    "request_id": REQUEST_ID,
    "status": "executed",
    "requested_by": PASSED["user"],
    "agent": PASSED["agent"],
    "session_id": PASSED["session_id"],
    "run_id": PASSED["run_id"],
    "call_id": PASSED["call_id"],
    **GIVEN,
    "available_at_intake": 3_900_000,
    "contract_package": PASSED["package"],
    "contract_version": PASSED["version"],
    "requested_at": "2026-12-30T09:30:00.150Z",
    "decided_by": "lead-park",
    "decided_at": "2026-12-30T01:00:00.200Z",
    "decision_id": DECISION_ID,
    "rejection_reason": None,
    "failure_reason": None,
    "applied": True,
}
SPAN = {
    "trace_id": TRACE_ID,
    "name": "execute_tool request_budget_transfer",
    "attributes": {"aiagenthub.call_id": PASSED["call_id"]},
}


PENDING = {
    **REQUEST,
    "status": "pending",
    "decided_by": None,
    "decided_at": None,
    "decision_id": None,
    "applied": False,
}
WAITING_RESULT = {**APPROVALS[1], "status": "approved", "applied": False}
DENIED_ID = APPROVALS[2]["decision_id"]
OTHER_ID = "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1b0f"
# 실행된 신청에 다른 결정의 거절이 충돌 없이 받아들여졌다고 적힌 기록
OTHER_REJECTION = [
    {**APPROVALS[0], "decision_id": OTHER_ID, "action": "reject"},
    {
        **APPROVALS[1],
        "decision_id": OTHER_ID,
        "action": "reject",
        "status": "rejected",
        "applied": False,
    },
]


def lines(*records: dict[str, Any]) -> str:
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)


def trail(
    request: dict[str, Any] | None = None,
    audit: list[dict[str, Any]] | None = None,
    decisions: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> transfer_trail.Trail:
    """예 그대로면 빠진 데 없이 이어진다. 인자로 한 곳씩 어긋나게 한다."""
    return trail_of(
        REQUEST if request is None else request,
        audit=read_audit(lines(*([AUDIT] if audit is None else audit))),
        decisions=read_decisions(lines(*([PASSED] if decisions is None else decisions))),
        approvals=read_approval_records(lines(*(APPROVALS if approvals is None else approvals))),
        spans=[SPAN, {**SPAN, "attributes": {"aiagenthub.call_id": "다른 호출"}}],
    )


def changed(record: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {**copy.deepcopy(record), **fields}


def test_approval_records_are_read_and_joined() -> None:
    records = read_approval_records(lines(*APPROVALS))
    assert [r.kind for r in records[:3]] == ["attempt", "result", "attempt"]
    allowed, result, denied = records[:3]
    assert allowed.policy is not None and allowed.policy.outcome == "allow"
    assert (allowed.status, allowed.applied, allowed.conflict) == (None, None, False)
    assert (result.policy, result.status, result.applied) == (None, "executed", True)
    assert result.decision_id == allowed.decision_id == DECISION_ID
    assert denied.policy is not None
    assert (denied.user, denied.policy.reason) == ("lead-yoon", "not_budget_owner")
    other = changed(APPROVALS[0], request_id="TRQ-00000000")
    joined = records_of(REQUEST_ID, read_approval_records(lines(*APPROVALS, other)))
    assert joined == records
    conflicts = [r for r in read_approval_records(lines(changed(APPROVALS[1], conflict=True)))]
    assert [r.conflict for r in conflicts] == [True]


def test_approval_records_report_broken_lines() -> None:
    # 아직 쓰는 중인 마지막 줄은 다음에 읽는다.
    assert len(read_approval_records(lines(APPROVALS[0]) + '{"kind": "att')) == 1
    assert read_approval_records("") == []
    with pytest.raises(ValueError, match="2번째 줄"):
        read_approval_records(lines(APPROVALS[0], changed(APPROVALS[1], status="done")))
    # 시도의 줄에 결과의 항목이 섞이면 계약과 다르다.
    with pytest.raises(ValueError, match="1번째 줄"):
        read_approval_records(lines(changed(APPROVALS[0], applied=True)))


def test_consistent_records_are_joined_without_problems() -> None:
    joined = trail()
    assert joined.problems() == []
    assert (len(joined.audit), len(joined.decisions)) == (1, 1)
    assert len(joined.approvals) == len(APPROVALS)  # 거부된 시도도 신청 번호로 이어진다
    assert [(r.kind, r.decision_id) for r in joined.accepted] == [
        ("attempt", DECISION_ID),
        ("result", DECISION_ID),
    ]
    assert joined.spans == (SPAN,)
    shown = joined.describe()
    for text in (REQUEST_ID, "fin-kim", "lead-park", "영업2팀 -> 영업3팀", "500,000원", "executed"):
        assert text in shown
    assert "3,900,000원" in shown and "not_budget_owner" in shown and TRACE_ID in shown
    # 신청 줄을 DB에서 읽었으면 접수 키도 견준다.
    assert trail(changed(REQUEST, step_id=PASSED["step_id"])).problems() == []


def test_pending_and_rejected_requests_are_joined() -> None:
    pending = changed(
        REQUEST, status="pending", decided_by=None, decided_at=None, decision_id=None, applied=False
    )
    refused_only = [record for record in APPROVALS if record["decision_id"] != DECISION_ID]
    waiting = trail(pending, approvals=refused_only)
    assert waiting.problems() == [] and waiting.accepted == ()
    assert trail(pending, approvals=[]).problems() == []

    reject = [
        changed(APPROVALS[0], action="reject"),
        changed(APPROVALS[1], action="reject", status="rejected", applied=False),
    ]
    rejected = changed(REQUEST, status="rejected", rejection_reason="다음 분기에", applied=False)
    assert trail(rejected, approvals=reject).problems() == []
    assert "'다음 분기에'" in trail(rejected, approvals=reject).describe()
    # 결과는 결정한 때의 값이다. 답을 받지 못했거나 승인만 적힌 뒤에 실행이 끝났어도 맞는다.
    for status, applied in (("unknown", None), ("approved", False)):
        late = [APPROVALS[0], changed(APPROVALS[1], status=status, applied=applied)]
        assert trail(approvals=late).problems() == []
    # 실행된 신청을 다시 승인하면 지금의 신청이 그대로 오고, 거절하면 충돌이다.
    again = [
        *APPROVALS[:2],
        changed(APPROVALS[0], decision_id=OTHER_ID),
        changed(APPROVALS[1], decision_id=OTHER_ID),
        changed(OTHER_REJECTION[0], decision_id=DECISION_ID[:-1] + "9"),
        changed(APPROVALS[1], decision_id=DECISION_ID[:-1] + "9", action="reject", conflict=True),
    ]
    assert trail(approvals=again).problems() == []
    # 반대로 끝난 신청의 결정이 실행 서비스에 닿지 못하면 앞서 읽은 값이 충돌 없이 적힌다.
    unreached = [
        *APPROVALS[:2],
        OTHER_REJECTION[0],
        changed(APPROVALS[1], decision_id=OTHER_ID, action="reject"),
    ]
    assert trail(approvals=unreached).problems() == []
    # 응답을 받기 전에 부른 쪽이 끊긴 접수는 감사 기록에 unknown으로 남는다. 어긋난 것이 아니다.
    unknown = {key: value for key, value in AUDIT.items() if key != "audit.is_error"}
    assert trail(audit=[changed(unknown, reason="DownstreamDisconnect")]).problems() == []


@pytest.mark.parametrize(
    ("given", "problem"),
    [
        ({"audit": []}, "감사 기록이 0건"),
        ({"audit": [AUDIT, AUDIT]}, "감사 기록이 2건"),
        ({"audit": [changed(AUDIT, **{"audit.call_id": DECISION_ID})]}, "감사 기록이 0건"),
        ({"audit": [changed(AUDIT, **{"audit.is_error": True})]}, "접수된 호출이 아니다"),
        (
            {"audit": [changed(AUDIT, reason="Authorization", error="denied")]},
            "접수된 호출이 아니다",
        ),
        ({"audit": [changed(AUDIT, **{"audit.tool": "get_budget_status"})]}, "감사 기록의 도구"),
        ({"audit": [changed(AUDIT, **{"audit.user": "staff-jung"})]}, "감사 기록의 신원"),
        (
            {"audit": [changed(AUDIT, **{"audit.arguments": {**GIVEN, "amount": 500_001}})]},
            "입력이 신청 줄과 다르다: amount",
        ),
        ({"request": changed(REQUEST, step_id=DECISION_ID)}, "감사 기록의 접수 키"),
        ({"decisions": []}, "판정 기록이 0건"),
        ({"decisions": [PASSED, PASSED]}, "판정 기록이 2건"),
        (
            {"decisions": [changed(PASSED, session_id=DECISION_ID)]},
            "판정 기록의 신원이 신청 줄과 다르다: session_id",
        ),
        ({"decisions": [changed(PASSED, version="0" * 64)]}, "계약의 판이 신청 줄의 판과 다르다"),
        ({"decisions": [changed(PASSED, step_id=DECISION_ID)]}, "판정 기록의 접수 키"),
        ({"request": changed(REQUEST, applied=False)}, "원장의 반영(False)이 어긋난다"),
        ({"request": changed(REQUEST, status="approved")}, "원장의 반영(True)이 어긋난다"),
        ({"approvals": []}, "받아들인 결정의 시도가 승인 창구의 기록에 없다"),
        ({"approvals": APPROVALS[1:]}, "시도의 줄이 없는 결과"),
        ({"approvals": [APPROVALS[0], *APPROVALS[2:]]}, "결과가 승인 창구의 기록에 0줄"),
        ({"request": changed(REQUEST, decided_by="lead-choi")}, "결정한 사람이 신청 줄과 다르다"),
        (
            {"request": changed(REQUEST, status="rejected", applied=False, rejection_reason="x")},
            "결정(approve)이 상태(rejected)와 어긋난다",
        ),
        (
            {"request": changed(REQUEST, decision_id=APPROVALS[2]["decision_id"])},
            "정책의 허용이 없다",
        ),
        # 결과의 줄이 신청 줄, 시도의 줄과 다른 말을 한다
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], status="failed", applied=False)]},
            "상태(failed)가 신청 줄(executed)과 어긋난다",
        ),
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], user="lead-choi")]},
            "사람이나 결정이 시도의 줄과 다르다",
        ),
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], conflict=True)]},
            "받아들여지지 않았다고 한다",
        ),
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], status="rejected", applied=False)]},
            "그 결정(approve)과 어긋난다",
        ),
        (
            {"request": PENDING, "approvals": APPROVALS[:2]},
            "원장에 반영됐다는데 신청 줄은 아니다",
        ),
        (
            {"request": PENDING, "approvals": APPROVALS[:2]},
            "상태(executed)가 신청 줄(pending)과 어긋난다",
        ),
        (
            {"request": changed(PENDING, decided_by="lead-park")},
            "승인 대기인 신청 줄에 결정이 적혀 있다",
        ),
        ({"request": changed(REQUEST, decided_by="fin-kim")}, "신청한 사람이 결정했다"),
        (
            {"approvals": [*APPROVALS, changed(APPROVALS[1], decision_id=DENIED_ID)]},
            "정책이 허용하지 않은 시도에 달려 있다",
        ),
        (
            {"approvals": [*APPROVALS[:2], *OTHER_REJECTION]},
            "상태(rejected)가 신청 줄(executed)과 어긋난다",
        ),
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], status="pending", applied=False)]},
            "받아들여지지 않았다고 한다(pending)",
        ),
        (
            {
                "request": changed(REQUEST, status="rejected", applied=False),
                "approvals": [APPROVALS[0], WAITING_RESULT],
            },
            "상태(approved)가 신청 줄(rejected)과 어긋난다",
        ),
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], applied=False)]},
            "상태(executed)와 반영(False)이 어긋난다",
        ),
        (
            {"approvals": [APPROVALS[0], changed(APPROVALS[1], status="approved")]},
            "상태(approved)와 반영(True)이 어긋난다",
        ),
        ({"approvals": [APPROVALS[0], *APPROVALS]}, "같은 decision_id의 시도가 두 줄 이상이다"),
    ],
)
def test_each_broken_link_is_reported(given: dict[str, Any], problem: str) -> None:
    problems = trail(**given).problems()
    assert any(problem in found for found in problems), problems


def test_decisions_that_did_not_pass_are_reported() -> None:
    # 계약에 맞는 다른 판정(정책의 거부)을 같은 call_id로 두면 통과가 아닌 것으로 알린다.
    denied = json.loads(
        (ROOT / "contracts/gateway/contract-decision.schema.json").read_text(encoding="utf-8")
    )["examples"][4]
    assert denied["outcome"] == "denied"
    same_call = changed(denied, call_id=PASSED["call_id"], user=PASSED["user"])
    problems = trail(decisions=[same_call]).problems()
    assert any("통과가 아니다(denied)" in found for found in problems)
    assert any("정책의 허용이 없다" in found for found in problems)


@pytest.fixture
def desk() -> Iterator[tuple[ApprovalDesk, list[dict[str, Any]]]]:
    """승인 창구의 자리에 선 가짜. lead-park에게만 답하고 받은 요청을 적는다."""
    received: list[dict[str, Any]] = []

    async def answer(request: Request) -> JSONResponse:
        body = await request.body()
        received.append(
            {
                "method": request.method,
                "path": request.url.path,
                "query": request.url.query,
                "user": request.headers.get("x-user-id"),
                "authorization": request.headers.get("authorization"),
                "body": json.loads(body) if body else None,
            }
        )
        if request.headers.get("x-user-id") != "lead-park":
            problem = {"code": "not_permitted", "reason": "not_budget_owner", "title": "거부"}
            return JSONResponse(problem, 403, media_type="application/problem+json")
        if request.url.path == "/v1/transfer-requests":
            return JSONResponse({"requests": [REQUEST]})
        return JSONResponse(REQUEST)

    routes = [
        Route("/v1/transfer-requests", answer, methods=["GET"]),
        Route("/v1/transfer-requests/{request_id}", answer, methods=["GET"]),
        Route("/v1/transfer-requests/{request_id}/{action}", answer, methods=["POST"]),
    ]
    with running(Starlette(routes=routes)) as url:
        yield ApprovalDesk(url + "/"), received


def test_desk_calls_follow_the_contract(desk: tuple[ApprovalDesk, list[dict[str, Any]]]) -> None:
    client, received = desk
    assert client.list("lead-park").requests == [REQUEST]
    assert client.list("lead-park", "executed").ok
    assert client.show("lead-park", REQUEST_ID).request == REQUEST
    assert client.approve("lead-park", REQUEST_ID).request["status"] == "executed"
    assert client.reject("lead-park", REQUEST_ID, "다음 분기에").ok
    refused = client.approve("lead-yoon", REQUEST_ID)
    assert (refused.ok, refused.status, refused.code, refused.reason) == (
        False,
        403,
        "not_permitted",
        "not_budget_owner",
    )
    assert refused.problem == "403 not_permitted not_budget_owner"
    with pytest.raises(AssertionError, match="403 not_permitted"):
        _ = refused.request
    with pytest.raises(AssertionError):
        _ = client.show("lead-park", REQUEST_ID).requests
    # 신원 없이, 또는 다른 헤더를 실어 보낼 수 있다.
    client.call("GET", "/v1/transfer-requests", headers={"Authorization": "Bearer token"})
    path = f"/v1/transfer-requests/{REQUEST_ID}"
    sent = [(r["method"], r["path"], r["query"], r["user"], r["body"]) for r in received]
    assert sent == [
        ("GET", "/v1/transfer-requests", "", "lead-park", None),
        ("GET", "/v1/transfer-requests", "status=executed", "lead-park", None),
        ("GET", path, "", "lead-park", None),
        ("POST", f"{path}/approve", "", "lead-park", None),
        ("POST", f"{path}/reject", "", "lead-park", {"reason": "다음 분기에"}),
        ("POST", f"{path}/approve", "", "lead-yoon", None),
        ("GET", path, "", "lead-park", None),
        ("GET", "/v1/transfer-requests", "", None, None),
    ]
    assert received[-1]["authorization"] is not None and received[0]["authorization"] is None


def test_desk_command_is_the_approvers_command(
    desk: tuple[ApprovalDesk, list[dict[str, Any]]],
) -> None:
    client, received = desk
    shown = client.command("lead-park", "show", REQUEST_ID)
    assert shown.returncode == 0 and shown.answer == REQUEST
    readable = client.command("lead-park", "list", as_json=False)
    assert REQUEST_ID in readable.stdout and "500,000원" in readable.stdout
    refused = client.command("lead-yoon", "approve", REQUEST_ID)
    assert refused.returncode == 1 and "not_permitted not_budget_owner" in refused.stderr
    with pytest.raises(AssertionError, match="1로 끝났다"):
        _ = refused.answer
    assert [r["user"] for r in received] == ["lead-park", "lead-park", "lead-yoon"]


def test_command_joins_by_request_number(
    desk: tuple[ApprovalDesk, list[dict[str, Any]]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, received = desk
    files = {"audit": [AUDIT], "decision": [PASSED], "approval": APPROVALS}
    arguments = [REQUEST_ID, "--user", "lead-park", "--url", client.url]
    for name, records in files.items():
        (tmp_path / name).write_text(lines(*records), encoding="utf-8")
        arguments += [f"--{name}-log", str(tmp_path / name)]
    assert transfer_trail.main(arguments) == 0
    printed = capsys.readouterr()
    assert REQUEST_ID in printed.out and "lead-park" in printed.out and printed.err == ""

    # 판정 기록이 빠지면 이어지지 않는 곳을 알리고 1로 끝난다.
    (tmp_path / "decision").write_text("", encoding="utf-8")
    assert transfer_trail.main(arguments) == 1
    assert "이어지지 않는다: call_id로 이어지는 판정 기록이 0건이다" in capsys.readouterr().err
    # 볼 수 없는 사람에게는 신청을 읽어 주지 않는다. 기록만으로 잇지 않는다.
    assert transfer_trail.main([REQUEST_ID, "--user", "lead-yoon", *arguments[3:]]) == 1
    assert "신청을 읽지 못했다: 403 not_permitted" in capsys.readouterr().err
    # 승인 창구가 물은 것과 다른 신청을 주면 잇지 않는다(가짜는 무엇을 물어도 같은 신청을 준다).
    assert transfer_trail.main(["TRQ-7K2M9QXB", *arguments[1:]]) == 1
    assert "승인 창구가 다른 신청을 주었다" in capsys.readouterr().err
    # 어긋난 곳을 알리는 글에서도 기록의 글이 화면을 바꾸지 못한다.
    (tmp_path / "decision").write_text(lines(PASSED), encoding="utf-8")
    forged = changed(AUDIT, **{"audit.tool": "a\x1b[2Jb"})
    (tmp_path / "audit").write_text(lines(forged), encoding="utf-8")
    assert transfer_trail.main(arguments) == 1
    printed = capsys.readouterr()
    assert "감사 기록의 도구가 a\\x1b[2Jb이다" in printed.err
    assert "\x1b" not in printed.err + printed.out
    # 단계 2에서는 이름 대신 파일의 토큰으로 묻는다. 읽지 못한 파일의 글은 찍지 않는다.
    (tmp_path / "audit").write_text(lines(AUDIT), encoding="utf-8")
    token = tmp_path / "token"
    token.write_text("aaa.bbb.ccc\n", encoding="ascii")
    signed = [REQUEST_ID, "--token-file", str(token), *arguments[3:]]
    transfer_trail.main(signed)
    assert (received[-1]["user"], received[-1]["authorization"]) == (None, "Bearer aaa.bbb.ccc")
    capsys.readouterr()
    token.write_text("비밀", encoding="utf-8")
    assert transfer_trail.main(signed) == 1
    assert capsys.readouterr().err == "토큰 파일을 읽을 수 없다\n"
    # 신청 번호의 꼴이 아니면 승인 창구를 부르지 않는다.
    assert transfer_trail.main(["TRQ-1?status=x", *arguments[1:]]) == 1
    assert "신청 번호의 꼴이 아니다" in capsys.readouterr().err


def test_printed_text_cannot_change_the_screen() -> None:
    # 도구 이름은 부른 쪽이 정한 글이다. 방향을 바꾸는 글자와 ESC를 풀어 적는다.
    shown = trail(audit=[changed(AUDIT, **{"audit.tool": "a\u202e\x1b[2Jb"})]).describe()
    assert "a\\u202e\\x1b[2Jb" in shown and "\x1b" not in shown and "\n" in shown


def test_module_runs_as_a_command() -> None:
    """계약이 적은 꼴(python -m aiagenthub_evals.transfer_trail <신청 번호>)로 불린다."""
    command = [sys.executable, "-m", "aiagenthub_evals.transfer_trail"]
    usage = subprocess.run([*command, REQUEST_ID], capture_output=True, text=True, timeout=60)
    assert usage.returncode == 2 and "--user" in usage.stderr
