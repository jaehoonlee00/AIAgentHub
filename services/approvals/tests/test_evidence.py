"""기록 한 줄을 읽는 형식이 계약의 스키마와 같은지 견준다.

스키마의 예를 한 군데씩 바꾼 줄을 만들어, 스키마가 받는 것과 코드가 받는 것이 같은지 본다.
"""

import copy
import json
import re
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from aiagenthub_approvals.evidence import (
    MAX_CLAUSES,
    Decision,
    read_approval,
    read_decision,
    read_tool_call,
)
from jsonschema import Draft202012Validator

from .conftest import CHECKER, RECORD, ROOT

GATEWAY = ROOT / "contracts/gateway"
DECISION = json.loads((GATEWAY / "contract-decision.schema.json").read_text("utf-8"))
AUDIT = json.loads((GATEWAY / "audit-record.schema.json").read_text("utf-8"))
IDENTITY = ("user", "agent", "session_id", "run_id", "call_id", "tool")

# 자리마다 넣어 보는 값. 형식이 틀린 것과, 다른 자리에서라면 맞는 것이 섞여 있다.
VALUES: list[Any] = [
    None,
    True,
    0,
    -1,
    1.5,
    "",
    "x",
    "영업2팀",
    "a" * 65,
    "ab" * 32,
    "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a01",
    "3f0e7a525c0e4a399d5e6a3f0f6f1a01",
    "2026-12-30T01:00:00Z",
    "2026-12-30T01:00:00.123456789+09:00",
    "2026-12-30 01:00:00Z",
    "2026-13-30T01:00:00Z",
    "2026-12-30T01:00:00",
    "20261230T010000Z",
    [],
    ["x"],
    ["x", "y"],
    {},
    *("allow", "deny", "unchecked", "pass", "violation", "violated", "denied", "below"),
    *("policy_timeout", "over_limit", "not_budget_owner", "internal_error"),
    *("attempt", "result", "approve", "executed", "unknown", "tools/call", "request", "MCP"),
]


