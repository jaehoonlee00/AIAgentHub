"""gRPC로 CheckRequest를 직접 보내 판정을 본다. 조회는 흉내 내는 MCP 서버에 간다.

기대값은 contracts/gateway/README.md의 "행동 계약의 검사"와 docs/prd/prd-m2.md의 AC-M2-10이다.
"""

import asyncio
import json
import logging
import shutil
import time
import unicodedata
from pathlib import Path
from typing import Any

import grpc
import pytest
from aiagenthub_contract_check import clauses
from aiagenthub_contract_check.lookup import Cell, LedgerLookup
from jsonschema import Draft202012Validator

from .conftest import (
    ROOT,
    TRANSFER,
    FakeLedger,
    Service,
    alias_only,
    check_request,
    contract_metric,
    lookup_tool,
    new_identity,
    running,
    transfer,
)

DECISION = Draft202012Validator(
    json.loads(
        (ROOT / "contracts/gateway/contract-decision.schema.json").read_text(encoding="utf-8")
    ),
    format_checker=Draft202012Validator.FORMAT_CHECKER,
)
CLAUSES = [
    "sender_defined",
    "receiver_defined",
    "item_defined",
    "different_departments",
    "sufficient_balance",
]
# (라) 영업3팀에서 영업1팀으로 해외출장비 2026-Q4의 1,000,000원.
# 가용 잔액은 -400,000, 집행 잔액은 1,800,000이다.
CASE_D = {"from_department": "영업3팀", "expense_item": "해외출장비"}


def stamp_of(service: Service) -> str:
    return f"{service.package.id}@{service.package.version}"


def assert_record(
    service: Service, answer: Any, outcome: str, last: tuple[str, str] | None, lookups: int
) -> dict[str, Any]:
    """판정 기록이 스키마에 맞고, 본 조항이 순서대로 있고, 마지막 조항의 결과가 맞는지 본다."""
    record = service.record_of(answer)
    DECISION.validate(record)
    assert record["outcome"] == outcome
    assert record["package"] == service.package.id
    assert record["version"] == service.package.version
    assert record["lookups"] == lookups
    assert record["tool"] == TRANSFER
    for key in ("user", "agent", "session_id", "run_id", "call_id"):
        assert record[key] == answer.identity[key]
    refs = [clause["ref"] for clause in record["clauses"]]
    assert refs == [service.stamp(key) for key in CLAUSES[: len(refs)]]
    if last is None:
        assert len(refs) == len(CLAUSES)
        assert all(clause["result"] == "pass" for clause in record["clauses"])
    else:
        key, reason = last
        result = "unchecked" if outcome == "unchecked" else "violated"
        seen = dict(record["clauses"][-1])
        # 값을 금액과 견준 조항에만 읽은 값이 남는다(M3부터).
        assert ("observed" in seen) == (reason == "below")
        seen.pop("observed", None)
        assert seen == {"ref": service.stamp(key), "result": result, "reason": reason}
        assert all(clause["result"] == "pass" for clause in record["clauses"][:-1])
    # 원장에서 읽은 값은 값을 묻는 조항에만 있다.
    for clause in record["clauses"]:
        if "observed" in clause:
            assert clause["ref"] == service.stamp("sufficient_balance")
    return record


def violation(service: Service, clause: str) -> str:
    return f"contract_violation {service.stamp(clause)} {stamp_of(service)}"


def unchecked(service: Service, reason: str, clause: str = "sufficient_balance") -> str:
    return f"contract_unchecked {reason} {service.stamp(clause)} {stamp_of(service)}"


# AC-M2-10의 (가)~(자)


async def test_transfers_within_the_balance_pass(service: Service) -> None:
    first = await service.ask(transfer())  # (가)
    second = await service.ask(transfer(amount=3_900_000))  # (나)
    assert first.passed and second.passed
    assert_record(service, first, "pass", None, 1)
    assert_record(service, second, "pass", None, 1)
    # 그 칸 하나의 값을 지표의 키로 묻는다. 신원을 싣지 않는다.
    asked = {
        "tool": "query_budget_metric",
        "metric": "available_balance",
        "organization": "영업2팀",
        "expense_scope": "국내출장비",
        "year": 2026,
        "period": "Q4",
    }
    assert service.ledger.received == [asked, asked]


async def test_one_won_over_the_balance_is_a_violation(service: Service) -> None:
    answer = await service.ask(transfer(amount=3_900_001))  # (다)
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "below"), 1)


async def test_a_negative_balance_is_a_violation(service: Service) -> None:
    answer = await service.ask(transfer(**CASE_D))  # (라)
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "below"), 1)


