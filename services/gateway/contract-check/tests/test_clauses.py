"""조회 결과를 읽는 순서와 입력의 형. contracts/gateway/README.md의 "조항을 보는 방법"."""

import copy
from typing import Any

import pytest
from aiagenthub_contract_check.clauses import MAX_AMOUNT, _amount, _name, read_reply
from aiagenthub_contract_check.lookup import Cell

VERSION = "a" * 64
OTHER = "b" * 64
CELL = Cell("available_balance", "영업2팀", "국내출장비", "2026-Q4")
AMOUNT = 1_000_000


def reply(**changes: Any) -> dict[str, Any]:
    content: dict[str, Any] = {
        "status": "ok",
        "metric": {"ref": "metric.available_balance", "label": "가용 잔액", "unit": "krw"},
        "value": 3_900_000,
        "base": {"allocated": 6_000_000, "spent": 2_100_000, "committed": 0},
        "scope": {
            "departments": ["영업2팀"],
            "expense_items": ["국내출장비"],
            "quarters": ["2026-Q4"],
            "missing": [],
        },
        "definitions": [],
        "context": {"package": "finance-budget", "version": VERSION},
    }
    return content | changes


def scoped(**changes: Any) -> dict[str, Any]:
    return reply()["scope"] | changes


def without(content: dict[str, Any], *path: str) -> dict[str, Any]:
    content = copy.deepcopy(content)
    node = content
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return content


