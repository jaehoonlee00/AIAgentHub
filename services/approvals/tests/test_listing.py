"""목록과 신청 하나의 조회. 정책의 list로 묻고, 돌려받은 부서로 실행 서비스에서 읽는다."""

from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from .conftest import Desk, matches, refusal
from .fakes import CLOSE, FakeOpa, FakeWriter, problem

LIST = "/v1/transfer-requests"


async def test_each_owner_sees_only_what_their_department_sends(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    """AC-M3-16. 영업2팀에서 보내는 둘과 영업1팀에서 보내는 하나가 승인 대기다."""
    first = writer.add()
    second = writer.add(amount=700000, quarter="2026-Q3", available_at_intake=700000)
    other = writer.add(from_department="영업1팀", expense_item="해외출장비", amount=400000)

    response = await desk.call("GET", LIST, "lead-park")
    assert response.status_code == 200
    assert response.json() == {"requests": [first, second]}
    for shown in response.json()["requests"]:
        matches(shown, "TransferRequest")
    assert (await desk.call("GET", LIST, "lead-choi")).json() == {"requests": [other]}
    assert (await desk.call("GET", LIST, "lead-yoon")).json() == {"requests": []}
    assert refusal(await desk.call("GET", LIST, "staff-jung")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    assert refusal(await desk.call("GET", LIST, "fin-kim")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    unknown = await desk.call("GET", LIST, "ops-han")
    assert refusal(unknown) == (403, "not_permitted", "not_permitted")

    # 실행 서비스에는 정책이 돌려준 부서로만 묻는다. 권한이 없으면 묻지 않는다.
    queries = [parse_qs(urlsplit(path).query) for _, path, _ in writer.calls]
    assert queries == [
        {"from_department": ["영업2팀"], "status": ["pending"]},
        {"from_department": ["영업1팀"], "status": ["pending"]},
        {"from_department": ["영업3팀"], "status": ["pending"]},
    ]
    assert opa.asked[0] == {"rule": "list", "subject": {"id": "lead-park"}}
    assert desk.records() == []  # 조회는 기록에 남기지 않는다


async def test_someone_who_owns_two_departments_sees_both(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    opa.owns["lead-park"] = ["영업2팀", "영업1팀"]
    listed = [writer.add(), writer.add(from_department="영업1팀")]
    assert (await desk.call("GET", LIST)).json() == {"requests": listed}
    query = parse_qs(urlsplit(writer.calls[0][1]).query)
    assert query["from_department"] == ["영업2팀", "영업1팀"]


async def test_status_chooses_what_is_listed(desk: Desk, writer: FakeWriter) -> None:
    pending = writer.add()
    done = writer.add()
    await desk.approve(done["request_id"])
    executed = (await desk.call("GET", LIST, params={"status": "executed"})).json()["requests"]
    assert [shown["request_id"] for shown in executed] == [done["request_id"]]
    assert (await desk.call("GET", LIST, params={"status": "pending"})).json() == {
        "requests": [pending]
    }
    for query in ("status=done", "status=", "status=pending&status=executed", "status=PENDING"):
        assert refusal(await desk.call("GET", f"{LIST}?{query}")) == (400, "invalid_request", None)
    assert refusal(await desk.call("GET", f"{LIST}?status=done", user=None)) == (
        401,
        "missing_identity",
        None,
    )


def _verdicts() -> list[Any]:
    stamp = {"data_version": "ab" * 32, "identity_source": "policy_data"}
    allow = {"allow": True, **stamp}
    deny = {"allow": False, "reason": "self_approval", **stamp}
    results = {
        "방식 없음": {"allow": True, "data_version": "ab" * 32, "departments": ["영업2팀"]},
        "모르는 방식": allow | {"departments": ["영업2팀"], "identity_source": "Token"},
        "부서 없음": allow,
        "빈 부서": allow | {"departments": []},
        "글자가 아닌 부서": allow | {"departments": [1]},
        "이름이 빈 부서": allow | {"departments": [""]},
        "부서가 너무 많다": allow | {"departments": ["가"] * 33},
        "다른 물음의 사유": deny,
    }
    cases = [pytest.param((200, {"result": r}), id=name) for name, r in results.items()]
    return cases + [
        pytest.param((200, {}), id="빈 판정"),
        pytest.param((500, {}), id="500"),
        pytest.param(CLOSE, id="끊김"),
    ]


@pytest.mark.parametrize("answer", _verdicts())
async def test_nothing_is_listed_without_a_verdict(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, answer: Any
) -> None:
    stored = writer.add()
    opa.script = lambda rule, question: answer
    for path in (LIST, f"{LIST}/{stored['request_id']}"):
        assert refusal(await desk.call("GET", path)) == (503, "policy_unavailable", None)
    assert writer.calls == []


def _bad_lists() -> list[Any]:
    return [
        pytest.param(lambda mine, other: problem(503, "ledger_unavailable"), id="DB에 닿지 못함"),
        pytest.param(lambda mine, other: problem(400, "invalid_request"), id="400"),
        pytest.param(lambda mine, other: CLOSE, id="끊김"),
        pytest.param(lambda mine, other: (200, [mine]), id="목록만"),
        pytest.param(lambda mine, other: (200, {"requests": [mine], "more": 1}), id="모르는 항목"),
        pytest.param(lambda mine, other: (200, {"requests": [mine, other]}), id="묻지 않은 부서"),
        pytest.param(
            lambda mine, other: (200, {"requests": [mine | {"status": "executed"}]}),
            id="묻지 않은 상태",
        ),
        pytest.param(lambda mine, other: (200, {"requests": [mine] * 201}), id="201건"),
        pytest.param(
            lambda mine, other: (200, {"requests": [mine | {"agent": "Expense Agent"}]}),
            id="형식이 틀린 신청",
        ),
    ]


@pytest.mark.parametrize("make", _bad_lists())
async def test_a_list_the_writer_did_not_answer_properly_is_not_shown(
    desk: Desk, writer: FakeWriter, make: Any
) -> None:
    mine = writer.add()
    other = writer.add(from_department="영업1팀")
    writer.script = lambda method, path, body: make(mine, other)
    assert refusal(await desk.call("GET", LIST)) == (503, "ledger_unavailable", None)


async def test_one_request_is_shown_only_to_the_owner_of_its_sending_department(
    desk: Desk, writer: FakeWriter
) -> None:
    stored = writer.add()
    path = f"{LIST}/{stored['request_id']}"
    response = await desk.call("GET", path, "lead-park")
    assert (response.status_code, response.json()) == (200, stored)
    assert refusal(await desk.call("GET", path, "lead-yoon")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    assert refusal(await desk.call("GET", path, "fin-kim")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    # 없는 번호는 책임지는 부서가 있는 사람에게만 404다.
    missing = f"{LIST}/TRQ-ZZZZZZZZ"
    assert refusal(await desk.call("GET", missing, "lead-yoon")) == (404, "request_not_found", None)
    assert refusal(await desk.call("GET", missing, "staff-jung")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    writer.script = lambda method, path, body: problem(503, "ledger_unavailable")
    assert refusal(await desk.call("GET", path)) == (503, "ledger_unavailable", None)
    assert desk.records() == []


async def test_a_finished_request_stays_visible_with_its_result(
    desk: Desk, writer: FakeWriter
) -> None:
    stored = writer.add()
    await desk.reject(stored["request_id"], reason="다음 분기에 다시")
    shown = (await desk.call("GET", f"{LIST}/{stored['request_id']}")).json()
    matches(shown, "TransferRequest")
    assert (shown["status"], shown["decided_by"], shown["rejection_reason"]) == (
        "rejected",
        "lead-park",
        "다음 분기에 다시",
    )