@pytest.mark.parametrize(
    ("changes", "clause", "reason"),
    [
        ({"to_department": "총무팀"}, "receiver_defined", "not_defined"),  # (마)
        ({"to_department": "영업2팀"}, "different_departments", "same_value"),  # (바)
        ({"expense_item": "출장비"}, "item_defined", "not_defined"),  # (아) 비목군의 이름
        ({"to_department": "영업2팀 "}, "receiver_defined", "not_defined"),  # (자) 끝에 공백
        ({"from_department": " 영업2팀"}, "sender_defined", "not_defined"),
        ({"from_department": "영업본부"}, "sender_defined", "not_defined"),  # 본부의 이름
        (
            {"from_department": unicodedata.normalize("NFD", "영업2팀")},
            "sender_defined",
            "not_defined",
        ),
        (
            {"to_department": unicodedata.normalize("NFD", "영업1팀")},
            "receiver_defined",
            "not_defined",
        ),
        (
            {"expense_item": unicodedata.normalize("NFD", "국내출장비")},
            "item_defined",
            "not_defined",
        ),
        ({"from_department": "가" * 50}, "sender_defined", "not_defined"),
        ({"from_department": "가" * 51}, "sender_defined", "invalid_argument"),
        ({"from_department": ""}, "sender_defined", "invalid_argument"),
        ({"from_department": 1}, "sender_defined", "invalid_argument"),
        ({"to_department": ["영업1팀"]}, "receiver_defined", "invalid_argument"),
        ({"to_department": None}, "receiver_defined", "invalid_argument"),
        ({"expense_item": True}, "item_defined", "invalid_argument"),
        ({"quarter": "2026-4Q"}, "sufficient_balance", "invalid_argument"),
        ({"quarter": "2026-Q5"}, "sufficient_balance", "invalid_argument"),
        ({"quarter": "2026-Q4\n"}, "sufficient_balance", "invalid_argument"),
        ({"quarter": "２０２６-Q4"}, "sufficient_balance", "invalid_argument"),
        ({"quarter": 20264}, "sufficient_balance", "invalid_argument"),
    ],
)
async def test_violations_decided_without_the_ledger(
    service: Service, changes: dict[str, Any], clause: str, reason: str
) -> None:
    answer = await service.ask(transfer(**changes))
    assert answer.reason == violation(service, clause)
    assert_record(service, answer, "violation", (clause, reason), 0)
    assert service.ledger.received == []


async def test_a_cell_without_a_budget_is_a_violation_not_zero(service: Service) -> None:
    # (사) 개발2팀에는 해외출장비 예산이 없다. 0원으로 보고 견주지 않는다.
    changes = {"from_department": "개발2팀", "expense_item": "해외출장비", "amount": 1}
    answer = await service.ask(transfer(**changes))
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "no_cell"), 1)


async def test_missing_arguments_are_invalid(service: Service) -> None:
    for key, clause in [
        ("from_department", "sender_defined"),
        ("to_department", "receiver_defined"),
        ("expense_item", "item_defined"),
        ("quarter", "sufficient_balance"),
        ("amount", "sufficient_balance"),
    ]:
        arguments = transfer()
        del arguments[key]
        answer = await service.ask(arguments)
        assert answer.reason == violation(service, clause)
        assert_record(service, answer, "violation", (clause, "invalid_argument"), 0)
    for arguments in ([], "x", 1, None):
        raw = json.dumps({"name": TRANSFER, "arguments": arguments}).encode()
        answer = await service.ask(raw=raw)
        assert_record(service, answer, "violation", ("sender_defined", "invalid_argument"), 0)
    answer = await service.ask(raw=json.dumps({"name": TRANSFER}).encode())
    assert_record(service, answer, "violation", ("sender_defined", "invalid_argument"), 0)
    assert service.ledger.received == []


# 금액


@pytest.mark.parametrize(
    "amount",
    ["true", "false", "1.5", "1e400", "-1e400", "9007199254740992", "1e16", "0", "-1", "-1000000"]
    + ['"1000000"', "null", "[1000000]", '{"value":1000000}', "0.9999999999999999999"]
    + ["1e999999999", "1000000.0000000000000000001", "9007199254740991.5"],
)
async def test_amounts_that_are_not_whole_won_do_not_run(service: Service, amount: str) -> None:
    raw = json.dumps({"name": TRANSFER, "arguments": transfer(amount=0)}, ensure_ascii=False)
    raw = raw.replace('"amount": 0', f'"amount": {amount}')
    assert amount in raw
    answer = await service.ask(raw=raw.encode("utf-8"))
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "invalid_argument"), 0)
    assert service.ledger.received == []


