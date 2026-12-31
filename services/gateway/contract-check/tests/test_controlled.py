"""통제 선언에 든 도구의 판정을 본다. 정책은 정해진 답을 주는 가짜 OPA에, 값은 가짜 원장에 묻는다.

기대값은 contracts/gateway/README.md의 "정책의 검사와 통제 선언"과
docs/architecture/m3.md 2절의 "거부되고 실패하는 곳"에서 검사 서비스의 줄이다.
"""

import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any

import grpc
import pytest
from aiagenthub_contract_check import clauses
from aiagenthub_contract_check.controls import Control, ControlsError
from aiagenthub_contract_check.lookup import LedgerLookup
from aiagenthub_contract_check.policy import Question, Verdict
from aiagenthub_contract_check.record import DecisionLog
from aiagenthub_contract_check.service import ContractChecker
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

from .conftest import (
    DATA_VERSION,
    POLICY_PATH,
    ROOT,
    TRANSFER,
    FakeLedger,
    FakeOpa,
    Service,
    allow,
    deny,
    new_controlled_identity,
    new_identity,
    running,
    transfer,
)


def _schema(path: str) -> Validator:
    document = json.loads((ROOT / path).read_text(encoding="utf-8"))
    return Draft202012Validator(document, format_checker=Draft202012Validator.FORMAT_CHECKER)


DECISION = _schema("contracts/gateway/contract-decision.schema.json")
QUESTION = _schema("contracts/policy/input.schema.json")
CLAUSES = [
    "sender_defined",
    "receiver_defined",
    "item_defined",
    "different_departments",
    "sufficient_balance",
]


def record_of(service: Service, answer: Any) -> dict[str, Any]:
    record = service.record_of(answer)
    DECISION.validate(record)
    for key in ("user", "agent", "session_id", "run_id", "call_id", "step_id"):
        assert record[key] == answer.identity[key]
    assert record["tool"] == TRANSFER
    assert record["package"] == service.package.id
    assert record["version"] == service.package.version
    return record


def logged(caplog: pytest.LogCaptureFixture, event: str) -> list[dict[str, Any]]:
    standard = {*vars(logging.makeLogRecord({})), "message", "asctime"}
    return [
        {key: value for key, value in vars(record).items() if key not in standard}
        for record in caplog.records
        if record.msg == event
    ]


def stamp_of(service: Service) -> str:
    return f"{service.package.id}@{service.package.version}"


# 통과


async def test_an_allowed_transfer_passes_and_leaves_what_it_was_decided_on(
    controlled: Service, opa: FakeOpa
) -> None:
    answer = await controlled.ask(transfer())
    assert answer.passed
    record = record_of(controlled, answer)
    assert record["outcome"] == "pass"
    assert record["policy"] == {"outcome": "allow", "data_version": DATA_VERSION}
    assert [clause["ref"] for clause in record["clauses"]] == [
        controlled.stamp(key) for key in CLAUSES
    ]
    assert all(clause["result"] == "pass" for clause in record["clauses"])
    # 통과의 근거가 된 값. 가짜 원장에서 영업2팀 국내출장비 2026-Q4의 가용 잔액은 3,900,000이다.
    assert [clause.get("observed") for clause in record["clauses"]] == [None] * 4 + [3_900_000]
    assert record["lookups"] == 1
    # 정책에 한 번, 원장에 한 번 물었다. 정책이 먼저다.
    assert len(opa.received) == 1 and len(controlled.ledger.received) == 1


async def test_the_question_carries_the_token_identity_and_the_arguments_as_read(
    controlled: Service, opa: FakeOpa
) -> None:
    # 도구의 입력에 사용자나 역할을 끼워 넣어도 물음의 subject는 토큰에서 온 값이다.
    arguments = transfer(user="fin-kim", subject={"id": "fin-kim", "roles": ["finance_officer"]})
    answer = await controlled.ask(arguments)
    (received,) = opa.received
    assert received["path"] == POLICY_PATH
    assert received["content_type"] == "application/json"
    # OPA에 도구 토큰을 넘기지 않는다. 검사 서비스는 토큰을 받지도 않는다.
    assert received["authorization"] is None
    body = json.loads(received["raw"])
    assert set(body) == {"input"}
    QUESTION.validate(body["input"])
    assert body["input"] == {
        "rule": "request",
        "subject": {"id": answer.identity["user"]},
        "agent": answer.identity["agent"],
        "tool": TRANSFER,
        "arguments": arguments,
    }


