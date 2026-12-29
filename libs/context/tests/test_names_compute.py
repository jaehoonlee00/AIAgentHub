"""이름 풀기와 식 계산. 금액은 docs/prd/prd-m2.md 4.6절의 합성 데이터다."""

import unicodedata
from typing import Any

import pytest
from aiagenthub_context import MetricValue, Package, load_packages, normalize, tool_output_metrics
from aiagenthub_context.validate import default_bindings

from .conftest import PACKAGES_DIR

# (부서, 비목, 분기) -> (편성, 집행, 약정). 2026년. PRD 4.6절의 표 그대로다.
CELLS: dict[tuple[str, str, int], tuple[int, int, int]] = {
    ("영업1팀", "국내출장비", 3): (5_000_000, 650_000, 200_000),
    ("영업1팀", "국내출장비", 4): (6_000_000, 6_450_000, 300_000),
    ("영업1팀", "해외출장비", 3): (7_000_000, 5_300_000, 0),
    ("영업1팀", "해외출장비", 4): (8_000_000, 1_400_000, 0),
    ("영업1팀", "교육훈련비", 3): (2_000_000, 1_200_000, 0),
    ("영업1팀", "교육훈련비", 4): (2_000_000, 900_000, 400_000),
    ("영업2팀", "국내출장비", 3): (5_500_000, 4_800_000, 0),
    ("영업2팀", "국내출장비", 4): (6_000_000, 2_100_000, 0),
    ("영업2팀", "해외출장비", 3): (3_000_000, 2_650_000, 0),
    ("영업2팀", "해외출장비", 4): (3_000_000, 0, 0),
    ("영업2팀", "교육훈련비", 3): (1_500_000, 600_000, 0),
    ("영업2팀", "교육훈련비", 4): (1_500_000, 1_450_000, 0),
    ("영업3팀", "국내출장비", 3): (4_000_000, 3_900_000, 0),
    ("영업3팀", "국내출장비", 4): (4_000_000, 3_600_000, 900_000),
    ("영업3팀", "해외출장비", 3): (5_000_000, 4_700_000, 0),
    ("영업3팀", "해외출장비", 4): (5_000_000, 3_200_000, 2_200_000),
    ("영업3팀", "교육훈련비", 3): (1_000_000, 300_000, 0),
    ("영업3팀", "교육훈련비", 4): (1_000_000, 1_100_000, 0),
    ("개발1팀", "국내출장비", 3): (2_000_000, 1_100_000, 0),
    ("개발1팀", "국내출장비", 4): (2_000_000, 1_750_000, 100_000),
    ("개발1팀", "해외출장비", 3): (4_000_000, 0, 0),
    ("개발1팀", "해외출장비", 4): (4_000_000, 3_300_000, 500_000),
    ("개발1팀", "교육훈련비", 3): (6_000_000, 4_200_000, 0),
    ("개발1팀", "교육훈련비", 4): (6_000_000, 5_100_000, 600_000),
    ("개발2팀", "국내출장비", 3): (1_500_000, 1_500_000, 0),
    ("개발2팀", "국내출장비", 4): (1_500_000, 800_000, 0),
    ("개발2팀", "교육훈련비", 3): (5_000_000, 2_500_000, 0),
    ("개발2팀", "교육훈련비", 4): (5_000_000, 4_000_000, 1_000_000),
    ("영업1팀", "국내출장비", 1): (5_000_000, 4_900_000, 0),
    ("영업1팀", "국내출장비", 2): (5_000_000, 5_200_000, 0),
    ("영업2팀", "국내출장비", 2): (5_500_000, 5_000_000, 0),
    ("영업3팀", "국내출장비", 2): (4_000_000, 2_000_000, 0),
}


@pytest.fixture(scope="module")
def package() -> Package:
    return load_packages(PACKAGES_DIR)["finance-budget"]


def base_sums(departments, items, quarters) -> dict[str, int]:
    """범위 안의 기초 값의 합. 없는 칸은 0으로 더하지 않고 뺀다(원장 MCP 서버가 하는 일)."""
    sums = {"allocated": 0, "spent": 0, "committed": 0}
    for department in departments:
        for item in items:
            for quarter in quarters:
                cell = CELLS.get((department, item, quarter))
                if cell is not None:
                    for key, amount in zip(sums, cell, strict=True):
                        sums[key] += amount
    return sums


def query(package: Package, metric: str, organization: str, scope: str, period: str | None) -> Any:
    """조회 도구가 하는 일을 이 라이브러리의 함수만으로 한다: 이름 풀기, 더하기, 계산."""
    m = package.resolve_metric(metric)
    org = package.resolve_organization(organization)
    items = package.resolve_expense_scope(scope)
    quarters = package.resolve_period(period)
    assert m and org and items and quarters
    value = package.compute(m.metric, base_sums(org.values, items.values, quarters.quarters))
    return m, value