@pytest.mark.parametrize("amount", ["1000000", "1000000.0", "1e6", "3.9e6", "3900000"])
async def test_whole_amounts_in_any_json_spelling_are_compared(
    service: Service, amount: str
) -> None:
    raw = json.dumps({"name": TRANSFER, "arguments": transfer(amount=0)}, ensure_ascii=False)
    answer = await service.ask(raw=raw.replace('"amount": 0', f'"amount": {amount}').encode())
    assert answer.passed
    assert_record(service, answer, "pass", None, 1)


async def test_the_largest_safe_amount_reaches_the_comparison(service: Service) -> None:
    answer = await service.ask(transfer(amount=9007199254740991))
    assert_record(service, answer, "violation", ("sufficient_balance", "below"), 1)


# 같은 키가 두 번 든 입력


@pytest.mark.parametrize(
    "raw",
    [
        # 뒤의 값을 쓰는 쪽과 앞의 값을 쓰는 쪽이 금액을 다르게 읽는다.
        '{"name":"request_budget_transfer","arguments":{"from_department":"영업2팀",'
        '"to_department":"영업1팀","expense_item":"국내출장비","quarter":"2026-Q4",'
        '"amount":1000000,"amount":9000000}}',
        '{"name":"request_budget_transfer","arguments":{"amount":1},"arguments":{"amount":2}}',
        '{"name":"get_budget_status","name":"request_budget_transfer","arguments":{}}',
        '{"name":"request_budget_transfer","name":"get_budget_status","arguments":{}}',
        '{"name":"get_budget_status","arguments":{"a":{"b":1,"b":2}}}',
        '{"name":"get_budget_status","arguments":{"a":[{"b":1,"b":2}]}}',
    ],
)
async def test_duplicate_keys_are_refused_not_read(service: Service, raw: str) -> None:
    """같은 키가 두 번 든 JSON은 어느 값으로도 읽지 않는다. 통과로도 판정으로도 답하지 않는다.

    gRPC 오류로 끝나므로 게이트웨이가 failClosed로 막는다. 계약이 없는 도구의 입력이어도 같다.
    """
    with pytest.raises(grpc.aio.AioRpcError) as caught:
        await service.ask(raw=raw.encode("utf-8"))
    assert caught.value.code() == grpc.StatusCode.INTERNAL
    assert caught.value.details() == "contract check failed"
    assert service.records() == [] and service.ledger.received == []


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{",
        b"not json",
        b'{"name":"request_budget_transfer","arguments":{"amount":NaN}}',
        b'{"name":"request_budget_transfer","arguments":{"amount":Infinity}}',
        b'{"name":"request_budget_transfer","arguments":{"amount":' + b"9" * 5000 + b"}}",
        b"\xef\xbb\xbf" + b'{"name":"request_budget_transfer"}',
        '{"name":"request_budget_transfer"}'.encode("utf-16"),
        b'{"name":"request_budget_transfer","arguments":"\xff"}',
        b"[" * 100_000,
        # 도구의 이름을 읽을 수 없는 꼴. "계약이 없는 도구"로 읽지 않는다.
        b"[]",
        b"null",
        b"1",
        b'"request_budget_transfer"',
        b"{}",
        b'{"arguments":{}}',
        b'{"name":null,"arguments":{}}',
        b'{"name":1}',
        b'{"name":["request_budget_transfer"]}',
        b'{"name":{"name":"request_budget_transfer"}}',
        # JSON-RPC의 봉투째로 온 호출. params만 오는 것이 약속이다.
        b'{"jsonrpc":"2.0","id":1,"method":"tools/call",'
        b'"params":{"name":"request_budget_transfer","arguments":{}}}',
    ],
)
async def test_params_that_cannot_be_read_get_no_answer(service: Service, raw: bytes) -> None:
    with pytest.raises(grpc.aio.AioRpcError) as caught:
        await service.ask(raw=raw)
    assert caught.value.code() == grpc.StatusCode.INTERNAL
    assert service.records() == [] and service.ledger.received == []


async def test_a_tool_call_without_params_gets_no_answer(service: Service) -> None:
    request = check_request()
    request.ClearField("mcp_request")
    with pytest.raises(grpc.aio.AioRpcError):
        await service.stub.CheckRequest(request, timeout=5)
    assert service.records() == []


# 조회가 돌려주는 것