MISSING = [{"department": "영업2팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}]


def read(content: Any, amount: int = AMOUNT) -> str | None:
    return read_reply(content, CELL, VERSION, amount)


def test_passes_when_the_value_is_at_least_the_amount() -> None:
    assert read(reply()) is None
    assert read(reply(), 3_900_000) is None
    assert read(reply(), 3_900_001) == "below"
    assert read(reply(value=-400_000)) == "below"
    assert read(reply(value=0), 1) == "below"


@pytest.mark.parametrize(
    "content",
    [
        None,
        "ok",
        [reply()],
        {},
        without(reply(), "context"),
        reply(context=VERSION),
        reply(context={"package": "finance-budget"}),
        reply(context={"version": VERSION.upper()}),
        reply(context={"version": VERSION + "\n"}),
        reply(context={"version": VERSION[:12]}),
        reply(context={"version": 1}),
        without(reply(), "status"),
        reply(status="OK"),
        reply(status=True),
        reply(status=["ok"]),
        without(reply(), "metric"),
        reply(metric="metric.available_balance"),
        reply(metric={"label": "가용 잔액"}),
        reply(metric={"ref": 1}),
        without(reply(), "scope"),
        reply(scope=[]),
        # scope의 키 넷이 모두 있어야 한다. missing이 없는 결과를 빈 것으로 보지 않는다.
        without(reply(), "scope", "missing"),
        without(reply(), "scope", "departments"),
        reply(scope=scoped(missing=None)),
        reply(scope=scoped(missing={})),
        reply(scope=scoped(quarters="2026-Q4")),
        # 값은 원 단위의 정수다. 100.0과 true는 정수가 아니다.
        without(reply(), "value"),
        reply(value=100.0),
        reply(value=3_900_000.0),
        reply(value=True),
        reply(value="3900000"),
        reply(value=None),
        reply(value=float("inf")),
    ],
)
def test_unreadable_results_are_lookup_failed(content: Any) -> None:
    assert read(content) == "lookup_failed"


def test_not_found_needs_metric_and_scope_but_no_value() -> None:
    found = without(reply(status="not_found", scope=scoped(missing=MISSING)), "value")
    assert read(found) == "no_cell"
    assert read(without(found, "scope")) == "lookup_failed"
    assert read(without(found, "metric")) == "lookup_failed"


def test_other_version_wins_over_every_status() -> None:
    other = {"package": "finance-budget", "version": OTHER}
    assert read(reply(context=other)) == "version_mismatch"
    assert read(reply(context=other, status="not_found")) == "version_mismatch"
    assert read({"status": "undefined", "context": other}) == "version_mismatch"
    assert read({"status": "not_computable", "context": other}) == "version_mismatch"
    assert read(reply(context=other, value=0)) == "version_mismatch"
    # 읽을 수 없는 결과는 판이 달라도 lookup_failed다(②가 ③보다 앞이다).
    assert read(reply(context=other, value=1.5)) == "lookup_failed"
    assert read(without(reply(context=other), "scope")) == "lookup_failed"


def test_undefined_and_not_computable() -> None:
    context = {"package": "finance-budget", "version": VERSION}
    # 이 둘에서는 metric과 scope를 보지 않는다.
    assert read({"status": "undefined", "context": context}) == "undefined_name"
    assert read({"status": "not_computable", "context": context}) == "lookup_failed"
    assert read(reply(status="undefined")) == "undefined_name"


@pytest.mark.parametrize(
    "changes",
    [
        {"metric": {"ref": "metric.execution_balance"}},
        {"metric": {"ref": "available_balance"}},
        {"metric": {"ref": "term.balance"}},
        {"scope": scoped(departments=["영업1팀"])},
        {"scope": scoped(departments=["영업2팀", "영업1팀"])},
        {"scope": scoped(departments=[])},
        {"scope": scoped(departments=["영업2팀 "])},
        {"scope": scoped(expense_items=["국내출장비", "해외출장비"])},
        {"scope": scoped(expense_items=["해외출장비"])},
        {"scope": scoped(quarters=["2026-Q3"])},
        {"scope": scoped(quarters=["2026-Q3", "2026-Q4"])},
        {"scope": scoped(quarters=["2025-Q4"])},
        {"scope": scoped(quarters=[["2026-Q4"]])},
    ],
)
def test_a_result_for_another_cell_is_lookup_failed(changes: dict[str, Any]) -> None:
    assert read(reply(**changes)) == "lookup_failed"
    # 값이 모자라도, 칸이 빠졌어도, not_found여도 견주지 않는다(⑥이 ⑦과 ⑧보다 앞이다).
    assert read(reply(**changes, value=0)) == "lookup_failed"
    missing = copy.deepcopy(changes)
    missing.setdefault("scope", scoped())["missing"] = MISSING
    assert read(reply(**missing)) == "lookup_failed"
    assert read(without(reply(**changes, status="not_found"), "value")) == "lookup_failed"


def test_a_missing_cell_is_no_cell_even_with_a_value() -> None:
    assert read(reply(scope=scoped(missing=MISSING))) == "no_cell"
    assert read(reply(scope=scoped(missing=MISSING), value=0)) == "no_cell"
    assert read(reply(scope=scoped(missing=[{}]))) == "no_cell"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, 1),
        (1_000_000, 1_000_000),
        (1_000_000.0, 1_000_000),
        (MAX_AMOUNT, MAX_AMOUNT),
        (float(2**53 - 1), MAX_AMOUNT),
        (0, None),
        (-1, None),
        (-1_000_000, None),
        (1.5, None),
        (MAX_AMOUNT + 1, None),
        (float(2**53), None),
        (float("inf"), None),
        (float("nan"), None),
        (True, None),
        (False, None),
        ("1000000", None),
        (None, None),
        ([1_000_000], None),
        ({"amount": 1}, None),
    ],
)
def test_amount_is_a_whole_number_within_double_precision(value: Any, expected: Any) -> None:
    assert _amount({"amount": value}, "amount") == expected
    assert type(_amount({"amount": value}, "amount")) in (int, type(None))


def test_amount_missing() -> None:
    assert _amount({}, "amount") is None


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        ("영업1팀", True),
        ("가" * 50, True),
        ("가" * 51, False),
        # 코드 포인트로 센다. 이 글자는 UTF-8로 4바이트, UTF-16으로 둘이다.
        ("😀" * 50, True),
        ("😀" * 51, False),
        # NFD로 적으면 눈에 보이는 글자는 같아도 코드 포인트가 는다. 맞추지 않고 그대로 센다.
        ("\u1100\u1161" * 25, True),
        ("\u1100\u1161" * 26, False),
        ("", False),
        (1, False),
        (True, False),
        (None, False),
        (["영업1팀"], False),
    ],
)
def test_names_are_strings_of_1_to_50_code_points(value: Any, accepted: bool) -> None:
    assert (_name({"x": value}, "x") is not None) is accepted