def test_normalize() -> None:
    assert normalize("  가용   잔액 ") == "가용 잔액"
    assert normalize("Q3") == "q3"
    assert normalize("\u3000영업1팀\t") == "영업1팀"
    assert normalize(unicodedata.normalize("NFD", "잔액")) == "잔액"
    assert normalize("İSTANBUL") == "İstanbul"  # ASCII 대문자만 바꾼다


def test_resolve_metric_by_key_label_alias_and_term(package: Package) -> None:
    for name in ("available_balance", "가용 잔액", " 가용  잔액 ", "AVAILABLE_BALANCE"):
        match = package.resolve_metric(name)
        assert match is not None and (match.ref, match.via) == ("metric.available_balance", None)
    for name in ("잔액", "남은 예산", "balance", "남았"):
        match = package.resolve_metric(name)
        assert match is not None
        assert (match.ref, match.via) == ("metric.available_balance", "term.balance")
    assert package.resolve_metric("초과") == package.resolve_metric("overspent")


@pytest.mark.parametrize(
    "name", ["불용액", "잔", "잔액은", "가용", "부족", "shortage", "규정 초과액", "", "출장비"]
)
def test_undefined_metric_is_not_guessed(package: Package, name: str) -> None:
    """일부만 맞는 이름, 지표를 가리키지 않는 말, 뜻풀이만 있는 말은 지표로 풀리지 않는다."""
    assert package.resolve_metric(name) is None


def test_resolve_scopes(package: Package) -> None:
    org = package.resolve_organization("영업본부")
    assert org is not None
    assert (org.values, org.ref) == (("영업1팀", "영업2팀", "영업3팀"), "group.sales_division")
    assert package.resolve_organization("tech_division") == package.resolve_organization("기술본부")
    single = package.resolve_organization(" 영업1팀 ")
    assert single is not None and (single.values, single.ref) == (("영업1팀",), None)
    items = package.resolve_expense_scope("출장비")
    assert items is not None
    assert (items.values, items.ref) == (("국내출장비", "해외출장비"), "group.travel")
    # 축이 섞이지 않는다
    assert package.resolve_organization("출장비") is None
    assert package.resolve_expense_scope("영업본부") is None
    assert package.resolve_organization("영업") is None
    assert package.resolve_organization("영업4팀") is None
    assert package.resolve_expense_scope("department") is None


def test_resolve_period(package: Package) -> None:
    def quarters(name: str | None) -> Any:
        match = package.resolve_period(name)
        return None if match is None else (match.quarters, match.ref)

    assert quarters(None) == ((1, 2, 3, 4), None)
    assert quarters("Q3") == ((3,), None)
    assert quarters("q4") == ((4,), None)
    assert quarters("하반기") == ((3, 4), "period.second_half")
    assert quarters("first_half") == ((1, 2), "period.first_half")
    for name in ("Q5", "3분기", "2026-Q3", "연간", "Q", ""):
        assert quarters(name) is None


def test_ac_m2_05_available_balance_of_the_scope(package: Package) -> None:
    match, value = query(package, "가용 잔액", "영업본부", "출장비", "하반기")
    assert match.ref == "metric.available_balance"
    assert value == MetricValue(scaled=19_150_000, decimals=0, unit="krw")
    assert value.as_number() == 19_150_000 and isinstance(value.as_number(), int)
    assert base_sums(("영업1팀", "영업2팀", "영업3팀"), ("국내출장비", "해외출장비"), (3, 4)) == {
        "allocated": 61_500_000,
        "spent": 38_750_000,
        "committed": 3_600_000,
    }
    rows = [query(package, "가용 잔액", team, "출장비", "하반기")[1] for team in org_teams(package)]
    assert [row.as_number() for row in rows] == [11_700_000, 7_950_000, -500_000]


def org_teams(package: Package) -> tuple[str, ...]:
    match = package.resolve_organization("영업본부")
    assert match is not None
    return match.values


def test_ac_m2_06_rate_from_the_sums_not_the_average(package: Package) -> None:
    _, value = query(package, "집행률", "영업본부", "출장비", "하반기")
    assert str(value) == "63.0" and value.as_number() == 63.0 and value.unit == "percent"
    _, tech = query(package, "집행률", "기술본부", "교육훈련비", "Q4")
    assert str(tech) == "82.7"
    # 부서별 값의 평균은 64.4다. 그 값이 나오면 틀린 것이다.
    rows = [query(package, "집행률", team, "출장비", "하반기")[1] for team in org_teams(package)]
    average = sum(row.as_fraction() for row in rows) / len(rows)
    assert f"{float(average):.1f}" == "64.4"
    assert value.as_number() != 64.4


