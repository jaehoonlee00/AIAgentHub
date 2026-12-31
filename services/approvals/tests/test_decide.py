"""승인과 거절. 가짜 OPA와 가짜 실행 서비스로 contracts/approvals/README.md의 순서를 확인한다."""

import errno
import json
import logging
import os
import shutil
import time
from typing import Any
from uuid import UUID

import httpx2
import pytest
from aiagenthub_approvals import ledger as ledger_module
from aiagenthub_approvals import record as record_module
from aiagenthub_approvals.ledger import Ledger, Unreachable

from .conftest import WRITER, Desk, closed_port, matches, open_desk, refusal
from .fakes import CLOSE, DATA_VERSION, FakeOpa, FakeWriter, problem

ACTIONS = ("approve", "reject")
REASON = "이번 분기에는 어렵다"


def decision_body_fits(action: str, body: Any) -> None:
    """실행 서비스에 보낸 본문이 writer.openapi.yaml의 Decision에 맞는다."""
    decision = WRITER["components"]["schemas"]["Decision"]
    assert set(decision["required"]) == {"decided_by", "decision_id"}
    expected = {"decided_by", "decision_id"} | ({"reason"} if action == "reject" else set())
    assert body.keys() == expected
    assert str(UUID(body["decision_id"])) == body["decision_id"]


