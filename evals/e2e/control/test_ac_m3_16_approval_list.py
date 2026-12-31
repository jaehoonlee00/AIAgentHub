"""AC-M3-16: 책임자는 명령 하나로 자기 부서에서 보내는 기다리는 신청만 본다."""

import uuid

from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import APPROVER, OTHER_OWNER, STAFF, T1, T2

FROM_SALES_1 = {
    "from_department": "영업1팀",
    "to_department": "영업3팀",
    "expense_item": "해외출장비",
    "quarter": "2026-Q4",
    "amount": 400_000,
}


def test_ac_m3_16_owners_see_only_their_own_departments_requests(stack, control) -> None:
    sessions = [str(uuid.uuid4()) for _ in range(3)]
    sent = []
    for given, session_id in zip((T1, T2, FROM_SALES_1), sessions, strict=True):
        call = stack.request_transfer("expense-agent", REQUESTER, session_id=session_id, **given)
        assert not call.is_error, call.text
        sent.append(call.content["request_id"])
    assert [row["status"] for row in stack.transfer_requests()] == ["pending"] * 3
    first, second, third = sent
    version = stack.package_version()

    def shown(user: str) -> dict[str, str]:
        """사람이 읽는 목록에서 신청 번호마다 그 신청의 글."""
        listed = stack.desk.command(user, "list", as_json=False)
        assert listed.returncode == 0, listed.stderr
        blocks = listed.stdout.strip().split("\n\n")
        return {block.split()[0]: block for block in blocks}

    def has_every_item(text: str, given: dict, session_id: str, available: str) -> None:
        """4.5절의 항목. 신청한 사람, 에이전트, 세션, 두 칸, 금액, 검사할 때의 잔액, 계약의 판."""
        cell = f"{given['expense_item']} / {given['quarter']}"
        lines = [" ".join(line.split()) for line in text.split("\n")]
        for line in (
            f"신청한 사람 {REQUESTER}",
            "에이전트 expense-agent",
            f"세션 {session_id}",
            f"보내는 칸 {given['from_department']} / {cell}",
            f"받는 칸 {given['to_department']} / {cell}",
            f"금액 {given['amount']:,}원",
            f"접수 때 가용 잔액 {available}원",
            f"계약의 판 finance-budget {version}",
        ):
            assert line in lines
        assert "승인 대기" in lines[0]

    sales_2 = shown(APPROVER)
    assert list(sales_2) == [first, second]
    has_every_item(sales_2[first], T1, sessions[0], "3,900,000")
    has_every_item(sales_2[second], T2, sessions[1], "3,900,000")

    sales_1 = shown(OTHER_OWNER)
    assert list(sales_1) == [third]
    has_every_item(sales_1[third], FROM_SALES_1, sessions[2], "6,600,000")

    refused = stack.desk.command(STAFF, "list", as_json=False)
    assert refused.returncode == 1 and refused.stdout == ""
    assert "not_permitted" in refused.stderr
    assert not any(request_id in refused.stderr for request_id in sent)