@pytest.mark.parametrize(
    ("spelling", "sent"),
    [
        ("1000000", "1000000"),
        ("1e6", "1E+6"),
        ("1000000.0", "1000000.0"),
        # 실수로 바꾸면 1이 된다. 읽은 값 그대로 묻는다. 계약의 조항도 같은 값을 본다.
        ("0.9999999999999999999", "0.9999999999999999999"),
        ("9007199254740993", "9007199254740993"),
    ],
)
async def test_numbers_reach_the_policy_as_they_were_read(
    controlled: Service, opa: FakeOpa, spelling: str, sent: str
) -> None:
    raw = (
        '{"name":"request_budget_transfer","arguments":{"from_department":"영업2팀",'
        '"to_department":"영업1팀","expense_item":"국내출장비","quarter":"2026-Q4",'
        f'"amount":{spelling}}}}}'
    )
    await controlled.ask(raw=raw.encode("utf-8"))
    (question,) = opa.questions()
    assert question["arguments"]["amount"] == sent


@pytest.mark.parametrize("arguments", [None, [], "x", 5], ids=["null", "list", "str", "number"])
async def test_arguments_that_are_not_an_object_reach_both_checks_as_empty(
    controlled: Service, opa: FakeOpa, arguments: Any
) -> None:
    raw = json.dumps({"name": TRANSFER, "arguments": arguments}).encode("utf-8")
    answer = await controlled.ask(raw=raw)
    (question,) = opa.questions()
    assert question["arguments"] == {}
    # 가짜 OPA는 허용했다. 계약의 첫 조항이 빈 입력을 거른다.
    assert answer.reason is not None and answer.reason.startswith("contract_violation ")
    assert record_of(controlled, answer)["clauses"][0]["reason"] == "invalid_argument"


async def test_duplicate_keys_get_no_answer_and_never_reach_the_policy(
    controlled: Service, opa: FakeOpa
) -> None:
    """OPA는 같은 키가 두 번 든 JSON에서 뒤의 값을 읽는다. 받은 바이트를 그대로 넘기지 않는다."""
    raw = (
        '{"name":"request_budget_transfer","arguments":{"from_department":"영업2팀",'
        '"to_department":"영업1팀","expense_item":"국내출장비","quarter":"2026-Q4",'
        '"amount":5000000,"amount":5}}'
    )
    with pytest.raises(grpc.RpcError):
        await controlled.ask(raw=raw.encode("utf-8"))
    assert opa.received == [] and controlled.ledger.received == []
    assert controlled.records() == []


# 도구 토큰의 역할과 부서(contracts/gateway/README.md의 "역할과 부서를 싣는 길")


ROLES = ["finance_officer"]


def claimed(roles: Any, owns: Any) -> dict[str, Any]:
    """로그인 신원의 도구 토큰에서 게이트웨이가 넘기는 값."""
    return new_controlled_identity() | {"roles": roles, "owns": owns}