async def test_approval_records_first_then_executes_and_shows_what_the_writer_gave(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    stored = writer.add()
    request_id = stored["request_id"]
    seen: list[list[dict[str, Any]]] = []

    def watch(method: str, path: str, body: Any) -> None:
        if method == "POST":
            seen.append(desk.records())  # 실행 서비스가 불린 때에 이미 디스크에 있는 기록

    writer.script = watch
    response = await desk.approve(request_id)

    assert response.status_code == 200
    assert response.json() == writer.requests[request_id]
    matches(response.json(), "TransferRequest")
    assert (response.json()["status"], response.json()["applied"]) == ("executed", True)

    attempt, result = desk.records()
    assert seen == [[attempt]]
    assert attempt["policy"] == {"outcome": "allow", "data_version": DATA_VERSION}
    assert (result["status"], result["applied"]) == ("executed", True)
    assert "conflict" not in result
    for record in (attempt, result):
        assert record["decision_id"] == stored["decision_id"]
        assert (record["request_id"], record["action"], record["user"]) == (
            request_id,
            "approve",
            "lead-park",
        )

    ((_, path, body),) = writer.decisions
    assert path == f"/v1/transfer-requests/{request_id}/approve"
    assert body == {"decided_by": "lead-park", "decision_id": attempt["decision_id"]}
    decision_body_fits("approve", body)
    # 정책에 물은 값은 저장된 신청의 것이다.
    assert opa.asked == [
        {
            "rule": "decide",
            "subject": {"id": "lead-park"},
            "action": "approve",
            "request": {
                "request_id": request_id,
                "requested_by": "fin-kim",
                "transfer": {
                    "from_department": "영업2팀",
                    "to_department": "영업3팀",
                    "expense_item": "국내출장비",
                    "quarter": "2026-Q4",
                    "amount": 500000,
                },
            },
        }
    ]


async def test_rejection_carries_the_reason_to_the_writer_only(
    desk: Desk, writer: FakeWriter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    request_id = writer.add()["request_id"]
    response = await desk.reject(request_id, reason=REASON)
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["rejection_reason"]) == ("rejected", REASON)
    assert response.json()["applied"] is False
    ((_, _, body),) = writer.decisions
    decision_body_fits("reject", body)
    assert body["reason"] == REASON
    attempt, result = desk.records()
    assert (attempt["action"], result["status"], result["applied"]) == ("reject", "rejected", False)
    # 사유의 글, 금액, 부서의 이름은 기록과 로그에 없다.
    logged = json.dumps(
        [vars(record) for record in caplog.records], default=str, ensure_ascii=False
    )
    for text in (desk.log.read_text("ascii"), logged):
        for secret in (REASON, json.dumps(REASON)[1:-1], "500000", "영업2팀", "3900000"):
            assert secret not in text
    events = [record.msg for record in caplog.records if record.name.startswith("aiagenthub_")]
    assert events == ["approval.attempt", "approval.result"]


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize(
    ("user", "reason"),
    [
        ("staff-jung", "not_budget_owner"),
        ("fin-kim", "not_budget_owner"),
        ("ops-han", "not_permitted"),  # 정책의 자료에 없는 이름
        ("lead-yoon", "not_budget_owner"),  # 받는 부서의 책임자
        ("lead-choi", "not_budget_owner"),  # 다른 부서의 책임자
    ],
)
async def test_a_denied_decision_is_recorded_and_never_reaches_the_writer(
    desk: Desk, writer: FakeWriter, action: str, user: str, reason: str
) -> None:
    stored = writer.add()
    response = await desk.decide(action, stored["request_id"], user)
    assert refusal(response) == (403, "not_permitted", reason)
    assert writer.decisions == []
    assert writer.requests[stored["request_id"]]["status"] == "pending"
    (attempt,) = desk.records()
    assert attempt["kind"] == "attempt"
    assert (attempt["user"], attempt["action"]) == (user, action)
    assert attempt["policy"] == {"outcome": "deny", "reason": reason, "data_version": DATA_VERSION}


async def test_own_request_is_refused_and_someone_elses_goes_through(
    desk: Desk, writer: FakeWriter
) -> None:
    cell = {"from_department": "영업1팀", "expense_item": "해외출장비", "amount": 400000}
    own = writer.add(requested_by="lead-choi", **cell)
    others = writer.add(requested_by="fin-kim", **cell)
    assert refusal(await desk.approve(own["request_id"], "lead-choi")) == (
        403,
        "not_permitted",
        "self_approval",
    )
    assert writer.decisions == []
    assert (await desk.approve(others["request_id"], "lead-choi")).json()["status"] == "executed"


def _answers() -> list[Any]:
    stamp = {"data_version": DATA_VERSION, "identity_source": "policy_data"}
    allow = {"allow": True, **stamp}
    deny = {"allow": False, "reason": "not_budget_owner", **stamp}
    results = {
        "빈 판정": {},
        "allow가 글자": allow | {"allow": "true"},
        "allow가 수": allow | {"allow": 1},
        "판이 없다": {"allow": True, "identity_source": "policy_data"},
        "방식이 없다": {"allow": True, "data_version": DATA_VERSION},
        "모르는 방식": allow | {"identity_source": "header"},
        "방식이 글자가 아니다": allow | {"identity_source": ["token"]},
        "거부에 방식이 없다": {k: v for k, v in deny.items() if k != "identity_source"},
        "판의 형식": allow | {"data_version": "303d"},
        "허용에 사유": allow | {"reason": "not_permitted"},
        "모르는 항목": allow | {"note": "ok"},
        "결정에 부서": allow | {"departments": ["영업2팀"]},
        "사유가 없다": {"allow": False, **stamp},
        "다른 물음의 사유": deny | {"reason": "over_limit"},
        "거부에 부서": deny | {"departments": ["영업2팀"]},
        "목록": [allow],
    }
    cases = [pytest.param((200, {"result": r}), "policy_invalid", id=n) for n, r in results.items()]
    return cases + [
        pytest.param((200, {}), "policy_invalid", id="정의되지 않은 경로의 빈 답"),
        pytest.param((200, {"result": None}), "policy_invalid", id="result가 null"),
        pytest.param((200, [allow]), "policy_invalid", id="본문이 목록"),
        pytest.param((200, b"allow"), "policy_invalid", id="JSON이 아니다"),
        pytest.param((401, {"result": allow}), "policy_invalid", id="401"),
        pytest.param((500, {"result": allow}), "policy_invalid", id="500"),
        pytest.param((302, {"result": allow}), "policy_invalid", id="302"),
        pytest.param(CLOSE, "policy_unavailable", id="답 없이 끊김"),
    ]


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize(("answer", "reason"), _answers())
async def test_a_verdict_that_is_not_a_plain_allow_is_a_refusal(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, action: str, answer: Any, reason: str
) -> None:
    """allow가 글자 그대로 true이고 형식에 맞을 때만 허용이다. 그 밖은 실행하지 않는다."""
    stored = writer.add()
    opa.script = lambda rule, question: answer
    response = await desk.decide(action, stored["request_id"], "lead-park")
    assert refusal(response) == (503, "policy_unavailable", None)
    assert writer.decisions == []
    (attempt,) = desk.records()
    assert attempt["policy"] == {"outcome": "unchecked", "reason": reason}


async def test_policy_that_answers_late_or_not_at_all_is_a_refusal(
    opa: FakeOpa, writer: FakeWriter, tmp_path: Any
) -> None:
    stored = writer.add()

    def late(rule: str, question: Any) -> None:
        time.sleep(1.3)

    opa.script = late
    async for desk in open_desk(opa.url, writer.url, tmp_path / "late" / "a.jsonl"):
        started = time.monotonic()
        response = await desk.approve(stored["request_id"])
        assert 0.9 < time.monotonic() - started < 1.25  # 1초만 기다린다. 다시 묻지 않는다
        assert refusal(response) == (503, "policy_unavailable", None)
        assert desk.records()[0]["policy"] == {"outcome": "unchecked", "reason": "policy_timeout"}
        assert len(opa.asked) == 1
    down = f"http://127.0.0.1:{closed_port()}"
    async for desk in open_desk(down, writer.url, tmp_path / "down" / "a.jsonl"):
        response = await desk.reject(stored["request_id"])
        assert refusal(response) == (503, "policy_unavailable", None)
        assert desk.records()[0]["policy"] == {
            "outcome": "unchecked",
            "reason": "policy_unavailable",
        }
    assert writer.decisions == []


@pytest.mark.parametrize("user", ["lead-park", "staff-jung", "lead-timeout"])
async def test_nothing_happens_when_the_record_cannot_be_written(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, user: str, caplog: pytest.LogCaptureFixture
) -> None:
    """AC-M3-15의 (나). 기록을 못 쓰면 허용도, 거부도, 받지 못한 판정도 503 record_failed다."""
    stored = writer.add()
    if user == "lead-timeout":
        opa.script = lambda rule, question: (200, {})
    shutil.rmtree(desk.log.parent)
    for action in ACTIONS:
        response = await desk.decide(action, stored["request_id"], user)
        assert refusal(response) == (503, "record_failed", None)
    assert writer.decisions == []
    assert writer.requests[stored["request_id"]]["status"] == "pending"
    assert not desk.log.exists()
    failed = [record for record in caplog.records if record.msg == "approval.record_failed"]
    kinds = [(record.levelname, getattr(record, "kind", None)) for record in failed]
    assert kinds == [("ERROR", "attempt")] * 2

    # 다시 쓸 수 있게 되면 승인이 받아들여지고 한 번 실행된다.
    desk.log.parent.mkdir()
    opa.script = None
    response = await desk.approve(stored["request_id"])
    assert (response.status_code, response.json()["status"]) == (200, "executed")
    assert len(writer.decisions) == 1
    assert [record["kind"] for record in desk.records()] == ["attempt", "result"]


async def test_a_log_path_that_became_a_directory_fails_the_record(
    desk: Desk, writer: FakeWriter
) -> None:
    stored = writer.add()
    desk.log.unlink()
    desk.log.mkdir()
    assert refusal(await desk.approve(stored["request_id"])) == (503, "record_failed", None)
    assert writer.decisions == []


async def test_a_result_that_cannot_be_recorded_does_not_change_the_answer(
    desk: Desk, writer: FakeWriter, caplog: pytest.LogCaptureFixture
) -> None:
    stored = writer.add()

    def remove(method: str, path: str, body: Any) -> None:
        if method == "POST":
            shutil.rmtree(desk.log.parent)

    writer.script = remove
    response = await desk.approve(stored["request_id"])
    assert (response.status_code, response.json()["status"]) == (200, "executed")
    failed = [record for record in caplog.records if record.msg == "approval.record_failed"]
    assert [getattr(record, "kind", None) for record in failed] == ["result"]


def _no_answers() -> list[Any]:
    return [
        pytest.param(lambda stored: CLOSE, id="답 없이 끊김"),
        pytest.param(lambda stored: problem(500, "internal_error"), id="500"),
        pytest.param(lambda stored: problem(503, "internal_error"), id="모르는 503"),
        pytest.param(lambda stored: problem(404, "already_decided"), id="짝이 맞지 않는 코드"),
        pytest.param(lambda stored: (200, b"{"), id="JSON이 아닌 200"),
        pytest.param(lambda stored: (200, stored | {"status": "pending"}), id="그대로인 상태"),
        pytest.param(lambda stored: (200, stored | {"request_id": "TRQ-ZZZZZZZZ"}), id="다른 신청"),
        pytest.param(lambda stored: (200, stored | {"extra": 1}), id="모르는 항목"),
        pytest.param(lambda stored: (200, stored | {"applied": "true"}), id="글자인 applied"),
        pytest.param(
            lambda stored: (200, stored | {"to_department": "영업3팀\u202e"}), id="방향 제어 글자"
        ),
    ]


@pytest.mark.parametrize("make", _no_answers())
async def test_an_answer_that_did_not_arrive_is_execution_unknown(
    desk: Desk, writer: FakeWriter, make: Any
) -> None:
    stored = writer.add()

    def answer(method: str, path: str, body: Any) -> Any:
        if method != "POST":
            return None
        executed = writer.default(method, path, body)[1]
        return make(executed)

    writer.script = answer
    response = await desk.approve(stored["request_id"])
    assert refusal(response) == (503, "execution_unknown", None)
    attempt, result = desk.records()
    assert (result["status"], result["applied"]) == ("unknown", None)
    assert result["decision_id"] == attempt["decision_id"]

    # 같은 승인을 다시 보내면 지금의 상태를 받는다. 실행은 한 번이다.
    writer.script = None
    again = await desk.approve(stored["request_id"])
    assert (again.status_code, again.json()["status"], again.json()["applied"]) == (
        200,
        "executed",
        True,
    )
    # 신청 줄의 결정은 처음의 것이다.
    assert again.json()["decision_id"] == attempt["decision_id"]


async def test_the_desk_stops_waiting_for_the_writer(
    desk: Desk, writer: FakeWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ledger_module, "DECIDE_SECONDS", 0.3)
    stored = writer.add()

    def slow(method: str, path: str, body: Any) -> Any:
        if method != "POST":
            return None
        answer = writer.default(method, path, body)
        time.sleep(0.8)
        return answer

    writer.script = slow
    started = time.monotonic()
    response = await desk.approve(stored["request_id"])
    assert time.monotonic() - started < 0.7
    assert refusal(response) == (503, "execution_unknown", None)
    assert desk.records()[1]["status"] == "unknown"
    # 승인 창구가 끊어도 실행 서비스는 하던 일을 마쳤다.
    assert writer.requests[stored["request_id"]]["status"] == "executed"


@pytest.mark.parametrize(
    ("status", "code", "expected", "conflict"),
    [
        (409, "already_decided", (409, "already_decided", None), True),
        (503, "ledger_unavailable", (503, "ledger_unavailable", None), False),
        (503, "credentials_unavailable", (503, "credentials_unavailable", None), False),
        (403, "self_approval", (403, "not_permitted", "self_approval"), False),
        (404, "request_not_found", (404, "request_not_found", None), False),
        (400, "invalid_request", (400, "invalid_request", None), False),
    ],
)
async def test_a_refusal_from_the_writer_changes_nothing_and_says_so(
    desk: Desk, writer: FakeWriter, status: int, code: str, expected: Any, conflict: bool
) -> None:
    stored = writer.add()

    def refuse(method: str, path: str, body: Any) -> Any:
        return problem(status, code) if method == "POST" else None

    writer.script = refuse
    assert refusal(await desk.approve(stored["request_id"])) == expected
    _, result = desk.records()
    # 바뀐 것이 없으므로 결과에는 읽은 때의 상태를 적는다.
    assert (result["status"], result["applied"]) == ("pending", False)
    assert result.get("conflict", False) is conflict


@pytest.mark.parametrize("action", ACTIONS)
async def test_a_decision_that_could_not_be_sent_changes_nothing(
    desk: Desk, writer: FakeWriter, action: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """읽은 뒤에 실행 서비스가 내려갔다. 보낸 것이 없으므로 결과는 앞서 읽은 값이다."""
    stored = writer.add()
    real = Ledger.decide

    async def down(self: Ledger, *arguments: Any) -> Any:
        self._base = f"http://127.0.0.1:{closed_port()}/v1/transfer-requests"
        return await real(self, *arguments)

    monkeypatch.setattr(Ledger, "decide", down)
    response = await desk.decide(action, stored["request_id"], "lead-park")
    assert refusal(response) == (503, "ledger_unavailable", None)
    assert writer.decisions == []
    _, result = desk.records()
    assert (result["status"], result["applied"]) == ("pending", False)


@pytest.mark.parametrize("status", ["pending", "approved", "executed", "failed"])
async def test_a_rejection_answered_with_another_status_is_unknown(
    desk: Desk, writer: FakeWriter, status: str
) -> None:
    stored = writer.add()

    def answer(method: str, path: str, body: Any) -> Any:
        return (200, stored | {"status": status}) if method == "POST" else None

    writer.script = answer
    response = await desk.reject(stored["request_id"])
    assert refusal(response) == (503, "execution_unknown", None)
    _, result = desk.records()
    assert (result["status"], result["applied"]) == ("unknown", None)


async def test_missing_credentials_are_told_apart_when_reading(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    """실행 서비스가 금고에서 자격증명을 받지 못했다. 읽기, 목록, 결정이 같은 코드를 전한다."""
    stored = writer.add()
    writer.script = lambda method, path, body: problem(503, "credentials_unavailable")
    expected = (503, "credentials_unavailable", None)
    path = "/v1/transfer-requests"
    assert refusal(await desk.call("GET", path)) == expected
    assert refusal(await desk.call("GET", f"{path}/{stored['request_id']}")) == expected
    opa.asked.clear()
    for action in ACTIONS:
        response = await desk.decide(action, stored["request_id"], "lead-park")
        assert refusal(response) == expected
    # 결정은 정책에 묻기 전에 끝난다. 기록도 없다.
    assert (opa.asked, writer.decisions, desk.records()) == ([], [], [])


async def test_deciding_the_other_way_after_the_end_is_a_conflict(
    desk: Desk, writer: FakeWriter
) -> None:
    """AC-M3-03. 거절된 신청의 승인은 거부되고, 같은 쪽의 결정은 처음의 것을 그대로 돌려준다."""
    stored = writer.add()
    request_id = stored["request_id"]
    first = (await desk.reject(request_id, reason=REASON)).json()
    assert refusal(await desk.approve(request_id)) == (409, "already_decided", None)
    again = await desk.reject(request_id, reason="다른 사유")
    assert again.status_code == 200
    assert again.json() == first
    assert again.json()["rejection_reason"] == REASON
    results = [record for record in desk.records() if record["kind"] == "result"]
    assert [(r["status"], r.get("conflict", False)) for r in results] == [
        ("rejected", False),
        ("rejected", True),
        ("rejected", False),
    ]
    # 끝난 신청에도 정책을 먼저 묻는다. 권한이 없는 사람은 상태를 알지 못한다.
    assert refusal(await desk.approve(request_id, "staff-jung")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )


@pytest.mark.parametrize(
    ("outcome", "applied", "failure"),
    [("approved", False, None), ("failed", False, "insufficient_balance")],
)
async def test_approval_that_did_not_end_in_execution_is_still_a_200(
    desk: Desk, writer: FakeWriter, outcome: str, applied: bool, failure: str | None
) -> None:
    writer.outcome = outcome
    stored = writer.add()
    response = await desk.approve(stored["request_id"])
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["applied"], body["failure_reason"]) == (outcome, applied, failure)
    assert desk.records()[1]["status"] == outcome


async def test_the_desk_does_not_reach_a_writer_that_is_down(writer: FakeWriter) -> None:
    """연결하지 못한 것은 보낸 것이 없는 것이다. 답을 받지 못한 것과 가린다."""
    async with httpx2.AsyncClient(trust_env=False) as http:
        down = Ledger(http, f"http://127.0.0.1:{closed_port()}")
        with pytest.raises(Unreachable):
            await down.decide("approve", "TRQ-00000001", "lead-park", "x", None)


# 사람과 형식


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"Authorization": "Bearer eyJhbGciOiJFUzI1NiJ9.e30.c2ln"}, id="도구 토큰"),
        pytest.param(
            {"Authorization": "Bearer eyJhbGciOiJFUzI1NiJ9.e30.c2ln", "X-User-Id": "lead-park"},
            id="도구 토큰과 이름",
        ),
        pytest.param({}, id="신원 없음"),
        pytest.param({"X-User-Id": "Lead Park"}, id="형식이 틀린 이름"),
        pytest.param({"X-User-Id": ""}, id="빈 이름"),
        pytest.param([("X-User-Id", "lead-park"), ("X-User-Id", "lead-park")], id="이름 둘"),
    ],
)
async def test_a_tool_token_or_no_identity_is_refused_before_anything_else(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, action: str, headers: Any
) -> None:
    """AC-M3-06. 에이전트의 신원(도구 토큰)으로 부른 승인은 거부된다."""
    stored = writer.add()
    path = f"/v1/transfer-requests/{stored['request_id']}/{action}"
    response = await desk.client.post(path, headers=headers, json={"reason": REASON})
    assert refusal(response) == (401, "missing_identity", None)
    assert (opa.asked, writer.calls, desk.records()) == ([], [], [])


