"""DB 없이 계산, 입력 검사, 설정, 로그를 확인한다."""

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from expense_ledger import config, ledger, logs
from expense_ledger.contract import TOOLS, input_problems
from expense_ledger.ledger import Budget, Expense, Policy, Trip
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = Path(ledger.__file__).parent
KEY = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
URL = "postgresql://ledger_reader:SECRET@db/x"
BASE = {
    "LEDGER_CREDENTIALS_SOURCE": "env",
    "LEDGER_DATABASE_URL": URL,
    "LEDGER_INTAKE_DATABASE_URL": "postgresql://ledger_intake:SECRET@db/x",
    "TOOL_TOKEN_JWKS_FILE": "/keys/jwks.json",
    "CONTEXT_PACKAGE": "finance-budget",
}


def test_packaged_definitions_match_the_contract() -> None:
    contract = (ROOT / "contracts/tools/expense-ledger.json").read_bytes()
    assert (PACKAGE / "tools.json").read_bytes() == contract


def expense(number: str, trip: str, amount: int, nights: int | None = None) -> Expense:
    category = "lodging" if nights else "meal"
    return Expense(number, trip, date(2026, 10, 1), category, amount, nights)


def budget(*expenses: Expense, allocated: int = 1000, committed: int = 0) -> Budget:
    trips = [Trip("A", "가", 0), Trip("B", "나", 0), Trip("C", "다", committed)]
    return Budget(allocated, trips, list(expenses), [Policy("P1", "lodging", 100, "한도 100원")])


def check(tool: str, content: dict[str, Any]) -> dict[str, Any]:
    schema = TOOLS[tool].output_schema
    assert schema is not None
    Draft202012Validator(schema).validate({"found": True, **content})
    return content


def test_trips_are_ordered_by_total_and_skip_committed_only() -> None:
    listed = ledger.expense_list(
        budget(expense("1", "A", 100), expense("2", "B", 100), expense("3", "B", 50), committed=300)
    )
    check("list_expenses", listed)
    assert listed["total"] == 250
    assert [(trip["trip_id"], trip["total"]) for trip in listed["trips"]] == [
        ("B", 150),
        ("A", 100),
    ]


def test_policy_limit_is_per_night_and_unit_amount_rounds_up() -> None:
    result = ledger.policy_check(
        budget(
            expense("한도와 같음", "A", 300, 3),
            expense("1원 초과", "B", 301, 3),
            expense("한도 없음", "A", 9999),
        )
    )
    check("check_expense_policy", result)
    assert result["checked_count"] == 2
    [violation] = result["violations"]
    assert violation == {
        "expense_id": "1원 초과",
        "trip_id": "B",
        "trip_name": "나",
        "policy_id": "P1",
        "nights": 3,
        "amount": 301,
        "unit_amount": 101,
        "unit_limit": 100,
        "excess_amount": 1,
    }


def test_no_expenses_is_zero_not_missing() -> None:
    empty = budget()
    assert check("list_expenses", ledger.expense_list(empty)) == {
        "total": 0,
        "trips": [],
        "expenses": [],
    }
    assert check("check_expense_policy", ledger.policy_check(empty))["violations"] == []


def test_input_problems_name_the_item_but_not_the_value() -> None:
    assert input_problems("get_budget_status", KEY) == []
    cases: list[tuple[dict[str, Any], str]] = [
        ({**KEY, "user": "SECRET"}, "department, expense_item, quarter"),
        ({"department": "SECRET"}, "expense_item, quarter"),
        ({**KEY, "quarter": "SECRET"}, "quarter"),
        ({**KEY, "department": "SECRET" * 10}, "department"),
        ({**KEY, "department": ""}, "department"),
        ({**KEY, "department": 1}, "department"),
    ]
    for arguments, expected in cases:
        text = " ".join(input_problems("get_budget_status", arguments))
        assert expected in text and "SECRET" not in text, arguments


def test_config() -> None:
    settings = config.load({**BASE, "TEST_DELAY_TOOL": "", "CONTEXT_PACKAGES_DIR": ""})
    assert settings.delay_tool is None
    assert settings.context_packages_dir == "packages/context"  # 비워 두면 기본값이다
    assert settings.context_package == "finance-budget"
    assert "SECRET" not in repr(settings)
    delay = {"TEST_DELAY_TOOL": "list_expenses", "TEST_DELAY_SECONDS": "0.5"}
    settings = config.load({**BASE, **delay, "CONTEXT_PACKAGES_DIR": "/other"})
    assert (settings.delay_tool, settings.delay_seconds) == ("list_expenses", 0.5)
    assert settings.context_packages_dir == "/other"


@pytest.mark.parametrize(
    ("change", "variables"),
    [
        ({"LEDGER_DATABASE_URL": ""}, ["LEDGER_DATABASE_URL"]),
        ({"LEDGER_DATABASE_URL": "SECRET"}, ["LEDGER_DATABASE_URL"]),
        ({"LEDGER_INTAKE_DATABASE_URL": ""}, ["LEDGER_INTAKE_DATABASE_URL"]),
        ({"LEDGER_INTAKE_DATABASE_URL": "SECRET"}, ["LEDGER_INTAKE_DATABASE_URL"]),
        ({"TOOL_TOKEN_JWKS_FILE": ""}, ["TOOL_TOKEN_JWKS_FILE"]),
        ({"CONTEXT_PACKAGE": ""}, ["CONTEXT_PACKAGE"]),
        ({"TEST_DELAY_TOOL": "other"}, ["TEST_DELAY_TOOL"]),
        ({"TEST_DELAY_SECONDS": ""}, ["TEST_DELAY_SECONDS"]),
        ({"TEST_DELAY_SECONDS": "0"}, ["TEST_DELAY_SECONDS"]),
        ({"TEST_DELAY_SECONDS": "inf"}, ["TEST_DELAY_SECONDS"]),
    ],
)
def test_invalid_config_names_only_the_variable(
    change: dict[str, str], variables: list[str]
) -> None:
    env = {
        **BASE,
        "TEST_DELAY_TOOL": "list_expenses",
        "TEST_DELAY_SECONDS": "1",
    }
    with pytest.raises(config.ConfigError) as caught:
        config.load({**env, **change})
    assert caught.value.variables == variables
    assert "SECRET" not in str(caught.value)


def test_library_logs_lose_their_text() -> None:
    try:
        raise ValueError("SECRET")
    except ValueError as error:
        info = (type(error), error, error.__traceback__)
    record = logging.LogRecord("psycopg.pool", logging.WARNING, "/a/b.py", 3, "SECRET", (), info)
    text = logs.JsonFormatter().format(record)
    assert "SECRET" not in text
    line = json.loads(text)
    assert (line["event"], line["logger"], line["at"]) == (
        "library.log",
        "psycopg.pool",
        "a/b.py:3",
    )
    assert line["error_type"] == "ValueError"
