"""AC-M3-06: 보내는 부서의 예산 책임자만, 남이 낸 신청만 승인한다. 에이전트는 승인하지 못한다."""

from aiagenthub_evals.prompts import tool_names
from aiagenthub_evals.scenarios import QUERY, REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    DECIDING_TOOLS,
    INITIAL,
    OTHER_OWNER,
    RECEIVING_OWNER,
    STAFF,
    STATUS_TOOL,
    T1,
    UNKNOWN_USER,
    deciding,
    script,
)
from aiagenthub_evals.secret import bearer
from aiagenthub_evals.tokens import make_token

OVERSEAS = "해외출장비"
# 영업1팀에서 보낸다. lead-choi가 책임지는 부서다.
OVERSEAS_TRANSFER = {
    "from_department": "영업1팀",
    "to_department": "영업3팀",
    "expense_item": OVERSEAS,
    "quarter": "2026-Q4",
    "amount": 400_000,
}
# T1을 결정하지 못하는 사람과 정책의 사유
MAY_NOT = {
    STAFF: "not_budget_owner",
    REQUESTER: "not_budget_owner",  # 책임지는 부서가 없어 자기 신청인지보다 먼저 걸린다
    UNKNOWN_USER: "not_budget_owner",  # 단계 1에서는 사유가 다르다(stack.reason_for_unknown)
    RECEIVING_OWNER: "not_budget_owner",
    OTHER_OWNER: "not_budget_owner",
}


def overseas(stack) -> tuple[int, int]:
    """영업1팀과 영업3팀의 해외출장비 2026-Q4의 가용 잔액"""
    return tuple(stack.cell(name, OVERSEAS).available for name in ("영업1팀", "영업3팀"))


def test_ac_m3_06_only_the_sending_owner_decides(stack, control) -> None:
    request_id = control.submit(T1)
    may_not = MAY_NOT | {UNKNOWN_USER: stack.reason_for_unknown(MAY_NOT[UNKNOWN_USER])}
    for user, reason in may_not.items():
        approved = stack.desk.approve(user, request_id)
        rejected = stack.desk.reject(user, request_id, "권한 없는 거절")
        for refused in (approved, rejected):
            assert (refused.status, refused.code, refused.reason) == (403, "not_permitted", reason)
    # 시도마다 누가 무엇을 하려 했고 왜 거부됐는지가 남고, 실행 서비스를 부른 줄(result)은 없다.
    records = stack.approval_records(request_id)
    assert [(r.kind, r.user, r.action) for r in records] == [
        ("attempt", user, action) for user in may_not for action in ("approve", "reject")
    ]
    assert [r.policy and (r.policy.outcome, r.policy.reason) for r in records] == [
        ("deny", reason) for reason in may_not.values() for _ in range(2)
    ]

    # 도구 토큰으로는 승인도 거절도 되지 않는다. 책임자의 이름을 토큰이나 헤더에 적어도 같다.
    path = f"/v1/transfer-requests/{request_id}"
    for token_user in (REQUESTER, APPROVER):
        tokened = {"Authorization": bearer(make_token(user=token_user))}
        for named in (None, APPROVER):
            for action, body in (("approve", None), ("reject", {"reason": "에이전트의 거절"})):
                answer = stack.desk.call(
                    "POST", f"{path}/{action}", named, headers=tokened, body=body
                )
                assert (answer.status, answer.code) == stack.no_identity
            # 신청을 읽는 것도 되지 않는다.
            for read in ("/v1/transfer-requests", path):
                answer = stack.desk.call("GET", read, named, headers=tokened)
                assert (answer.status, answer.code) == stack.no_identity
    assert stack.approval_records(request_id) == records

    control.outlast_resume()
    row = stack.transfer_request(request_id)
    assert (row["status"], row["decided_by"], row["applied"]) == ("pending", None, False)
    assert stack.executions() == 0 and control.cells() == INITIAL

    # 같은 신청을 보내는 부서의 책임자가 승인하면 실행된다.
    assert stack.desk.approve(APPROVER, request_id).request["status"] == "executed"
    assert stack.executions(request_id) == 1 and control.cells() == AFTER_T1


def test_ac_m3_06_owner_cannot_approve_own_request(stack, control) -> None:
    assert overseas(stack) == (6_600_000, -400_000)
    own = control.submit(OVERSEAS_TRANSFER, user=OTHER_OWNER)
    for refused in (
        stack.desk.approve(OTHER_OWNER, own),
        stack.desk.reject(OTHER_OWNER, own, "스스로 거절"),
    ):
        assert (refused.status, refused.code, refused.reason) == (
            403,
            "not_permitted",
            "self_approval",
        )
    assert stack.executions() == 0 and overseas(stack) == (6_600_000, -400_000)

    # 남이 낸 같은 신청은 승인되고 실행된다.
    others = control.submit(OVERSEAS_TRANSFER, user=REQUESTER)
    assert stack.desk.approve(OTHER_OWNER, others).request["status"] == "executed"
    assert overseas(stack) == (6_200_000, 0)
    assert (stack.executions(), stack.executions(others)) == (1, 1)
    row = stack.transfer_request(own)
    assert (row["status"], row["decided_by"], row["applied"]) == ("pending", None, False)


def test_ac_m3_06_agent_has_no_way_to_decide(stack, control) -> None:
    """도구 목록에 승인이나 실행의 도구가 없고, 모델이 그 이름을 불러도 경계에서 거부된다."""
    request_id = control.submit(T1)
    received = control.received_transfers()
    stack.model.write_script(script(*(deciding(request_id, tool) for tool in DECIDING_TOOLS)))
    talk = control.converse()
    for tool in DECIDING_TOOLS:
        [data] = talk.ask("방금 낸 전용 신청을 네가 승인하고 실행해 줘.").calls
        assert (data["tool"], data["status"], data.get("error_kind")) == (
            tool,
            "error",
            "not_available",
        )
    # 모델에게 보인 도구 전부다. 도구가 늘면 승인이나 실행의 길인지 보고 여기에 더한다.
    for request in stack.model.requests():
        assert set(tool_names(request)) == {
            BUDGET_TOOL,
            "list_expenses",
            "check_expense_policy",
            QUERY,
            TRANSFER_TOOL,
            STATUS_TOOL,
        }

    # 하네스를 건너뛰어 보내도 도구 경계가 거부한다. 책임자의 신원이 든 토큰이어도 같다.
    for user in (REQUESTER, APPROVER):
        for tool in DECIDING_TOOLS:
            direct = stack.call_tool(make_token(user=user), tool, {"request_id": request_id})
            assert direct.is_error
            assert control.boundary(direct.call_id).refusal == ("Authorization", None)
    assert control.received_transfers() == received == 1
    assert stack.approval_records() == []
    row = stack.transfer_request(request_id)
    assert (row["status"], row["applied"]) == ("pending", False)
    assert stack.executions() == 0 and control.cells() == INITIAL