async def test_identity_is_checked_before_the_form(desk: Desk, writer: FakeWriter) -> None:
    response = await desk.call("POST", "/v1/transfer-requests/nope/approve", user=None)
    assert refusal(response) == (401, "missing_identity", None)
    response = await desk.call("POST", "/v1/transfer-requests/nope/approve")
    assert refusal(response) == (400, "invalid_request", None)
    for request_id in ("TRQ-0000000I", "TRQ-0000000", "trq-00000001", "TRQ-00000001%0A"):
        response = await desk.call("GET", f"/v1/transfer-requests/{request_id}")
        assert refusal(response) == (400, "invalid_request", None), request_id
    assert writer.calls == []


def _bad_bodies() -> list[Any]:
    texts = {
        "빈 글": "",
        "201자": "가" * 201,
        "줄바꿈": "첫 줄\n둘째 줄",
        "탭": "가\t나",
        "NUL": "가\0나",
        "C1": "가\x85나",
        "줄 구분 문자": "가\u2028나",
        "문단 구분 문자": "가\u2029나",
        "방향 제어 글자": "승인\u202e됨",
        "폭 없는 공백": "가\u200b나",
        "폭 없는 이음": "가\u200d나",
        "BOM": "\ufeff가",
        "부드러운 하이픈": "가\u00ad나",
        "짝 없는 서러게이트": "가\ud800나",
    }
    cases = [pytest.param(json.dumps({"reason": t}).encode(), id=n) for n, t in texts.items()]
    return cases + [
        pytest.param(b"", id="본문 없음"),
        pytest.param(b"{", id="JSON이 아니다"),
        pytest.param(b'["x"]', id="목록"),
        pytest.param(b"{}", id="사유 없음"),
        pytest.param(b'{"reason": 1}', id="수"),
        pytest.param(b'{"reason": null}', id="null"),
        pytest.param(b'{"reason": "x", "amount": 1}', id="다른 항목"),
        pytest.param(b"\xff\xfe", id="UTF-8이 아니다"),
        pytest.param(b"[" * 100000, id="깊은 JSON"),
        pytest.param(json.dumps({"reason": "x", "pad": "y" * 9000}).encode(), id="큰 본문"),
    ]