@pytest.mark.parametrize(
    ("roles", "owns"),
    [
        pytest.param(ROLES, ["영업2팀"], id="둘 다 값이 있다"),
        pytest.param([], [], id="둘 다 비었다"),
        pytest.param([f"r{n}" for n in range(8)], ["가" * 50] * 32, id="상한"),
    ],
)
async def test_the_claims_reach_the_policy_as_they_came(
    controlled: Service, opa: FakeOpa, roles: list[str], owns: list[str]
) -> None:
    opa.result = allow("token")
    arguments = transfer(roles=["finance_officer"], owns=["영업1팀"])
    answer = await controlled.ask(arguments, identity=claimed(roles, owns))
    assert answer.passed
    (question,) = opa.questions()
    QUESTION.validate(json.loads(opa.received[0]["raw"])["input"])
    # 빈 목록도 빼지 않는다. 도구의 입력에 끼운 역할은 읽지 않는다.
    assert question["subject"] == {"id": answer.identity["user"], "roles": roles, "owns": owns}
    record = record_of(controlled, answer)
    assert record["policy"] == {"outcome": "allow", "data_version": DATA_VERSION}
    assert not {"roles", "owns", "identity_source"} & record.keys()


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"roles": []}, id="roles만"),
        pytest.param({"owns": []}, id="owns만"),
        pytest.param({"roles": "finance_officer", "owns": []}, id="글자열"),
        pytest.param({"roles": 1, "owns": []}, id="수"),
        pytest.param({"roles": None, "owns": []}, id="null"),
        pytest.param({"roles": {"finance_officer": True}, "owns": []}, id="객체"),
        pytest.param({"roles": ["finance_officer", 1], "owns": []}, id="수가 섞인 목록"),
        pytest.param({"roles": [["finance_officer"]], "owns": []}, id="겹친 목록"),
        pytest.param({"roles": [f"r{n}" for n in range(9)], "owns": []}, id="역할 아홉"),
        pytest.param({"roles": ["finance_officer\n"], "owns": []}, id="줄바꿈이 붙은 역할"),
        pytest.param({"roles": ["Finance"], "owns": []}, id="형식이 틀린 역할"),
        pytest.param({"roles": [""], "owns": []}, id="빈 역할"),
        pytest.param({"roles": [], "owns": "영업2팀"}, id="글자열인 부서"),
        pytest.param({"roles": [], "owns": None}, id="null인 부서"),
        pytest.param({"roles": [], "owns": ["영업2팀", ""]}, id="빈 부서"),
        pytest.param({"roles": [], "owns": ["가" * 51]}, id="51자 부서"),
        pytest.param({"roles": [], "owns": ["영업2팀"] * 33}, id="부서 서른셋"),
    ],
)
async def test_malformed_claims_are_refused_before_the_policy(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture, changes: dict[str, Any]
) -> None:
    """맞는 것만 골라 쓰지 않는다. 하나만 있는 것도 틀린 것이다."""
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    answer = await controlled.ask(transfer(), identity=new_controlled_identity() | changes)
    assert answer.reason == "control_denied identity"
    assert (opa.received, controlled.ledger.received, controlled.records()) == ([], [], [])
    (line,) = logged(caplog, "control.denied")
    assert line["reason"] == "identity"
    assert "finance_officer" not in json.dumps(line) and "roles" not in json.dumps(line)


async def test_claims_are_not_looked_at_for_tools_without_controls(
    controlled: Service, opa: FakeOpa
) -> None:
    identity = new_identity() | {"roles": "finance_officer"}
    answer = await controlled.ask({}, tool="query_budget_metric", identity=identity)
    assert answer.passed and opa.received == []