def _places(value: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    items = value.items() if isinstance(value, dict) else enumerate(value)
    for key, item in items:
        yield (*path, key)
        if isinstance(item, dict | list):
            yield from _places(item, (*path, key))


def changed(example: dict[str, Any], optional: dict[tuple[Any, ...], list[str]]) -> Iterator[Any]:
    """예와, 예에서 한 자리를 지우거나 바꾸거나 더한 것."""
    yield example
    for path in _places(example):
        for value in [*VALUES, KeyError]:
            line = copy.deepcopy(example)
            at: Any = line
            for key in path[:-1]:
                at = at[key]
            if value is KeyError:
                del at[path[-1]]
            else:
                at[path[-1]] = value
            yield line
    for path, names in optional.items():
        for name in [*names, "surprise"]:
            for value in VALUES:
                line = copy.deepcopy(example)
                at = line
                for key in path:
                    at = at[key]
                at.setdefault(name, value)
                yield line


def compare(
    schema: dict[str, Any],
    lines: Iterator[Any],
    read: Callable[[bytes], Any],
    also: Callable[[Any], bool] = lambda line: True,
) -> tuple[int, int]:
    """(받은 줄의 수, 받지 않은 줄의 수). 스키마와 다르면 그 줄을 보인다."""
    validator = Draft202012Validator(schema, format_checker=CHECKER)
    taken = refused = 0
    for line in lines:
        expected = validator.is_valid(line) and also(line)
        text = json.dumps(line, ensure_ascii=False)
        assert (read(text.encode("utf-8")) is not None) == expected, text
        taken, refused = taken + expected, refused + (not expected)
    return taken, refused


@pytest.mark.parametrize("number", range(len(DECISION["examples"])))
def test_a_decision_is_read_as_the_contract_says(number: int) -> None:
    example = DECISION["examples"][number]
    optional: dict[tuple[Any, ...], list[str]] = {(): ["step_id", "policy", "reason"]}
    if "policy" in example:
        optional[("policy",)] = ["reason", "data_version"]
    if example["clauses"]:
        optional[("clauses", 0)] = ["reason", "observed"]
    taken, refused = compare(DECISION, changed(example, optional), read_decision)
    assert taken > 5 and refused > 100


@pytest.mark.parametrize("number", range(len(RECORD["examples"])))
def test_an_approval_record_is_read_as_the_contract_says(number: int) -> None:
    example = RECORD["examples"][number]
    optional: dict[tuple[Any, ...], list[str]] = {(): ["policy", "status", "applied", "conflict"]}
    if "policy" in example:
        optional[("policy",)] = ["reason", "data_version"]
    taken, refused = compare(RECORD, changed(example, optional), read_approval)
    assert taken > 5 and refused > 100


def test_a_tool_call_is_read_as_the_contract_says() -> None:
    """감사 기록은 도구 호출이고 이을 신원이 다 있는 줄만 받는다. 그 밖은 계약과 같다."""
    example = AUDIT["examples"][0] | {"audit.user": "fin-kim", "trace.id": "ab" * 16}

    def joinable(line: Any) -> bool:
        return line.get("audit.method") == "tools/call" and all(
            isinstance(line.get(f"audit.{name}"), str) for name in IDENTITY
        )

    # 신원이 빠져도 되는 줄에서는 스키마가 call_id의 형식을 보지 않는다. 코드는 언제나 본다.
    def call_id(line: Any) -> bool:
        return bool(
            re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", line["audit.call_id"])
        )

    optional: dict[tuple[Any, ...], list[str]] = {
        (): ["audit.is_error", "audit.step_id", "error", "reason", "http.version"]
    }
    passed = {key: value for key, value in example.items() if key not in ("error", "reason")}
    for base in (example, passed):
        taken, refused = compare(
            AUDIT,
            changed(base, optional),
            read_tool_call,
            lambda line: joinable(line) and call_id(line),
        )
        assert taken > 50 and refused > 100


@pytest.mark.parametrize(
    "line",
    [b"", b"\n", b"{", b"[]", b"1", b"\xff", b"[" * 100_000, b'{"time": NaN}', b"1" * 5000],
    ids=["빈 줄", "줄바꿈", "깨진", "목록", "수", "UTF-8 아님", "깊은", "NaN", "긴 수"],
)
def test_what_is_not_a_record_is_skipped(line: bytes) -> None:
    for read in (read_decision, read_approval, read_tool_call):
        assert read(line) is None


def test_more_clauses_than_the_answer_can_hold_are_not_cut() -> None:
    example = DECISION["examples"][3]
    for count, fits in ((MAX_CLAUSES, True), (MAX_CLAUSES + 1, False)):
        line = json.dumps(example | {"clauses": [example["clauses"][0]] * count}).encode()
        assert isinstance(read_decision(line), Decision) == fits


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"reason": "Authorization"}, (False, "not_executed")),
        ({"reason": "RateLimit"}, (False, "not_executed")),
        ({"reason": "JwtAuth"}, (False, "not_executed")),
        (
            {"reason": "MCP", "error": "mcp: mcpGuardrails rejected: policy_denied over_limit"},
            (False, "not_executed"),
        ),
        ({"reason": "DownstreamDisconnect", "audit.is_error": False}, (True, "unknown")),
        ({"reason": "MCP", "error": "upstream call timeout"}, (True, "failure")),
        ({"audit.is_error": True}, (True, "failure")),
        ({"audit.is_error": False}, (True, "success")),
        ({}, (True, "unknown")),
    ],
)
def test_allowed_and_outcome_follow_the_reading_table(
    fields: dict[str, Any], expected: tuple[bool, str]
) -> None:
    base = {k: v for k, v in AUDIT["examples"][0].items() if k not in ("reason", "error")}
    call = read_tool_call(json.dumps(base | {"audit.user": "fin-kim"} | fields).encode())
    assert call is not None and call.read() == expected