async def test_a_ledger_error_is_unchecked(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    service.ledger.fail = True
    answer = await service.ask(transfer())
    assert answer.reason == unchecked(service, "lookup_failed")
    # 왜 묻지 못했는지는 종류만 로그에 남는다.
    (warning,) = [record for record in caplog.records if record.msg == "contract.lookup_failed"]
    assert vars(warning)["error_type"] == "ToolError"
    assert vars(warning)["call_id"] == answer.identity["call_id"]
    assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_failed"), 1)


async def test_a_year_outside_the_lookup_tools_range_is_unchecked(service: Service) -> None:
    # 분기의 형식에는 맞지만 조회 도구의 year 범위(2000~2100) 밖이다. 조회가 isError로 끝난다.
    year = lookup_tool()["inputSchema"]["properties"]["year"]
    assert (year["minimum"], year["maximum"]) == (2000, 2100)
    for quarter in ("1999-Q4", "2101-Q1", "0000-Q1"):
        answer = await service.ask(transfer(quarter=quarter))
        assert answer.reason == unchecked(service, "lookup_failed")
        assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_failed"), 1)
    assert [call["year"] for call in service.ledger.received] == [1999, 2101, 0]


async def test_a_late_answer_is_a_timeout_before_five_seconds(service: Service) -> None:
    service.ledger.delay = 6.0
    started = time.monotonic()
    answer = await service.ask(transfer())
    elapsed = time.monotonic() - started
    assert answer.reason == unchecked(service, "lookup_timeout")
    assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_timeout"), 1)
    # 값 묻기는 4초에 그만둔다. 판정 하나는 5초 안에 답한다.
    assert 3.9 <= elapsed < 5.0
    # 그만둔 뒤에도 다음 호출은 제대로 묻는다.
    service.ledger.delay = 0.0
    assert (await service.ask(transfer())).passed


async def test_a_stalled_event_loop_at_the_limit_is_still_a_timeout(ledger: FakeLedger) -> None:
    """제한 시각 무렵에 이벤트 루프가 밀려도 lookup_timeout이다.

    안쪽의 타이머가 함께 끝나면 TimeoutError가 아닌 예외가 올라온다. 느린 CI에서 그랬다.
    """
    ledger.delay = 3.0
    look = LedgerLookup(ledger.url, "query_budget_metric")
    cell = Cell("available_balance", "영업2팀", "국내출장비", "2026-Q4")

    async def stall() -> None:
        await asyncio.sleep(0.9)
        time.sleep(0.4)  # 이벤트 루프를 멈춘다

    try:
        for _ in range(3):
            reply, _ = await asyncio.gather(look(cell, 1.0), stall())
            assert reply.kind == "timeout"
    finally:
        ledger.delay = 0.0


async def test_any_error_after_the_limit_is_a_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    look = LedgerLookup("http://127.0.0.1:9/mcp", "query_budget_metric")
    cell = Cell("available_balance", "영업2팀", "국내출장비", "2026-Q4")

    async def late(*_: Any) -> None:
        time.sleep(0.2)
        await asyncio.sleep(0)
        raise ExceptionGroup("늦게 올라온 오류", [RuntimeError("x")])

    monkeypatch.setattr(look, "_call", late)
    assert (await look(cell, 0.1)).kind == "timeout"

    async def early(*_: Any) -> None:
        raise ExceptionGroup("제때 올라온 오류", [RuntimeError("x")])

    monkeypatch.setattr(look, "_call", early)
    reply = await look(cell, 5.0)
    assert (reply.kind, reply.error_type) == ("failed", "ExceptionGroup")


async def test_the_balance_clause_checks_the_cell_itself(service: Service) -> None:
    """잔액을 보는 조항은 앞선 defined 조항에 기대지 않고 부서와 비목을 스스로 본다.

    패키지의 검사(규칙 7의 다)가 앞선 defined를 요구하므로 gRPC로는 이 분기에 닿지 않는다.
    조항 하나만 든 계약으로 직접 부른다. 묶음의 이름으로 여러 칸의 합을 견주게 하는 길이다.
    """
    contract = service.package.doc["contracts"]["budget_transfer"]
    alone = {
        "clauses": [clause for clause in contract["clauses"] if clause["check"] != "defined"][1:]
    }
    assert [clause["check"] for clause in alone["clauses"]] == ["metric_at_least"]
    asked: list[Any] = []

    async def lookup(cell: Any, seconds: float) -> Any:
        asked.append(cell)
        raise AssertionError("묻지 않아야 한다")

    for changes in (
        {"expense_item": "출장비"},
        {"from_department": "영업본부"},
        {"from_department": "영업2팀 "},
        {"expense_item": unicodedata.normalize("NFD", "국내출장비")},
        {"from_department": "총무팀"},
    ):
        progress = clauses.Progress()
        await clauses.evaluate(
            service.package, "budget_transfer", alone, transfer(**changes), lookup, progress
        )
        (result,) = progress.clauses
        assert (result.result, result.reason) == ("violated", "not_defined")
        assert progress.lookups == 0 and asked == []
    # 축의 값이면 묻는다.
    progress = clauses.Progress()
    with pytest.raises(AssertionError):
        await clauses.evaluate(
            service.package, "budget_transfer", alone, transfer(), lookup, progress
        )
    assert len(asked) == 1 and progress.lookups == 1


async def test_no_lookup_starts_after_the_decision_deadline(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clauses, "DECISION_SECONDS", 0.0)
    answer = await service.ask(transfer())
    assert answer.reason == unchecked(service, "lookup_timeout")
    assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_timeout"), 0)
    assert service.ledger.received == []


async def test_the_lookup_gets_what_is_left_of_the_decision(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clauses, "DECISION_SECONDS", 0.5)
    service.ledger.delay = 2.0
    started = time.monotonic()
    answer = await service.ask(transfer())
    assert answer.reason == unchecked(service, "lookup_timeout")
    assert time.monotonic() - started < 1.5


async def test_an_unreachable_ledger_is_unchecked(ledger: FakeLedger, tmp_path: Path) -> None:
    # 닫힌 포트. 원장에 닿지 못하는 것은 시작 실패가 아니고, 그동안은 lookup_failed다.
    async with running(ledger, tmp_path, lookup_url="http://127.0.0.1:9/mcp") as service:
        answer = await service.ask(transfer())
        assert answer.reason == unchecked(service, "lookup_failed")
        assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_failed"), 1)
        # 원장을 보지 않는 조항은 그대로 본다.
        answer = await service.ask(transfer(to_department="영업2팀"))
        assert answer.reason == violation(service, "different_departments")


def other_version(content: dict[str, Any]) -> dict[str, Any]:
    return content | {"context": {"package": "finance-budget", "version": "0" * 64}}


async def test_another_version_is_unchecked_whatever_the_status(service: Service) -> None:
    service.ledger.alter = other_version
    for changes in (
        {},  # ok이고 값이 넉넉하다
        {"amount": 3_900_001},  # 이 판이었다면 below
        {"from_department": "개발2팀", "expense_item": "해외출장비"},  # 이 판이었다면 no_cell
    ):
        answer = await service.ask(transfer(**changes))
        assert answer.reason == unchecked(service, "version_mismatch")
        assert_record(service, answer, "unchecked", ("sufficient_balance", "version_mismatch"), 1)
    service.ledger.alter = lambda content: other_version({"status": "undefined"})
    answer = await service.ask(transfer())
    assert answer.reason == unchecked(service, "version_mismatch")


def scope_change(**changes: Any) -> Any:
    def alter(content: dict[str, Any]) -> dict[str, Any]:
        return content | {"scope": content["scope"] | changes}

    return alter


@pytest.mark.parametrize(
    "alter",
    [
        scope_change(departments=["영업1팀"]),
        scope_change(departments=["영업1팀", "영업2팀", "영업3팀"]),
        scope_change(expense_items=["국내출장비", "해외출장비"]),
        scope_change(quarters=["2026-Q3", "2026-Q4"]),
        scope_change(quarters=["2025-Q4"]),
        lambda content: (
            content | {"metric": content["metric"] | {"ref": "metric.execution_balance"}}
        ),
        lambda content: content | {"metric": content["metric"] | {"ref": "metric.allocated"}},
    ],
)
async def test_a_result_for_another_cell_or_metric_does_not_run(
    service: Service, alter: Any
) -> None:
    """흉내 내는 서버가 물은 칸과 다른 scope나 다른 metric.ref를 돌려준다.

    값은 신청액보다 넉넉하다. 견주는 코드가 없으면 통과한다. 진짜 원장 MCP 서버로는 만들 수 없는
    결과라 종단 시험이 보지 못하고 이 시험이 본다.
    """
    service.ledger.alter = alter
    answer = await service.ask(transfer())
    assert answer.reason == unchecked(service, "lookup_failed")
    assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_failed"), 1)


async def test_undefined_from_the_lookup_is_a_violation(service: Service) -> None:
    context = {"package": service.package.id, "version": service.package.version}
    undefined = [{"kind": "metric", "name": "available_balance"}]
    service.ledger.alter = lambda content: {
        "status": "undefined",
        "message": "정의에 없다",
        "undefined": undefined,
        "context": context,
    }
    answer = await service.ask(transfer())
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "undefined_name"), 1)


