"""정책의 답을 읽는 코드가 계약의 스키마(contracts/policy/result.schema.json)와 맞는지 본다."""

import json
from decimal import Decimal
from typing import Any

import pytest
from aiagenthub_contract_check.policy import DENIALS, Verdict, encode, read_result
from jsonschema import Draft202012Validator

from .conftest import DATA_VERSION, ROOT, allow, deny

RESULT_DOCUMENT = json.loads(
    (ROOT / "contracts/policy/result.schema.json").read_text(encoding="utf-8")
)
RESULT = Draft202012Validator(RESULT_DOCUMENT)
DECISION_DOCUMENT = json.loads(
    (ROOT / "contracts/gateway/contract-decision.schema.json").read_text(encoding="utf-8")
)
POLICY_RECORD = Draft202012Validator(
    DECISION_DOCUMENT["properties"]["policy"] | {"$schema": DECISION_DOCUMENT["$schema"]}
)

STAMP = {"data_version": DATA_VERSION, "identity_source": "policy_data"}
RESULTS: list[Any] = [
    allow(),
    deny("not_requester"),
    deny("over_limit"),
    deny("not_permitted"),
    {},
    None,
    [],
    "allow",
    {"allow": True},
    {"allow": False, "reason": "not_permitted"},
    {"allow": False, **STAMP},
    {"allow": "true", **STAMP},
    {"allow": 1, **STAMP},
    {"allow": None, **STAMP},
    allow() | {"data_version": DATA_VERSION[:-1]},
    allow() | {"data_version": DATA_VERSION.upper()},
    allow() | {"data_version": 7},
    allow() | {"reason": "over_limit"},
    allow() | {"extra": 1},
    deny("unknown"),
    deny("not_permitted") | {"departments": ["영업2팀"]},
    {"allow": False, "reason": None, **STAMP},
    {"allow": False, "reason": ["over_limit"], **STAMP},
    # 자료의 방식이 없거나 모르는 값이면 판정이 아니다.
    allow("token"),
    deny("not_requester", "token"),
    {"allow": True, "data_version": DATA_VERSION},
    {"allow": False, "reason": "not_requester", "data_version": DATA_VERSION},
    allow("header"),
    allow("Token"),
    allow() | {"identity_source": None},
    allow() | {"identity_source": ["token"]},
]


@pytest.mark.parametrize("result", RESULTS, ids=range(len(RESULTS)))
def test_only_results_that_fit_the_schema_are_verdicts(result: Any) -> None:
    verdict = read_result(result)
    assert (verdict is not None) == RESULT.is_valid(result)
    if verdict is not None:
        assert verdict.outcome == ("allow" if result["allow"] else "deny")
        assert verdict.reason == result.get("reason")
        assert verdict.data_version == DATA_VERSION
        assert verdict.identity_source == result["identity_source"]
        assert "identity_source" not in verdict.record()
        POLICY_RECORD.validate(verdict.record())


@pytest.mark.parametrize(
    "result",
    [
        # 스키마에는 맞지만 신청의 물음에 나올 답이 아니다. 판정을 받지 못한 것으로 본다.
        pytest.param(deny("self_approval"), id="승인의 사유"),
        pytest.param(deny("not_budget_owner"), id="승인과 목록의 사유"),
        pytest.param(allow() | {"departments": ["영업2팀"]}, id="목록의 답"),
        # 스키마의 패턴(^…$)은 파이썬 jsonschema에서 끝의 줄 바꿈을 받는다. 여기서는 받지 않는다.
        pytest.param(allow() | {"data_version": DATA_VERSION + "\n"}, id="끝의 줄 바꿈"),
    ],
)
def test_answers_of_other_questions_are_not_verdicts(result: Any) -> None:
    assert RESULT.is_valid(result)
    assert read_result(result) is None


def test_the_denials_are_the_ones_the_decision_record_takes() -> None:
    reasons = DECISION_DOCUMENT["properties"]["policy"]["allOf"][1]["then"]["properties"]["reason"]
    assert set(reasons["enum"]) == DENIALS
    assert set(RESULT_DOCUMENT["properties"]["reason"]["enum"]) >= DENIALS


@pytest.mark.parametrize("reason", ["policy_unavailable", "policy_timeout", "policy_invalid"])
def test_an_unchecked_verdict_records_no_data_version_and_no_detail(reason: str) -> None:
    record = Verdict("unchecked", reason, detail="ConnectError").record()
    assert record == {"outcome": "unchecked", "reason": reason}
    POLICY_RECORD.validate(record)


def test_numbers_are_written_as_they_were_read() -> None:
    value = {
        "글": '가\u2028"',
        "수": [1, -2, Decimal("0.9999999999999999999"), Decimal("1E+6"), Decimal("-0.0")],
        "참": True,
        "없음": None,
        "안": {"a": []},
    }
    text = encode(value)
    assert text == (
        '{"\\uae00":"\\uac00\\u2028\\"","\\uc218":[1,-2,0.9999999999999999999,1E+6,-0.0],'
        '"\\ucc38":true,"\\uc5c6\\uc74c":null,"\\uc548":{"a":[]}}'
    )
    assert json.loads(text, parse_float=Decimal) == value


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity"), float("nan")])
def test_values_that_are_not_json_numbers_are_not_written(value: Any) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        encode({"amount": value})
