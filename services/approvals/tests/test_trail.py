"""처리 기록의 조회(contracts/approvals/README.md의 "처리 기록의 조회")."""

import asyncio
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from aiagenthub_approvals import trail

from .conftest import Desk, closed_port, open_desk, refusal
from .fakes import CLOSE, DATA_VERSION, FINISHED_AT, FakeKeycloak, FakeOpa, FakeWriter, problem

MISSING = "TRQ-ZZZZZZZZ"
NOT_FOUND = {"state": "not_found"}
STAGES = ("judgement", "tool_call", "decision")
type Change = Callable[[dict[str, Any]], dict[str, Any]]


def decision_line(request: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """검사 서비스가 이 신청을 통과시킨 줄."""
    return {
        "time": "2026-12-30T00:59:59.100Z",
        "call_id": request["call_id"],
        "tool": "request_budget_transfer",
        "agent": request["agent"],
        "user": request["requested_by"],
        "session_id": request["session_id"],
        "run_id": request["run_id"],
        "step_id": str(uuid4()),
        "outcome": "pass",
        "policy": {"outcome": "allow", "data_version": DATA_VERSION},
        "package": "finance-budget",
        "version": "cd" * 32,
        "clauses": [
            {"ref": "contract.budget_transfer.sender_defined@125b8f6293b0", "result": "pass"},
            {
                "ref": "contract.budget_transfer.sufficient_balance@ba237d62687d",
                "result": "pass",
                "observed": 3900000,
            },
        ],
        "lookups": 1,
    } | changes


def audit_line(request: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """게이트웨이를 지나 접수된 줄. 답에 옮기면 안 되는 값도 들어 있다."""
    return {
        "time": "2026-12-30T01:00:00.200Z",
        "scope": "request",
        "trace.id": "5ec2e7" + "0" * 26,
        "http.status": 200,
        "audit.user": request["requested_by"],
        "audit.agent": request["agent"],
        "audit.session_id": request["session_id"],
        "audit.run_id": request["run_id"],
        "audit.call_id": request["call_id"],
        "audit.step_id": str(uuid4()),
        "audit.method": "tools/call",
        "audit.tool": "request_budget_transfer",
        "audit.arguments": {"amount": 500000, "memo": "SECRET"},
        "audit.is_error": False,
        "extra": "SECRET",
    } | {f"audit.{key}" if key in ("user", "tool") else key: v for key, v in changes.items()}


def write(path: Path, *lines: dict[str, Any] | bytes) -> None:
    raw = [x if isinstance(x, bytes) else json.dumps(x).encode() for x in lines]
    path.write_bytes(b"".join(line + b"\n" for line in raw))


def recorded(desk: Desk, request: dict[str, Any]) -> None:
    write(desk.decision_log, decision_line(request))
    write(desk.audit_log, audit_line(request))


def logged(caplog: pytest.LogCaptureFixture, event: str) -> list[tuple[Any, ...]]:
    names = {"trail.unreadable": ("source", "error_type"), "trail.ambiguous": ("source",)}[event]
    return [
        tuple(vars(line)[name] for name in names) for line in caplog.records if line.msg == event
    ]


# 다섯 단계


async def test_the_five_stages_of_an_executed_request(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    """AC-M4-08. 거부된 시도가 승인보다 앞에 보인다."""
    stored = writer.add()
    recorded(desk, stored)
    await desk.approve(stored["request_id"], "lead-yoon")
    await desk.approve(stored["request_id"], "lead-park")
    before = desk.log.read_bytes()
    opa.asked.clear()

    response = await desk.trail(stored["request_id"], "fin-kim")
    assert response.status_code == 200
    shown = response.json()
    denied, accepted = [record for record in desk.records() if record["kind"] == "attempt"]
    assert shown == {
        "request": writer.requests[stored["request_id"]],
        "judgement": {
            "state": "found",
            "at": "2026-12-30T00:59:59.100Z",
            "outcome": "pass",
            "policy": {"outcome": "allow", "reason": None, "data_version": DATA_VERSION},
            "clauses": [
                {
                    "ref": "contract.budget_transfer.sender_defined@125b8f6293b0",
                    "result": "pass",
                    "observed": None,
                },
                {
                    "ref": "contract.budget_transfer.sufficient_balance@ba237d62687d",
                    "result": "pass",
                    "observed": 3900000,
                },
            ],
            "contract_package": "finance-budget",
            "contract_version": "cd" * 32,
        },
        "tool_call": {
            "state": "found",
            "at": "2026-12-30T01:00:00.200Z",
            "allowed": True,
            "outcome": "success",
        },
        "decision": {
            "state": "found",
            "attempts": [
                {
                    "at": denied["time"],
                    "user": "lead-yoon",
                    "action": "approve",
                    "policy_outcome": "deny",
                    "policy_reason": "not_budget_owner",
                    "accepted": False,
                    "result": None,
                },
                {
                    "at": accepted["time"],
                    "user": "lead-park",
                    "action": "approve",
                    "policy_outcome": "allow",
                    "policy_reason": None,
                    "accepted": True,
                    "result": "executed",
                },
            ],
        },
        "execution": {"state": "executed", "at": FINISHED_AT},
    }
    assert shown["request"]["finished_at"] == FINISHED_AT
    # 정책에는 저장된 신청의 세 값만 간다. 조회는 기록에 남지 않는다.
    assert opa.asked == [
        {
            "rule": "view",
            "subject": {"id": "fin-kim"},
            "request": {
                "request_id": stored["request_id"],
                "requested_by": "fin-kim",
                "from_department": "영업2팀",
            },
        }
    ]
    assert desk.log.read_bytes() == before
    assert "SECRET" not in response.text and "5ec2e7" not in response.text


@pytest.mark.parametrize(
    ("outcome", "action", "decision", "execution"),
    [
        ("executed", None, "not_yet", {"state": "not_yet", "at": None}),
        ("executed", "reject", "found", {"state": "never", "at": None}),
        ("failed", "approve", "found", {"state": "failed", "at": FINISHED_AT}),
        ("approved", "approve", "found", {"state": "waiting", "at": None}),
    ],
)
async def test_the_state_of_the_request_decides_the_last_two_stages(
    desk: Desk,
    writer: FakeWriter,
    outcome: str,
    action: str | None,
    decision: str,
    execution: dict[str, Any],
) -> None:
    stored = writer.add()
    writer.outcome = outcome
    if action is not None:
        await desk.decide(action, stored["request_id"], "lead-park")
    shown = (await desk.trail(stored["request_id"])).json()
    assert shown["decision"]["state"] == decision
    assert shown["execution"] == execution


async def test_the_time_of_execution_may_be_missing(desk: Desk, writer: FakeWriter) -> None:
    """실행 서비스가 finished_at을 싣기 전의 답(T-140의 앞)도 받는다."""
    stored = writer.add()
    await desk.approve(stored["request_id"])
    for value, shown in ((KeyError, None), (None, None), (FINISHED_AT, FINISHED_AT)):
        request = writer.requests[stored["request_id"]]
        request.pop("finished_at", None)
        if value is not KeyError:
            request["finished_at"] = value
        answer = (await desk.trail(stored["request_id"])).json()
        assert answer["execution"] == {"state": "executed", "at": shown}
        assert answer["request"] == request
        path = f"/v1/transfer-requests/{stored['request_id']}"
        assert (await desk.call("GET", path)).json() == request
    writer.requests[stored["request_id"]]["finished_at"] = "어제"
    assert refusal(await desk.trail(stored["request_id"])) == (503, "ledger_unavailable", None)


# 볼 수 있는 사람


async def test_hidden_and_missing_numbers_look_the_same(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, caplog: pytest.LogCaptureFixture
) -> None:
    """AC-M4-09. 본문과 헤더, 로그, 부르는 차례까지 같다."""
    stored = writer.add()
    recorded(desk, stored)
    for user in ("lead-yoon", "lead-choi", "staff-jung", "ops-han"):
        seen = []
        for request_id in (stored["request_id"], MISSING):
            caplog.clear()
            opa.asked.clear()
            writer.calls.clear()
            with caplog.at_level(logging.DEBUG, logger="aiagenthub_approvals"):
                response = await desk.trail(request_id, user)
            logs = [
                line.getMessage()
                for line in caplog.records
                if line.name.startswith("aiagenthub_approvals")
            ]
            calls = (len(opa.asked), len(writer.calls))
            seen.append((response.status_code, response.headers.raw, response.content, logs, calls))
        assert seen[0] == seen[1]
        status, _, body, logs, calls = seen[0]
        assert (status, logs, calls) == (404, [], (1, 1))
        assert b"reason" not in body and json.loads(body)["code"] == "request_not_found"
    for user in ("fin-kim", "lead-park"):
        assert (await desk.trail(stored["request_id"], user)).status_code == 200
        assert refusal(await desk.trail(MISSING, user)) == (404, "request_not_found", None)


def _no_verdicts() -> list[Any]:
    stamp = {"data_version": DATA_VERSION, "identity_source": "policy_data"}
    return [
        pytest.param((500, {}), id="500"),
        pytest.param((200, {}), id="빈 판정"),
        pytest.param(CLOSE, id="끊김"),
        pytest.param(
            (200, {"result": {"allow": False, "reason": "not_budget_owner", **stamp}}),
            id="다른 물음의 사유",
        ),
        pytest.param(
            (200, {"result": {"allow": True, "departments": ["영업2팀"], **stamp}}), id="부서가 옴"
        ),
        pytest.param((200, {"result": {"allow": "true", **stamp}}), id="글자인 허용"),
    ]


@pytest.mark.parametrize("answer", _no_verdicts())
async def test_without_a_verdict_both_are_unavailable(
    desk: Desk,
    opa: FakeOpa,
    writer: FakeWriter,
    caplog: pytest.LogCaptureFixture,
    answer: Any,
) -> None:
    stored = writer.add()
    opa.script = lambda rule, question: answer
    seen = []
    for request_id in (stored["request_id"], MISSING):
        caplog.clear()
        response = await desk.trail(request_id)
        own = [line for line in caplog.records if line.name.startswith("aiagenthub_approvals")]
        logs = [(line.msg, vars(line).get("rule"), vars(line).get("reason")) for line in own]
        seen.append((response.status_code, response.headers.raw, response.content, logs))
    assert seen[0] == seen[1]
    assert (seen[0][0], json.loads(seen[0][2])["code"]) == (503, "policy_unavailable")


async def test_an_allowed_view_of_nothing_is_a_broken_verdict(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    result = {"allow": True, "data_version": DATA_VERSION, "identity_source": "policy_data"}
    opa.script = lambda rule, question: (200, {"result": result})
    assert refusal(await desk.trail(MISSING)) == (503, "policy_unavailable", None)
    assert (await desk.trail(writer.add()["request_id"], "staff-jung")).status_code == 200


async def test_identity_then_form_then_the_writer(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    assert refusal(await desk.trail("x", None)) == (401, "missing_identity", None)
    for request_id in ("x", "TRQ-0000000U", f"{MISSING}%0A"):
        assert refusal(await desk.trail(request_id))[:2] == (400, "invalid_request")
    assert (opa.asked, writer.calls) == ([], [])
    for code in ("ledger_unavailable", "credentials_unavailable"):
        writer.script = lambda method, path, body, code=code: problem(503, code)
        assert refusal(await desk.trail(MISSING)) == (503, code, None)
    assert opa.asked == []


@pytest.fixture
async def login(
    opa: FakeOpa, writer: FakeWriter, keycloak: FakeKeycloak, tmp_path: Path
) -> AsyncIterator[Desk]:
    opa.source = "token"
    log = tmp_path / "records" / "approvals.jsonl"
    async for opened in open_desk(opa.url, writer.url, log, keycloak.certs):
        yield opened


async def test_the_token_decides_and_names_in_the_request_do_not(
    login: Desk, opa: FakeOpa, writer: FakeWriter, keycloak: FakeKeycloak
) -> None:
    """AC-M4-11. 적은 이름이 결과를 바꾸지 않는다."""
    stored = writer.add()

    async def read(token: str | None, request_id: str = stored["request_id"], **kwargs: Any) -> Any:
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        path = f"/v1/transfer-requests/{request_id}/trail"
        return await login.call("GET", path, headers=headers, **kwargs)

    operator = keycloak.token(
        "ops-han", aiagenthub_roles=["session_operator"], aiagenthub_owns=None
    )
    assert (await read(operator, user=None)).status_code == 200
    assert opa.asked[-1]["subject"] == {"id": "ops-han", "roles": ["session_operator"], "owns": []}
    other = keycloak.token("staff-jung", aiagenthub_owns=None)
    for name in ("fin-kim", "lead-park", "ops-han"):
        answer = await read(other, user=name, params={"user": name})
        assert refusal(answer) == (404, "request_not_found", None)
    for token in (None, "a.b.c", keycloak.token("fin-kim", aud="aiagenthub-api")):
        assert refusal(await read(token, user="fin-kim")) == (401, "invalid_token", None)
    # 다른 방식의 자료로 낸 판정은 허용이든 거부든 쓰지 않는다.
    opa.source = "policy_data"
    for request_id in (stored["request_id"], MISSING):
        answer = await read(keycloak.token("lead-park"), request_id, user=None)
        assert refusal(answer) == (503, "policy_unavailable", None)


# 기록의 줄


def _others() -> list[Any]:
    """같은 call_id를 적었지만 이 신청의 줄이 아닌 것."""
    return [
        pytest.param({"user": "staff-jung"}, id="다른 사람"),
        pytest.param({"tool": "query_budget_metric"}, id="다른 도구"),
        pytest.param({"time": "어제"}, id="형식이 틀린 줄"),
    ]


@pytest.mark.parametrize("changes", _others())
async def test_a_line_that_is_not_this_call_is_skipped(
    desk: Desk, writer: FakeWriter, caplog: pytest.LogCaptureFixture, changes: dict[str, Any]
) -> None:
    stored = writer.add()
    for with_own in (True, False):
        own = with_own and [decision_line(stored)] or []
        write(desk.decision_log, decision_line(stored, **changes), *own)
        own = with_own and [audit_line(stored)] or []
        write(desk.audit_log, audit_line(stored, **changes), *own)
        shown = (await desk.trail(stored["request_id"])).json()
        expected = "found" if with_own else "not_found"
        assert [shown[name]["state"] for name in ("judgement", "tool_call")] == [expected] * 2
    assert caplog.records == []


@pytest.mark.parametrize("key", ["agent", "session_id", "run_id", "call_id"])
async def test_every_part_of_the_identity_must_match(
    desk: Desk, writer: FakeWriter, key: str
) -> None:
    stored = writer.add()
    value = "other-agent" if key == "agent" else str(uuid4())
    # 걸러 읽는 글자(call_id)는 줄의 다른 자리에 남긴다.
    decision = decision_line(stored, step_id=stored["call_id"]) | {key: value}
    audit = audit_line(stored) | {"audit.step_id": stored["call_id"], f"audit.{key}": value}
    write(desk.decision_log, decision)
    write(desk.audit_log, audit)
    shown = (await desk.trail(stored["request_id"])).json()
    assert (shown["judgement"], shown["tool_call"]) == (NOT_FOUND, NOT_FOUND)


async def test_two_lines_for_one_call_are_not_chosen_between(
    desk: Desk, writer: FakeWriter, caplog: pytest.LogCaptureFixture
) -> None:
    stored = writer.add()
    write(
        desk.decision_log, decision_line(stored), decision_line(stored, time="2027-01-01T00:00:00Z")
    )
    write(desk.audit_log, *[audit_line(stored)] * 3)
    shown = (await desk.trail(stored["request_id"])).json()
    assert (shown["judgement"], shown["tool_call"]) == (NOT_FOUND, NOT_FOUND)
    assert sorted(logged(caplog, "trail.ambiguous")) == [("audit",), ("decisions",)]
    assert all(vars(x)["request_id"] == stored["request_id"] for x in caplog.records)


async def test_an_old_decision_without_a_policy_is_not_found(
    desk: Desk, writer: FakeWriter
) -> None:
    stored = writer.add()
    line = decision_line(stored)
    del line["policy"]
    write(desk.decision_log, line)
    assert (await desk.trail(stored["request_id"])).json()["judgement"] == NOT_FOUND


async def test_broken_lines_around_do_not_hide_the_record(desk: Desk, writer: FakeWriter) -> None:
    """깨진 줄, 너무 긴 줄, 아직 쓰는 중인 마지막 줄."""
    stored = writer.add()
    call_id = stored["call_id"].encode()
    separator = audit_line(stored, tool="query_budget_metric") | {"extra": "\u2028"}
    write(
        desk.audit_log,
        b"",
        b"{" + call_id,
        b"\xff" + call_id,
        json.dumps(audit_line(stored) | {"extra": "x" * trail.MAX_LINE_BYTES}).encode(),
        json.dumps(separator, ensure_ascii=False).encode(),
        audit_line(stored),
    )
    with desk.audit_log.open("ab") as file:
        file.write(json.dumps(audit_line(stored)).encode())
    shown = (await desk.trail(stored["request_id"])).json()
    assert shown["tool_call"]["state"] == "found"


def test_only_the_end_of_a_long_file_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "log"
    path.write_bytes(b"k1\nk2\nk3\nk4")
    later = time.monotonic() + 60

    def read(limit: int) -> list[bytes]:
        monkeypatch.setattr(trail, "MAX_FILE_BYTES", limit)
        return list(trail.lines_with(path, b"k", later))

    assert read(11) == [b"k1\n", b"k2\n", b"k3\n"]
    assert read(10) == [b"k2\n", b"k3\n"]  # 줄의 가운데에서 잘렸다
    assert read(8) == [b"k2\n", b"k3\n"]  # 줄의 경계에서 잘렸다
    assert read(7) == [b"k3\n"]
    assert read(2) == []
    assert read(0) == []


def test_the_length_of_a_line_has_a_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trail, "MAX_LINE_BYTES", 4)
    path = tmp_path / "log"
    path.write_bytes(b"kkkk\nkkkkk\nkkkkkkkkkkkkk\nk\n")
    assert list(trail.lines_with(path, b"k", time.monotonic() + 60)) == [b"kkkk\n", b"k\n"]


# 결정의 시도


async def test_attempts_show_how_each_ended(desk: Desk, opa: FakeOpa, writer: FakeWriter) -> None:
    stored, other = writer.add(), writer.add()
    await desk.reject(other["request_id"])
    opa.script = lambda rule, question: CLOSE if rule == "decide" else None
    await desk.approve(stored["request_id"])
    opa.script = None
    await desk.reject(stored["request_id"])
    await desk.approve(stored["request_id"])
    shown = (await desk.trail(stored["request_id"])).json()["decision"]
    assert shown["state"] == "found"
    assert [
        (x["action"], x["policy_outcome"], x["policy_reason"], x["accepted"], x["result"])
        for x in shown["attempts"]
    ] == [
        ("approve", "unchecked", "policy_unavailable", False, None),
        ("reject", "allow", None, True, "rejected"),
        ("approve", "allow", None, False, "conflict"),
    ]


def attempt(request_id: str, second: int, decision_id: str | None = None) -> dict[str, Any]:
    return {
        "time": f"2026-12-30T{second // 3600:02}:{second // 60 % 60:02}:{second % 60:02}Z",
        "kind": "attempt",
        "decision_id": decision_id or str(uuid4()),
        "request_id": request_id,
        "action": "approve",
        "user": "lead-park",
        "policy": {"outcome": "allow", "data_version": DATA_VERSION},
    }


async def test_too_many_attempts_keep_the_accepted_and_the_latest(
    desk: Desk, writer: FakeWriter
) -> None:
    accepted = str(uuid4())
    decided = {"decided_by": "lead-park", "decided_at": "2026-12-30T00:00:00Z"}
    stored = writer.add(status="approved", decision_id=accepted, **decided)
    number = stored["request_id"]
    first = attempt(number, 0, accepted)
    rest = [attempt(number, second) for second in range(1, 300)]
    write(desk.log, first, *rest)
    shown = (await desk.trail(number)).json()["decision"]
    assert shown["state"] == "found" and len(shown["attempts"]) == 200
    assert [x["accepted"] for x in shown["attempts"]] == [True] + [False] * 199
    assert [x["at"] for x in shown["attempts"][1:]] == [x["time"] for x in rest[-199:]]
    # 적힌 차례가 아니라 시각의 차례다.
    write(desk.log, *reversed(rest[:5]), first)
    shown = (await desk.trail(number)).json()["decision"]
    assert [x["at"] for x in shown["attempts"]] == [x["time"] for x in [first, *rest[:5]]]
    # 받아들인 결정의 줄이 없으면 찾지 못함이다. 다른 시도는 보인다.
    write(desk.log, *rest[:2])
    shown = (await desk.trail(number)).json()["decision"]
    assert shown["state"] == "not_found" and len(shown["attempts"]) == 2


# 읽지 못하는 기록


def _remove(path: Path) -> None:
    path.unlink()


def _directory(path: Path) -> None:
    path.unlink()
    path.mkdir()


def _symlink(path: Path) -> None:
    real = path.rename(path.with_suffix(".real"))
    path.symlink_to(real)


def _fifo(path: Path) -> None:
    path.unlink()
    os.mkfifo(path)


@pytest.mark.parametrize("breaks", [_remove, _directory, _symlink, _fifo])
@pytest.mark.parametrize("stage", STAGES)
async def test_one_unreadable_record_hides_only_its_stage(
    desk: Desk,
    writer: FakeWriter,
    caplog: pytest.LogCaptureFixture,
    stage: str,
    breaks: Callable[[Path], None],
) -> None:
    stored = writer.add()
    recorded(desk, stored)
    await desk.approve(stored["request_id"], "lead-yoon")
    whole = (await desk.trail(stored["request_id"])).json()
    paths = {"judgement": desk.decision_log, "tool_call": desk.audit_log, "decision": desk.log}
    breaks(paths[stage])
    caplog.clear()
    started = time.monotonic()
    shown = (await desk.trail(stored["request_id"])).json()
    assert time.monotonic() - started < 2
    # pending이어도 기록을 읽지 못했으면 not_yet이 아니다.
    hidden = {"state": "not_found", "attempts": []} if stage == "decision" else NOT_FOUND
    assert shown == whole | {stage: hidden}
    ((source, _),) = logged(caplog, "trail.unreadable")
    assert (
        source == {"judgement": "decisions", "tool_call": "audit", "decision": "approvals"}[stage]
    )
    if stage != "decision":
        assert (await desk.approve(stored["request_id"])).status_code == 200


async def test_reading_stops_by_itself_at_the_deadline(
    desk: Desk,
    writer: FakeWriter,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """읽는 도중에 시한을 넘긴다. 그 단계만 비고, 스레드가 남지 않아 다음 조회가 된다."""
    monkeypatch.setattr(trail, "READ_SECONDS", 0.3)
    stored = writer.add()
    recorded(desk, stored)
    with desk.audit_log.open("ab") as file:
        file.truncate(0)
        file.write(b"\n" * 30_000_000)
    for _ in range(3):
        started = time.monotonic()
        shown = (await desk.trail(stored["request_id"])).json()
        assert time.monotonic() - started < 2
        assert shown["tool_call"] == NOT_FOUND
        assert shown["decision"]["state"] == "not_yet"
    assert set(logged(caplog, "trail.unreadable")) >= {("audit", "TimeoutError")}
    with pytest.raises(TimeoutError):
        list(trail.lines_with(desk.audit_log, b"x", time.monotonic() + 0.05))
    write(desk.audit_log, audit_line(stored))
    monkeypatch.setattr(trail, "READ_SECONDS", 5.0)
    assert (await desk.trail(stored["request_id"])).json()["tool_call"]["state"] == "found"


async def test_decisions_go_on_while_trails_are_stuck(
    desk: Desk, writer: FakeWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """읽는 스레드 둘이 모두 답하지 않는 디스크에 걸렸다. 승인은 되고 조회는 시한에 끝난다."""
    monkeypatch.setattr(trail, "READ_SECONDS", 1.0)
    running: list[int] = []
    most = 0
    real = trail.lines_with

    def stuck(path: Path, needle: bytes, deadline: float) -> Any:
        nonlocal most
        running.append(1)
        most = max(most, len(running))
        time.sleep(2)
        running.pop()
        return real(path, needle, deadline)

    monkeypatch.setattr(trail, "lines_with", stuck)
    stored, other = writer.add(), writer.add()
    started = time.monotonic()
    trails = [asyncio.create_task(desk.trail(stored["request_id"])) for _ in range(5)]
    await asyncio.sleep(0.2)
    assert (await desk.approve(stored["request_id"])).json()["status"] == "executed"
    assert (await desk.reject(other["request_id"])).json()["status"] == "rejected"
    assert time.monotonic() - started < 1
    assert not any(task.done() for task in trails)
    for response in await asyncio.gather(*trails):
        shown = response.json()
        assert [shown[name]["state"] for name in STAGES] == ["not_found"] * 3
    assert time.monotonic() - started < 1.9
    assert most == trail.MAX_READS


async def test_a_failed_trail_does_not_stop_decisions(
    desk: Desk, opa: FakeOpa, writer: FakeWriter
) -> None:
    opa.script = lambda rule, question: (500, {}) if rule == "view" else None
    stored = writer.add()
    assert refusal(await desk.trail(stored["request_id"])) == (503, "policy_unavailable", None)
    assert (await desk.approve(stored["request_id"])).json()["status"] == "executed"


async def test_a_policy_that_is_down_hides_everything(writer: FakeWriter, tmp_path: Path) -> None:
    down = f"http://127.0.0.1:{closed_port()}"
    async for desk in open_desk(down, writer.url, tmp_path / "records" / "approvals.jsonl"):
        answers = [await desk.trail(number) for number in (writer.add()["request_id"], MISSING)]
        assert [refusal(x) for x in answers] == [(503, "policy_unavailable", None)] * 2
        assert answers[0].content == answers[1].content
