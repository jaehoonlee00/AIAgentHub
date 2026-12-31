"""통제 선언을 읽는 코드가 계약의 스키마(controls.schema.json)와 같은 것을 받는지 본다."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from aiagenthub_contract_check.controls import (
    Control,
    ControlsError,
    check_against_contracts,
    load_controls,
    parse_controls,
)
from jsonschema import Draft202012Validator

from .conftest import CONTROLS_FILE, ROOT, TRANSFER

DOCUMENT = json.loads((ROOT / "contracts/policy/controls.schema.json").read_text(encoding="utf-8"))
SCHEMA = Draft202012Validator(DOCUMENT)
FULL = {"policy": "request", "contract": "required", "intake_key": "required"}

DOCUMENTS: list[Any] = [
    {"tools": {TRANSFER: FULL}},
    {"tools": {}},
    {"tools": {TRANSFER: FULL, "another_tool_2": FULL}},
    {"tools": {"a" * 64: FULL}},
    # 받지 않는 것
    {},
    [],
    None,
    "tools",
    {"tools": None},
    {"tools": []},
    {"tools": {TRANSFER: FULL}, "extra": 1},
    {"tools": {TRANSFER: None}},
    {"tools": {TRANSFER: {}}},
    {"tools": {TRANSFER: FULL | {"extra": "x"}}},
    {"tools": {TRANSFER: {"policy": "request", "contract": "required"}}},
    {"tools": {TRANSFER: FULL | {"policy": "decide"}}},
    {"tools": {TRANSFER: FULL | {"policy": None}}},
    {"tools": {TRANSFER: FULL | {"policy": ["request"]}}},
    {"tools": {TRANSFER: FULL | {"contract": "optional"}}},
    {"tools": {TRANSFER: FULL | {"contract": True}}},
    {"tools": {TRANSFER: FULL | {"intake_key": "none"}}},
    {"tools": {TRANSFER: FULL | {"intake_key": 1}}},
    {"tools": {"Request_Budget_Transfer": FULL}},
    {"tools": {"request-budget-transfer": FULL}},
    {"tools": {"": FULL}},
    {"tools": {"a" * 65: FULL}},
]


@pytest.mark.parametrize("document", DOCUMENTS, ids=range(len(DOCUMENTS)))
def test_the_reader_accepts_exactly_what_the_schema_accepts(document: Any) -> None:
    text = yaml.safe_dump(document, allow_unicode=True)
    expected = SCHEMA.is_valid(document)
    try:
        controls = parse_controls(text)
    except ControlsError:
        assert not expected
        return
    assert expected
    assert controls == {name: Control("request") for name in document["tools"]}


def test_the_examples_of_the_schema_are_read() -> None:
    for example in DOCUMENT["examples"]:
        assert parse_controls(yaml.safe_dump(example)) == {TRANSFER: Control("request")}


def test_the_repository_declaration_names_the_transfer_request() -> None:
    assert load_controls(CONTROLS_FILE) == {TRANSFER: Control("request")}


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("tools: [", id="YAML이 아니다"),
        pytest.param("tools: {}\ntools: {}\n", id="같은 키가 둘"),
        pytest.param(
            f"tools:\n  {TRANSFER}: &a\n    policy: request\n    contract: required\n"
            f"    intake_key: required\n  other:\n    <<: *a\n",
            id="합치는 키",
        ),
        # PyYAML은 U+2028을 줄 바꿈으로 읽는다. 주석 뒤에 숨긴 줄이 선언으로 읽힌다.
        pytest.param("tools: {} # \u2028extra: 1\n", id="보이지 않는 줄 바꿈"),
        pytest.param("tools: {}\r\n", id="CRLF"),
        pytest.param("tools: {}\n\u200b", id="폭 없는 공백"),
        pytest.param("", id="빈 파일"),
        # 스키마의 패턴(^…$)은 파이썬 jsonschema에서 끝의 줄 바꿈을 받는다. 여기서는 받지 않는다.
        pytest.param(
            'tools:\n  "request_budget_transfer\\n":\n    policy: request\n'
            "    contract: required\n    intake_key: required\n",
            id="이름 끝의 줄 바꿈",
        ),
    ],
)
def test_text_that_cannot_be_followed_is_refused(text: str) -> None:
    with pytest.raises(ControlsError):
        parse_controls(text)


def test_files_that_cannot_be_read_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ControlsError):
        load_controls(tmp_path / "none.yaml")
    with pytest.raises(ControlsError):
        load_controls(tmp_path)
    binary = tmp_path / "binary.yaml"
    binary.write_bytes(b"tools: {}\n\xff\xfe")
    with pytest.raises(ControlsError):
        load_controls(binary)
    large = tmp_path / "large.yaml"
    large.write_text("tools: {}\n" + "# 주석\n" * 20000, encoding="utf-8")
    with pytest.raises(ControlsError):
        load_controls(large)


def test_the_error_does_not_carry_the_files_text(tmp_path: Path) -> None:
    secret = tmp_path / "secret.yaml"
    secret.write_text("tools:\n  비밀-도구-이름: {}\n", encoding="utf-8")
    with pytest.raises(ControlsError) as caught:
        load_controls(secret)
    assert "비밀" not in str(caught.value) and str(tmp_path) not in str(caught.value)


def test_declaration_and_contracts_must_cover_each_other() -> None:
    declared = {TRANSFER: Control("request")}
    check_against_contracts(declared, {TRANSFER})
    check_against_contracts({}, set())
    # 선언된 도구의 계약이 없다. 그 도구가 계약의 검사 없이 지나간다.
    with pytest.raises(ControlsError):
        check_against_contracts(declared, set())
    # 계약이 있는 도구가 선언에 없다. 선언이 비었거나 낡았고, 그 도구가 정책 없이 지나간다.
    with pytest.raises(ControlsError):
        check_against_contracts({}, {TRANSFER})
    with pytest.raises(ControlsError):
        check_against_contracts(declared, {TRANSFER, "another_tool"})