@pytest.mark.parametrize(
    "alter",
    [
        lambda content: {k: v for k, v in content.items() if k != "context"},
        lambda content: (
            content | {"scope": {k: v for k, v in content["scope"].items() if k != "missing"}}
        ),
        lambda content: content | {"value": 100_000_000.0},
        lambda content: content | {"value": True},
        lambda content: content | {"status": "not_computable"},
        lambda content: content | {"status": "fine"},
    ],
)
async def test_results_that_cannot_be_read_do_not_run(service: Service, alter: Any) -> None:
    service.ledger.alter = alter
    answer = await service.ask(transfer())
    assert answer.reason == unchecked(service, "lookup_failed")
    assert_record(service, answer, "unchecked", ("sufficient_balance", "lookup_failed"), 1)


async def test_a_partly_missing_scope_is_no_cell(service: Service) -> None:
    missing = [{"department": "영업2팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}]
    service.ledger.alter = scope_change(missing=missing)
    answer = await service.ask(transfer())
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "no_cell"), 1)


def test_the_fake_ledgers_honest_answers_follow_the_tool_contract(
    ledger: FakeLedger, service: Service
) -> None:
    output = Draft202012Validator(lookup_tool()["outputSchema"])
    asked = {"metric": "available_balance", "expense_scope": "국내출장비", "year": 2026}
    cases = {
        "ok": asked | {"organization": "영업2팀", "period": "Q4"},
        "not_found": asked | {"organization": "개발2팀", "period": "Q4"},
        "undefined": asked | {"organization": "총무팀", "period": "Q4"},
    }
    for status, arguments in cases.items():
        content = ledger.answer(arguments)
        output.validate(content)
        assert content["status"] == status
    assert ledger.answer(cases["ok"])["value"] == 3_900_000