@pytest.mark.parametrize(
    "result", [allow(), deny("not_requester"), deny("over_limit"), deny("not_permitted")]
)
@pytest.mark.parametrize("roles", [ROLES, []], ids=["역할이 있다", "비었다"])
async def test_a_verdict_from_policy_data_is_not_used_for_a_login(
    controlled: Service,
    opa: FakeOpa,
    caplog: pytest.LogCaptureFixture,
    result: dict[str, Any],
    roles: list[str],
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    opa.result = result
    _unchecked(
        controlled, await controlled.ask(transfer(), identity=claimed(roles, [])), "policy_invalid"
    )
    (line,) = logged(caplog, "policy.unchecked")
    assert line["detail"] == "identity_source"


@pytest.mark.parametrize("source", ["policy_data", "token"])
async def test_without_claims_the_source_is_not_compared(
    controlled: Service, opa: FakeOpa, source: str
) -> None:
    """단계 1의 토큰. 방식이 거꾸로 어긋난 자료(token)는 정책이 스스로 거부한다."""
    opa.result = allow(source)
    assert (await controlled.ask(transfer())).passed
    assert opa.questions()[0]["subject"].keys() == {"id"}


# 정책의 거부. 원장에 묻지 않는다.


@pytest.mark.parametrize("reason", ["not_requester", "over_limit", "not_permitted"])
async def test_a_policy_denial_stops_before_the_contract_and_the_ledger(
    controlled: Service, opa: FakeOpa, reason: str
) -> None:
    opa.result = deny(reason)
    # 계약으로 보면 어기는 신청이다(잔액보다 1원 많다). 정책이 거부하면 거기까지 가지 않는다.
    answer = await controlled.ask(transfer(amount=3_900_001))
    assert answer.reason == f"policy_denied {reason}"
    record = record_of(controlled, answer)
    assert record["outcome"] == "denied"
    assert record["policy"] == {"outcome": "deny", "reason": reason, "data_version": DATA_VERSION}
    assert record["clauses"] == [] and record["lookups"] == 0
    # 권한 없는 사람이 거부의 글로 잔액을 좁혀 알지 못한다. 원장에 묻지 않았다.
    assert controlled.ledger.received == []


async def test_a_denial_reads_the_same_whatever_the_balance(
    controlled: Service, opa: FakeOpa
) -> None:
    opa.result = deny("not_requester")
    answers = [
        await controlled.ask(transfer(amount=amount)) for amount in (1, 3_900_000, 3_900_001)
    ]
    answers.append(await controlled.ask(transfer(to_department="없는팀")))
    answers.append(await controlled.ask(transfer(to_department="영업2팀")))
    assert {answer.reason for answer in answers} == {"policy_denied not_requester"}
    assert controlled.ledger.received == []


# 정책의 판정을 받지 못함. 모두 거부다.


def _unchecked(controlled: Service, answer: Any, reason: str) -> None:
    assert answer.reason == f"policy_unchecked {reason}"
    record = record_of(controlled, answer)
    assert record["outcome"] == "unchecked"
    assert record["policy"] == {"outcome": "unchecked", "reason": reason}
    assert record["clauses"] == [] and record["lookups"] == 0
    assert "reason" not in record
    assert controlled.ledger.received == []


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(None, id="result가 null"),
        pytest.param({}, id="빈 판정"),
        pytest.param({"allow": True}, id="판이 없다"),
        pytest.param({"allow": False, "reason": "not_permitted"}, id="자료 없는 OPA의 기본값"),
        pytest.param(allow() | {"allow": "true"}, id="글자 true"),
        pytest.param(allow() | {"allow": 1}, id="1"),
        pytest.param(allow() | {"data_version": DATA_VERSION.upper()}, id="대문자 판"),
        pytest.param(allow() | {"data_version": DATA_VERSION + "\n"}, id="판 끝의 줄 바꿈"),
        pytest.param({"allow": True, "data_version": DATA_VERSION}, id="자료의 방식이 없다"),
        pytest.param(allow("header"), id="모르는 방식"),
        pytest.param(allow() | {"reason": "over_limit"}, id="허용에 사유"),
        pytest.param(allow() | {"extra": 1}, id="모르는 항목"),
        pytest.param(allow() | {"departments": ["영업2팀"]}, id="목록의 답"),
        pytest.param(allow() | {"allow": False}, id="사유 없는 거부"),
        pytest.param(deny("self_approval"), id="다른 물음의 사유"),
        pytest.param(deny("not_budget_owner"), id="다른 물음의 사유 2"),
        pytest.param(deny("새 사유"), id="모르는 사유"),
        pytest.param([allow()], id="목록"),
        pytest.param(True, id="참"),
    ],
)
async def test_a_verdict_that_does_not_fit_the_contract_is_no_verdict(
    controlled: Service, opa: FakeOpa, result: Any
) -> None:
    opa.result = result
    _unchecked(controlled, await controlled.ask(transfer()), "policy_invalid")


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"{}", id="정의되지 않은 경로의 답"),
        pytest.param(b"", id="빈 본문"),
        pytest.param(b"allow", id="JSON이 아니다"),
        pytest.param(b"[]", id="목록"),
        pytest.param(b'{"result": {"allow": true', id="끊긴 JSON"),
        pytest.param(b"\xff\xfe", id="UTF-8이 아니다"),
        pytest.param(b'{"result":' + b" " * 70_000 + b"{}}", id="큰 답"),
    ],
)
async def test_a_body_that_cannot_be_read_is_no_verdict(
    controlled: Service, opa: FakeOpa, body: bytes
) -> None:
    opa.body = body
    _unchecked(controlled, await controlled.ask(transfer()), "policy_invalid")