def test_wrong_scopes_give_the_values_the_prd_lists_as_wrong(package: Package) -> None:
    """범위를 무시하면 나오는 값(PRD 4.7절). 맞는 값과 달라야 범위가 계산에 쓰인 것이다."""
    all_departments = package.dimension_values("department")
    wrong = package.compute(
        "available_balance", base_sums(all_departments, ("국내출장비", "해외출장비"), (3, 4))
    )
    assert wrong is not None and wrong.as_number() == 25_100_000
    _, whole_year = query(package, "가용 잔액", "영업본부", "출장비", None)
    assert whole_year.as_number() == 21_550_000


def test_ac_m2_07_changing_the_term_changes_the_metric(doc, write) -> None:
    doc["terms"]["balance"]["metric"] = "execution_balance"
    changed = load_packages(write(doc))["finance-budget"]
    match, value = query(changed, "잔액", "영업본부", "출장비", "하반기")
    assert (match.ref, match.via) == ("metric.execution_balance", "term.balance")
    assert value.as_number() == 22_750_000
    original = load_packages(PACKAGES_DIR)["finance-budget"]
    assert query(original, "잔액", "영업본부", "출장비", "하반기")[1].as_number() == 19_150_000


def test_ac_m2_08_changing_the_group_changes_the_scope(doc, write) -> None:
    doc["groups"]["travel"]["members"] = ["국내출장비"]
    changed = load_packages(write(doc))["finance-budget"]
    items = changed.resolve_expense_scope("출장비")
    assert items is not None and items.values == ("국내출장비",)
    assert query(changed, "가용 잔액", "영업본부", "출장비", "하반기")[1].as_number() == 7_600_000


def test_division_by_zero_is_not_computable(package: Package) -> None:
    assert package.compute("execution_rate", {"spent": 0, "allocated": 0}) is None
    assert package.compute("execution_rate", {"spent": 100, "allocated": 0}) is None
    zero = package.compute("execution_rate", {"spent": 0, "allocated": 100})
    assert zero is not None and str(zero) == "0.0"  # 0은 값이다


def test_floor_percent_and_rounding_order(package: Package, doc, write) -> None:
    over = package.compute("overspent", {"spent": 6_450_000, "allocated": 6_000_000})
    under = package.compute("overspent", {"spent": 1, "allocated": 6_000_000})
    assert over is not None and under is not None
    assert (over.as_number(), under.as_number()) == (450_000, 0)
    negative = package.compute("available_balance", {"allocated": 1, "spent": 2, "committed": 3})
    assert negative is not None and negative.as_number() == -4
    doc["metrics"]["half"] = {
        "label": "절반",
        "description": "시험용.",
        "kind": "derived",
        "formula": "spent / 2",
    }
    doc["metrics"]["ratio"] = {
        "label": "비",
        "description": "시험용.",
        "kind": "derived",
        "formula": "spent / allocated",
        "unit": "percent",
        "decimals": 2,
        "floor": 50,
    }
    changed = load_packages(write(doc))["finance-budget"]
    assert str(changed.compute("half", {"spent": 5})) == "3"  # 2.5는 3
    assert str(changed.compute("half", {"spent": -5})) == "-3"  # 음수는 0에서 먼 쪽
    assert str(changed.compute("ratio", {"spent": 2, "allocated": 3})) == "66.67"
    assert (
        str(changed.compute("ratio", {"spent": 1, "allocated": 3})) == "50.00"
    )  # floor는 100을 곱한 뒤


def test_base_metric_and_dependencies(package: Package) -> None:
    value = package.compute("spent", {"spent": 7})
    assert value is not None and value.as_number() == 7
    assert package.base_metrics("spent") == ("spent",)
    assert package.base_metrics("available_balance") == ("allocated", "spent", "committed")
    assert (
        package.metric_unit("spent") == "krw" and package.metric_unit("execution_rate") == "percent"
    )
    with pytest.raises(KeyError):
        package.compute("available_balance", {"allocated": 1})


def test_contract_and_dimension_accessors(package: Package) -> None:
    found = package.contract_for_tool("request_budget_transfer")
    assert found is not None
    key, contract = found
    assert key == "budget_transfer" and len(contract["clauses"]) == 5
    assert package.contract_for_tool("query_budget_metric") is None
    assert package.dimension_values("expense_item") == ("국내출장비", "해외출장비", "교육훈련비")
    assert "contract.budget_transfer.sender_defined" in package.refs()
    assert set(tool_output_metrics(default_bindings())) <= set(package.metric_keys())