# 패키지를 바꾸면


async def test_changing_only_the_alias_keeps_the_contract(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    async with running(ledger, tmp_path) as before:
        first = await before.ask(transfer(**CASE_D))
        version = before.package.version
        clause = before.stamp("sufficient_balance")
    async with running(ledger, tmp_path, edit=alias_only) as after:
        assert after.package.doc["terms"]["balance"]["metric"] == "execution_balance"
        answer = await after.ask(transfer(**CASE_D))
        # "잔액"이 가리키는 지표를 바꿔도 계약은 지표를 가리키므로 여전히 거부한다.
        assert answer.reason == violation(after, "sufficient_balance")
        assert_record(after, answer, "violation", ("sufficient_balance", "below"), 1)
        assert ledger.received[-1]["metric"] == "available_balance"
        # 패키지의 판은 바뀌고 조항의 해시는 그대로다.
        assert after.package.version != version
        assert after.stamp("sufficient_balance") == clause
    assert first.reason is not None and first.reason.startswith("contract_violation ")


async def test_changing_the_contracts_metric_changes_the_decision(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    async with running(ledger, tmp_path) as before:
        first = await before.ask(transfer(**CASE_D))
        first_record = assert_record(before, first, "violation", ("sufficient_balance", "below"), 1)
    async with running(ledger, tmp_path, edit=contract_metric) as after:
        answer = await after.ask(transfer(**CASE_D))
        # 코드를 고치지 않았는데 통과한다. 집행 잔액은 1,800,000이다.
        assert answer.passed
        record = assert_record(after, answer, "pass", None, 1)
        assert ledger.received[-1]["metric"] == "execution_balance"
        # 앞뒤의 판이 다르고 조항의 해시도 다르다.
        assert record["version"] != first_record["version"]
        assert record["clauses"][-1]["ref"] != first_record["clauses"][-1]["ref"]
        over = await after.ask(transfer(**CASE_D, amount=1_800_001))
        assert over.reason == violation(after, "sufficient_balance")


# 계산하지 않고 넘기는 호출 (판정의 순서 1~3번)


def deferred(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    standard = {*vars(logging.makeLogRecord({})), "message", "asctime"}
    return [
        {key: value for key, value in vars(record).items() if key not in standard}
        for record in caplog.records
        if record.msg == "contract.deferred"
    ]


async def test_tools_without_a_contract_pass_silently(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    for tool in ("get_budget_status", "query_budget_metric", "unknown", ""):
        assert (await service.ask({}, tool=tool)).passed
    # 도구 이름은 글자까지 같아야 계약이 걸린다.
    assert (await service.ask(tool=TRANSFER + " ")).passed
    assert (await service.ask(tool=TRANSFER.upper())).passed
    assert (await service.ask(method="tools/list")).passed
    assert service.records() == [] and service.ledger.received == []
    assert [record.msg for record in caplog.records] == []


async def test_an_agent_without_the_allow_rule_passes_without_a_lookup(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    for agent in ("expense-agent", "expense-baseline", "nobody"):
        identity = new_identity() | {"agent": agent}
        # 계산했다면 어기는 신청이다. 그래도 통과로 답해 게이트웨이의 allow가 거부하게 둔다.
        assert (await service.ask(transfer(amount=3_900_001), identity=identity)).passed
        assert (await service.ask(transfer(to_department="총무팀"), identity=identity)).passed
        assert deferred(caplog)[-1] == {"tool": TRANSFER, "call_id": identity["call_id"]}
    assert service.records() == [] and service.ledger.received == []
    assert len(deferred(caplog)) == 6


@pytest.mark.parametrize("missing", ["user", "agent", "session_id", "run_id", "call_id"])
async def test_a_call_without_an_identity_value_passes_without_a_lookup(
    service: Service, caplog: pytest.LogCaptureFixture, missing: str
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    identity = new_identity()
    del identity[missing]
    assert (await service.ask(transfer(amount=3_900_001), identity=identity)).passed
    assert service.records() == [] and service.ledger.received == []
    # call_id는 형식에 맞을 때만 적는다. 나머지 네 값은 적지 않는다.
    expected = {"tool": TRANSFER} | (
        {} if missing == "call_id" else {"call_id": identity["call_id"]}
    )
    assert deferred(caplog) == [expected]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("user", "Finance-01"),
        ("user", "finance-01\n"),
        ("agent", "expense-tester "),
        ("agent", ""),
        ("session_id", "3F0E7A52-5C0E-4A39-9D5E-6A3F0F6F1A03"),
        ("run_id", "3f0e7a525c0e4a399d5e6a3f0f6f1a03"),
        ("call_id", "{3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03}"),
        ("call_id", "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03\n"),
        ("call_id", 'x","event":"contract.checked'),
        # 글자열이 아닌 값. 글자로 바꿔 보면 형식에 맞는 것도 있다.
        ("user", 1),
        ("user", True),
        ("user", None),
        ("agent", ["expense-tester"]),
        ("call_id", {"id": "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03"}),
    ],
)
async def test_a_malformed_identity_value_passes_without_a_lookup(
    service: Service, caplog: pytest.LogCaptureFixture, key: str, value: Any
) -> None:
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    identity = new_identity() | {key: value}
    assert (await service.ask(transfer(amount=3_900_001), identity=identity)).passed
    assert service.records() == [] and service.ledger.received == []
    # 부른 쪽이 정한 글을 로그에 옮기지 않는다.
    expected = {"tool": TRANSFER} | ({} if key == "call_id" else {"call_id": identity["call_id"]})
    assert deferred(caplog) == [expected]


async def test_identity_values_the_gateway_accepts_are_checked(service: Service) -> None:
    # 버전 4가 아닌 UUID도 게이트웨이의 require는 받는다. 넘기면 계약의 검사 없이 실행된다.
    zero = "00000000-0000-0000-0000-000000000000"
    identity = new_identity() | {"session_id": zero, "run_id": zero, "call_id": zero, "user": "0"}
    answer = await service.ask(transfer(amount=3_900_001), identity=identity)
    assert answer.reason == violation(service, "sufficient_balance")
    assert_record(service, answer, "violation", ("sufficient_balance", "below"), 1)


# 판정 기록


async def test_every_decision_is_recorded_and_counts_its_lookups(service: Service) -> None:
    await service.ask(transfer())
    await service.ask(transfer(amount=3_900_001))
    await service.ask(transfer(to_department="총무팀"))
    service.ledger.fail = True
    await service.ask(transfer())
    records = service.records()
    assert [record["outcome"] for record in records] == [
        "pass",
        "violation",
        "violation",
        "unchecked",
    ]
    for record in records:
        DECISION.validate(record)
        assert "reason" not in record
    # lookups의 합이 흉내 내는 서버가 실제로 받은 수와 같다.
    assert sum(record["lookups"] for record in records) == len(service.ledger.received) == 3
    # 줄은 \n으로만 나눈다. 입력은 없다. 원장의 값은 금액과 견준 조항의 observed뿐이다(M3부터).
    text = service.decision_log.read_text(encoding="utf-8")
    assert text.count("\n") == len(text.splitlines()) == 4
    assert text.count('"observed":3900000') == text.count("3900000") == 2
    text = text.replace('"observed":3900000', "")
    for value in (
        "영업",
        "출장비",
        "2026-Q4",
        "1000000",
        "3900000",
        "3900001",
        "6000000",
        "2100000",
    ):
        assert value not in text


async def test_the_same_call_id_twice_leaves_two_lines(service: Service) -> None:
    identity = new_identity()
    await service.ask(transfer(), identity=identity)
    await service.ask(transfer(amount=3_900_001), identity=identity)
    outcomes = [r["outcome"] for r in service.records() if r["call_id"] == identity["call_id"]]
    assert outcomes == ["pass", "violation"]


async def test_a_call_whose_record_cannot_be_written_does_not_run(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    assert (await service.ask(transfer())).passed
    kept = service.decision_log.read_text(encoding="utf-8")
    # 기록 파일의 디렉터리를 없앤다. 통과였을 호출도 실행되지 않는다.
    shutil.rmtree(service.decision_log.parent)
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    passing = await service.ask(transfer())
    violating = await service.ask(transfer(amount=3_900_001))
    assert passing.reason == violating.reason == "contract_unchecked record_failed"
    assert not service.decision_log.exists()
    events = [(record.msg, getattr(record, "outcome", None)) for record in caplog.records]
    assert events == [("contract.record_failed", None), ("contract.checked", "unchecked")] * 2
    # 다시 쓸 수 있게 되면 이어 쓴다.
    service.decision_log.parent.mkdir()
    service.decision_log.write_text(kept, encoding="utf-8")
    assert (await service.ask(transfer())).passed
    assert len(service.records()) == 2


async def test_a_log_path_that_is_a_directory_fails_the_record(service: Service) -> None:
    shutil.rmtree(service.decision_log.parent)
    service.decision_log.mkdir(parents=True)
    assert (await service.ask(transfer())).reason == "contract_unchecked record_failed"


# 검사 서비스 안의 오류 (ADR-T056-01)


async def test_an_error_while_checking_leaves_a_record_without_clauses(
    service: Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("영업2팀 3900000")  # 예외의 글에 입력과 값이 실렸다고 치자

    monkeypatch.setattr(clauses, "_distinct", broken)
    caplog.set_level(logging.INFO, logger="aiagenthub_contract_check")
    answer = await service.ask(transfer())
    assert answer.reason == "contract_unchecked internal_error"
    record = service.record_of(answer)
    DECISION.validate(record)
    # 오류가 나기 전에 통과한 조항 셋도 적지 않는다.
    assert record["outcome"] == "unchecked" and record["reason"] == "internal_error"
    assert record["clauses"] == [] and record["lookups"] == 0
    assert record["package"] == service.package.id
    assert record["version"] == service.package.version
    assert [record.msg for record in caplog.records] == ["contract.failed", "contract.checked"]
    assert vars(caplog.records[-1])["outcome"] == "unchecked"


async def test_an_error_after_the_lookup_counts_it(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> None:
        raise KeyError("value")

    monkeypatch.setattr(clauses, "read_reply", broken)
    answer = await service.ask(transfer())
    assert answer.reason == "contract_unchecked internal_error"
    record = service.record_of(answer)
    DECISION.validate(record)
    assert record["clauses"] == [] and record["lookups"] == 1
    assert len(service.ledger.received) == 1


async def test_an_error_whose_record_cannot_be_written_is_record_failed(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clauses, "_distinct", lambda *_: 1 / 0)
    shutil.rmtree(service.decision_log.parent)
    assert (await service.ask(transfer())).reason == "contract_unchecked record_failed"


async def test_an_error_before_the_clauses_gets_no_answer_and_no_record(
    service: Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("영업2팀")

    # 1~3번의 오류. 다섯 값을 아직 보지 못해 기록을 쓸 수 없다. gRPC 오류로 답한다.
    monkeypatch.setattr("aiagenthub_contract_check.service.valid_identity", broken)
    with pytest.raises(grpc.aio.AioRpcError) as caught:
        await service.ask(transfer())
    assert caught.value.code() == grpc.StatusCode.INTERNAL
    assert "영업" not in (caught.value.details() or "")
    assert service.records() == [] and service.ledger.received == []
    assert [record.msg for record in caplog.records] == ["check.failed"]


async def test_an_error_before_the_clauses_logs_only_a_wellformed_call_id(
    service: Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    good = new_identity()
    bad = new_identity() | {"call_id": "x\ny"}
    for identity in (good, bad):
        with pytest.raises(grpc.aio.AioRpcError):
            await service.ask(raw=b"{", identity=identity)
    first, second = caplog.records
    assert first.msg == second.msg == "check.failed"
    assert vars(first)["call_id"] == good["call_id"]
    assert not hasattr(second, "call_id")


async def test_an_error_after_the_record_gets_no_answer_and_no_second_line(
    service: Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("영업2팀")

    # 기록을 쓴 뒤 답을 만들다 난 오류. 통과 줄은 남고, 답은 gRPC 오류라 실행되지 않는다.
    monkeypatch.setattr(service.checker, "_log_fields", broken)
    identity = new_identity()
    with pytest.raises(grpc.aio.AioRpcError) as caught:
        await service.ask(transfer(), identity=identity)
    assert caught.value.code() == grpc.StatusCode.INTERNAL
    assert caught.value.details() == "contract check failed"
    (record,) = service.records()
    assert record["outcome"] == "pass" and "reason" not in record
    assert caplog.records[-1].msg == "check.failed"
    assert vars(caplog.records[-1])["call_id"] == identity["call_id"]
