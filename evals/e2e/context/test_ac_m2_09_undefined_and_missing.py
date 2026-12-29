"""AC-M2-09: 정의에 없는 이름, 자료가 없는 범위, 일부 칸만 있는 범위의 조회 결과."""

import re

AMOUNT = re.compile(r"\d{4,}")  # 연도(네 자리)는 아래에서 뺀다


def has_no_amount(result: dict) -> bool:
    if {"value", "base", "breakdown"} & result.keys():
        return False
    return not AMOUNT.search(result["message"].replace("2027", ""))


def test_ac_m2_09_undefined_metric(stack, lookup) -> None:
    result = lookup("불용액")
    assert result["status"] == "undefined"
    assert result["undefined"] == [{"kind": "metric", "name": "불용액"}]
    assert has_no_amount(result)
    assert result.keys() == {"status", "message", "undefined", "context"}
    assert result["context"]["version"] == stack.package_version()


def test_ac_m2_09_undefined_organization(lookup) -> None:
    result = lookup("가용 잔액", "해외사업본부")
    assert result["status"] == "undefined"
    assert result["undefined"] == [{"kind": "organization", "name": "해외사업본부"}]
    assert has_no_amount(result)
    assert result.keys() == {"status", "message", "undefined", "context"}


def test_ac_m2_09_defined_scope_without_data(lookup) -> None:
    result = lookup("가용 잔액", "영업본부", "출장비", "상반기", 2027)
    assert result["status"] == "not_found"
    assert has_no_amount(result) and "undefined" not in result
    assert result["metric"]["ref"] == "metric.available_balance"
    scope = result["scope"]
    assert scope["quarters"] == ["2027-Q1", "2027-Q2"]
    # 범위의 칸이 모두 빠진 칸이다. 부서 셋, 비목 둘, 분기 둘.
    assert len(scope["missing"]) == 12


def test_ac_m2_09_partly_missing_scope(lookup) -> None:
    result = lookup("가용 잔액", "기술본부")  # Q6
    assert (result["status"], result["value"]) == ("ok", 5_950_000)
    missing = result["scope"]["missing"]
    assert missing and {(cell["department"], cell["expense_item"]) for cell in missing} == {
        ("개발2팀", "해외출장비")
    }
    assert {cell["quarter"] for cell in missing} <= {"2026-Q3", "2026-Q4"}
    assert result["scope"]["departments"] == ["개발1팀", "개발2팀"]
    assert result["scope"]["expense_items"] == ["국내출장비", "해외출장비"]