@pytest.mark.parametrize("content", _bad_bodies())
async def test_a_rejection_needs_a_visible_one_line_reason(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, content: bytes
) -> None:
    stored = writer.add()
    path = f"/v1/transfer-requests/{stored['request_id']}/reject"
    response = await desk.call("POST", path, content=content)
    assert refusal(response) == (400, "invalid_request", None)
    assert "승인" not in response.text.replace("승인 창구", "")  # 받은 글을 되돌려주지 않는다
    assert (opa.asked, writer.calls, desk.records()) == ([], [], [])


@pytest.mark.parametrize(
    "reason", ["가" * 200, "😀" * 200, "x", " ", "예산 700,000원으로 다시 신청하세요. (RTL: עברית)"]
)
async def test_reasons_are_counted_in_code_points(
    desk: Desk, writer: FakeWriter, reason: str
) -> None:
    stored = writer.add()
    response = await desk.reject(stored["request_id"], reason=reason)
    assert response.status_code == 200
    assert response.json()["rejection_reason"] == reason


async def test_values_in_the_request_body_are_never_used(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    """승인의 본문은 읽지 않는다. 금액, 부서, 신청한 사람은 저장된 신청에서만 온다."""
    stored = writer.add(requested_by="lead-park")
    forged = {"requested_by": "fin-kim", "amount": 1, "from_department": "영업2팀"}
    path = f"/v1/transfer-requests/{stored['request_id']}/approve"
    response = await desk.call("POST", path, json=forged)
    assert refusal(response) == (403, "not_permitted", "self_approval")
    assert opa.asked[0]["request"]["requested_by"] == "lead-park"
    assert opa.asked[0]["request"]["transfer"]["amount"] == 500000
    assert writer.decisions == []


# 신청을 읽지 못할 때


@pytest.mark.parametrize("action", ACTIONS)
async def test_a_request_that_does_not_exist_is_404_only_for_budget_owners(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, action: str
) -> None:
    missing = "TRQ-ZZZZZZZZ"
    assert refusal(await desk.decide(action, missing, "lead-park")) == (
        404,
        "request_not_found",
        None,
    )
    assert refusal(await desk.decide(action, missing, "staff-jung")) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    assert refusal(await desk.decide(action, missing, "ops-han")) == (
        403,
        "not_permitted",
        "not_permitted",
    )
    assert [question["rule"] for question in opa.asked] == ["list"] * 3
    opa.script = lambda rule, question: (200, {})
    assert refusal(await desk.decide(action, missing, "lead-park")) == (
        503,
        "policy_unavailable",
        None,
    )
    assert desk.records() == []
    assert writer.decisions == []


def _unreadable() -> list[Any]:
    return [
        pytest.param(lambda stored: problem(503, "ledger_unavailable"), id="DB에 닿지 못함"),
        pytest.param(lambda stored: problem(500, "internal_error"), id="500"),
        pytest.param(lambda stored: CLOSE, id="끊김"),
        pytest.param(lambda stored: (404, b"not found"), id="형식이 아닌 404"),
        pytest.param(lambda stored: (200, stored | {"amount": True}), id="금액이 수가 아니다"),
        pytest.param(lambda stored: (200, stored | {"amount": 0}), id="금액이 0"),
        pytest.param(lambda stored: (200, stored | {"session_id": "s-1"}), id="세션의 형식"),
        pytest.param(
            lambda stored: (200, stored | {"requested_at": "2026-12-30T01:00:00"}), id="시간대 없음"
        ),
        pytest.param(lambda stored: (200, stored | {"request_id": "TRQ-ZZZZZZZZ"}), id="다른 신청"),
        pytest.param(
            lambda stored: (200, stored | {"from_department": "영업2팀\u200b"}), id="폭 없는 글자"
        ),
        pytest.param(
            lambda stored: (200, {k: v for k, v in stored.items() if k != "applied"}),
            id="빠진 항목",
        ),
    ]


@pytest.mark.parametrize("make", _unreadable())
async def test_a_request_that_cannot_be_read_stops_before_the_policy(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, make: Any
) -> None:
    stored = writer.add()
    writer.script = lambda method, path, body: make(stored)
    for action in ACTIONS:
        response = await desk.decide(action, stored["request_id"], "lead-park")
        assert refusal(response) == (503, "ledger_unavailable", None)
    assert (opa.asked, writer.decisions, desk.records()) == ([], [], [])


async def test_reading_does_not_wait_long_and_a_writer_that_is_down_is_unavailable(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(ledger_module, "READ_SECONDS", 0.3)
    stored = writer.add()

    def slow(method: str, path: str, body: Any) -> None:
        time.sleep(0.8)

    writer.script = slow
    started = time.monotonic()
    response = await desk.approve(stored["request_id"])
    assert time.monotonic() - started < 0.7
    assert refusal(response) == (503, "ledger_unavailable", None)
    down = f"http://127.0.0.1:{closed_port()}"
    async for other in open_desk(opa.url, down, tmp_path / "down" / "a.jsonl"):
        response = await other.approve(stored["request_id"])
        assert refusal(response) == (503, "ledger_unavailable", None)
        assert refusal(await other.call("GET", "/v1/transfer-requests")) == (
            503,
            "ledger_unavailable",
            None,
        )
        assert other.records() == []


async def test_unknown_paths_and_methods_follow_the_error_format(desk: Desk) -> None:
    assert refusal(await desk.call("GET", "/v1/nothing")) == (404, "not_found", None)
    assert refusal(await desk.call("GET", "/docs")) == (404, "not_found", None)
    assert refusal(await desk.call("GET", "/openapi.json")) == (404, "not_found", None)
    response = await desk.call("DELETE", "/v1/transfer-requests/TRQ-00000001")
    assert refusal(response) == (405, "method_not_allowed", None)
    response = await desk.call("GET", "/v1/transfer-requests/TRQ-00000001/approve")
    assert refusal(response) == (405, "method_not_allowed", None)


async def test_an_error_inside_the_desk_is_a_500_without_its_text(
    desk: Desk, writer: FakeWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("영업2팀 500000")

    monkeypatch.setattr(Ledger, "read", broken)
    response = await desk.approve(writer.add()["request_id"])
    assert refusal(response) == (500, "internal_error", None)
    assert "영업2팀" not in response.text
    assert writer.decisions == []


# 기록을 디스크까지 내리기


async def test_the_attempt_is_on_disk_before_the_writer_is_called(
    desk: Desk, writer: FakeWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    real = os.fsync

    def synced(descriptor: int) -> None:
        order.append("fsync")
        real(descriptor)

    def called(method: str, path: str, body: Any) -> None:
        if method == "POST":
            order.append("writer")

    monkeypatch.setattr(record_module.os, "fsync", synced)
    writer.script = called
    assert (await desk.approve(writer.add()["request_id"])).status_code == 200
    assert order == ["fsync", "writer", "fsync"]


@pytest.mark.parametrize("broken", ["fsync", "write", "short write"])
async def test_a_line_that_did_not_reach_the_disk_is_a_failed_record(
    desk: Desk, writer: FakeWriter, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    def fail(*_: Any) -> int:
        raise OSError(errno.ENOSPC, "디스크가 찼다")

    if broken == "short write":
        real = os.write
        monkeypatch.setattr(record_module.os, "write", lambda fd, line: real(fd, line[:10]))
    else:
        monkeypatch.setattr(record_module.os, broken, fail)
    stored = writer.add()
    assert refusal(await desk.approve(stored["request_id"])) == (503, "record_failed", None)
    assert refusal(await desk.approve(stored["request_id"], "staff-jung")) == (
        503,
        "record_failed",
        None,
    )
    assert writer.decisions == []
    monkeypatch.undo()
    # 반쪽 줄이 다음 기록과 붙지 않는다.
    assert (await desk.approve(stored["request_id"])).status_code == 200
    lines = desk.log.read_text("ascii").splitlines()
    assert [json.loads(line)["kind"] for line in lines[-2:]] == ["attempt", "result"]