@pytest.mark.parametrize("status", [401, 404, 500, 204, 302])
async def test_an_allow_under_another_status_is_no_verdict(
    controlled: Service, opa: FakeOpa, status: int
) -> None:
    opa.status = status
    if status == 302:
        # 다른 곳으로 가라는 답을 따라가지 않는다. 따라갔다면 허용을 받는다.
        opa.headers = {"Location": opa.url + POLICY_PATH + "x"}
    _unchecked(controlled, await controlled.ask(transfer()), "policy_invalid")
    assert len(opa.received) == 1


async def test_a_late_verdict_is_a_timeout_after_one_second(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    opa.delay = 2.5
    started = time.monotonic()
    answer = await controlled.ask(transfer())
    elapsed = time.monotonic() - started
    _unchecked(controlled, answer, "policy_timeout")
    assert 0.9 < elapsed < 2.0, elapsed
    (line,) = logged(caplog, "policy.unchecked")
    assert line["reason"] == "policy_timeout" and line["call_id"] == answer.identity["call_id"]
    # 다시 묻지 않는다.
    assert len(opa.received) == 1


async def test_a_dropped_connection_is_unavailable(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    opa.hang_up = True
    _unchecked(controlled, await controlled.ask(transfer()), "policy_unavailable")
    (line,) = logged(caplog, "policy.unchecked")
    # 예외의 종류만 남긴다. 글에는 주소가 실릴 수 있다.
    assert line["reason"] == "policy_unavailable" and line["detail"].isidentifier()
    assert opa.url not in json.dumps(line)


async def test_a_stopped_policy_engine_is_unavailable_and_lookups_still_pass(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    """OPA가 없으면 선언된 도구의 호출만 거부된다. 조회는 된다."""
    async with running(ledger, tmp_path, policy_url="http://127.0.0.1:9") as service:
        _unchecked(service, await service.ask(transfer()), "policy_unavailable")
        assert (await service.ask({}, tool="get_budget_status")).passed
        assert (await service.ask({}, tool="query_budget_metric")).passed


async def test_the_policy_is_asked_without_the_proxy(
    controlled: Service, opa: FakeOpa, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    assert (await controlled.ask(transfer())).passed
    assert len(opa.received) == 1


# 계약. 정책이 허용한 뒤에 본다.


async def test_a_contract_violation_after_the_policy_allows(
    controlled: Service, opa: FakeOpa
) -> None:
    answer = await controlled.ask(transfer(amount=3_900_001))
    assert answer.reason == (
        f"contract_violation {controlled.stamp('sufficient_balance')} {stamp_of(controlled)}"
    )
    record = record_of(controlled, answer)
    assert record["outcome"] == "violation"
    assert record["policy"] == {"outcome": "allow", "data_version": DATA_VERSION}
    # 거부의 근거도 남는다. 거부의 글에는 값이 없다.
    assert record["clauses"][-1] == {
        "ref": controlled.stamp("sufficient_balance"),
        "result": "violated",
        "reason": "below",
        "observed": 3_900_000,
    }
    assert "3900000" not in answer.reason
    for changes, clause in (
        ({"to_department": "영업2팀"}, "different_departments"),
        ({"to_department": "없는팀"}, "receiver_defined"),
    ):
        refused = await controlled.ask(transfer(**changes))
        assert refused.reason == (
            f"contract_violation {controlled.stamp(clause)} {stamp_of(controlled)}"
        )
        assert all("observed" not in c for c in record_of(controlled, refused)["clauses"])


async def test_a_ledger_that_cannot_answer_is_unchecked_with_the_policy_on_record(
    controlled: Service, opa: FakeOpa
) -> None:
    controlled.ledger.fail = True
    answer = await controlled.ask(transfer())
    assert answer.reason == (
        "contract_unchecked lookup_failed "
        f"{controlled.stamp('sufficient_balance')} {stamp_of(controlled)}"
    )
    record = record_of(controlled, answer)
    assert record["outcome"] == "unchecked"
    assert record["policy"]["outcome"] == "allow"
    assert "observed" not in record["clauses"][-1]


async def test_a_value_that_was_not_compared_is_not_recorded(
    controlled: Service, opa: FakeOpa
) -> None:
    def other_version(content: dict[str, Any]) -> dict[str, Any]:
        return content | {"context": content["context"] | {"version": "0" * 64}}

    controlled.ledger.alter = other_version
    answer = await controlled.ask(transfer())
    assert answer.reason is not None and "version_mismatch" in answer.reason
    assert "observed" not in record_of(controlled, answer)["clauses"][-1]


async def test_the_policy_wait_counts_toward_the_whole_decision(
    controlled: Service, opa: FakeOpa, monkeypatch: pytest.MonkeyPatch
) -> None:
    """판정 전체의 제한은 정책을 기다린 시간부터 잰다. 남은 시간이 없으면 원장에 묻지 않는다."""
    monkeypatch.setattr(clauses, "DECISION_SECONDS", 0.3)
    opa.delay = 0.5
    answer = await controlled.ask(transfer())
    assert answer.reason is not None
    assert answer.reason.startswith("contract_unchecked lookup_timeout ")
    record = record_of(controlled, answer)
    assert record["policy"]["outcome"] == "allow" and record["lookups"] == 0
    assert controlled.ledger.received == []


# 판정 기록. 쓰지 못하면 통과도 거부도 record_failed다(AC-M3-15의 가).


@pytest.mark.parametrize("verdict", ["allow", "deny", "invalid"])
async def test_a_decision_that_cannot_be_recorded_does_not_run(
    controlled: Service, opa: FakeOpa, verdict: str
) -> None:
    opa.result = {"allow": allow(), "deny": deny("over_limit"), "invalid": {}}[verdict]
    shutil.rmtree(controlled.decision_log.parent)
    answer = await controlled.ask(transfer())
    assert answer.reason == "contract_unchecked record_failed"
    assert controlled.records() == []


async def test_an_error_while_asking_the_policy_leaves_a_record_and_does_not_run(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    async def broken(question: Question) -> Verdict:
        raise RuntimeError("예외의 글")

    async with running(ledger, tmp_path, policy_url="http://127.0.0.1:9") as service:
        service.checker._policy = broken
        answer = await service.ask(transfer())
        assert answer.reason == "contract_unchecked internal_error"
        record = record_of(service, answer)
        assert record["outcome"] == "unchecked" and record["reason"] == "internal_error"
        assert "policy" not in record and record["clauses"] == []
        assert ledger.received == []


# 신원과 접수 키, 허용. 넘기지 않고 스스로 거부한다. 기록은 없다.


def _denied(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture, reason: str
) -> dict[str, Any]:
    assert controlled.answers[-1].reason == f"control_denied {reason}"
    # 정책에 묻지 않고 계약도 계산하지 않고 원장에도 묻지 않는다. 판정 기록도 없다.
    assert opa.received == [] and controlled.ledger.received == []
    assert controlled.records() == []
    (line,) = logged(caplog, "control.denied")
    assert line["tool"] == TRANSFER and line["reason"] == reason
    assert logged(caplog, "contract.deferred") == []
    return line


@pytest.mark.parametrize("missing", ["user", "agent", "session_id", "run_id", "call_id", "step_id"])
async def test_a_call_without_an_identity_value_or_the_intake_key_is_denied(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture, missing: str
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    identity = new_controlled_identity()
    del identity[missing]
    await controlled.ask(transfer(), identity=identity)
    line = _denied(controlled, opa, caplog, "identity")
    assert line.get("call_id") == identity.get("call_id")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("user", "Finance-01"),
        ("agent", "expense-tester "),
        ("session_id", "3F0E7A52-5C0E-4A39-9D5E-6A3F0F6F1A03"),
        ("call_id", 'x","event":"contract.checked'),
        ("step_id", ""),
        ("step_id", "3f0e7a525c0e4a399d5e6a3f0f6f1a03"),
        ("step_id", "3F0E7A52-5C0E-4A39-9D5E-6A3F0F6F1A03"),
        ("step_id", "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03\n"),
        ("step_id", 7),
        ("step_id", None),
        # X-Tool-Step-Id 헤더가 둘 온 호출. 게이트웨이가 두 글자열의 목록으로 넘긴다.
        # 두 값이 같아도 거부다.
        (
            "step_id",
            ["3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03", "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a04"],
        ),
        (
            "step_id",
            ["3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03", "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03"],
        ),
        ("step_id", ["3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03"]),
    ],
)
async def test_a_malformed_identity_value_or_intake_key_is_denied(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture, key: str, value: Any
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    identity = new_controlled_identity() | {key: value}
    await controlled.ask(transfer(), identity=identity)
    line = _denied(controlled, opa, caplog, "identity")
    # 부른 쪽이 정한 글을 로그에 옮기지 않는다.
    assert set(line) <= {"tool", "reason", "call_id"}
    assert line.get("call_id") == (None if key == "call_id" else identity["call_id"])


@pytest.mark.parametrize("agent", ["expense-agent", "expense-baseline", "nobody"])
async def test_an_agent_without_the_allow_rule_is_denied_here_not_deferred(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture, agent: str
) -> None:
    """M2에서는 통과로 답하고 게이트웨이의 allow가 거부하게 했다. 선언된 도구는 넘기지 않는다."""
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    identity = new_controlled_identity() | {"agent": agent}
    await controlled.ask(transfer(amount=3_900_001), identity=identity)
    line = _denied(controlled, opa, caplog, "not_allowed")
    assert line["call_id"] == identity["call_id"]


async def test_identity_is_seen_before_the_allow_rule(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    identity = new_identity() | {"agent": "nobody"}  # 접수 키도 없고 허용도 없다
    await controlled.ask(transfer(), identity=identity)
    _denied(controlled, opa, caplog, "identity")


async def test_tools_outside_the_declaration_keep_the_old_order(
    controlled: Service, opa: FakeOpa, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    for tool in ("get_budget_status", "get_transfer_requests", "approve_transfer_request", ""):
        # 접수 키가 없어도, 허용되지 않은 에이전트여도 통과로 넘긴다. 게이트웨이가 가른다.
        assert (await controlled.ask({}, tool=tool, identity=new_identity())).passed
        nobody = new_identity() | {"agent": "nobody"}
        assert (await controlled.ask({}, tool=tool, identity=nobody)).passed
    # 도구 이름은 글자까지 같아야 선언에 걸린다.
    assert (await controlled.ask(tool=TRANSFER + " ", identity=new_identity())).passed
    assert opa.received == [] and controlled.records() == []
    assert caplog.records == []


# 만드는 때


def test_a_declared_tool_without_a_contract_cannot_be_built(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    async def never(question: Question) -> Verdict:
        raise AssertionError

    def build(controls: dict[str, Control], policy: Any) -> ContractChecker:
        return ContractChecker(
            {},
            {"expense-agent": frozenset({TRANSFER})},
            LedgerLookup(ledger.url, "query_budget_metric"),
            DecisionLog(tmp_path / "decisions.jsonl"),
            controls=controls,
            policy=policy,
        )

    with pytest.raises(ControlsError):
        build({TRANSFER: Control("request")}, never)
    assert build({}, None).controlled == []


def test_a_declaration_without_a_way_to_ask_the_policy_cannot_be_built(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    from aiagenthub_context import load_packages

    from .conftest import write_package

    packages = load_packages(write_package(tmp_path / "packages"))
    with pytest.raises(ControlsError):
        ContractChecker(
            packages,
            {"expense-agent": frozenset({TRANSFER})},
            LedgerLookup(ledger.url, "query_budget_metric"),
            DecisionLog(tmp_path / "decisions.jsonl"),
            controls={TRANSFER: Control("request")},
        )
