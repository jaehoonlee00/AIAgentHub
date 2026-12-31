"""DB 없이 이름 풀기, 계산, 패키지 읽기를 확인한다. 원장의 값은 PRD M2 4.6절을 옮긴 가짜다."""

import copy
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from aiagenthub_context import Package, load_packages
from expense_ledger import config, context, ledger, metrics
from expense_ledger.contract import TOOLS, input_problems
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[4]
PACKAGES = ROOT / "packages/context"
SOURCE = yaml.safe_load((PACKAGES / "finance-budget/package.yaml").read_text("utf-8"))
METRIC = "query_budget_metric"
OUTPUT = Draft202012Validator(TOOLS[METRIC].output_schema or {})

# 부서, 비목, 분기, 편성, 집행, 약정 (docs/prd/prd-m2.md 4.6절의 33칸)
ROWS = """
영업1팀 국내출장비 2026-Q3 5000000 650000 200000
영업1팀 국내출장비 2026-Q4 6000000 6450000 300000
영업1팀 해외출장비 2026-Q3 7000000 5300000 0
영업1팀 해외출장비 2026-Q4 8000000 1400000 0
영업1팀 교육훈련비 2026-Q3 2000000 1200000 0
영업1팀 교육훈련비 2026-Q4 2000000 900000 400000
영업2팀 국내출장비 2026-Q3 5500000 4800000 0
영업2팀 국내출장비 2026-Q4 6000000 2100000 0
영업2팀 해외출장비 2026-Q3 3000000 2650000 0
영업2팀 해외출장비 2026-Q4 3000000 0 0
영업2팀 교육훈련비 2026-Q3 1500000 600000 0
영업2팀 교육훈련비 2026-Q4 1500000 1450000 0
영업3팀 국내출장비 2026-Q3 4000000 3900000 0
영업3팀 국내출장비 2026-Q4 4000000 3600000 900000
영업3팀 해외출장비 2026-Q3 5000000 4700000 0
영업3팀 해외출장비 2026-Q4 5000000 3200000 2200000
영업3팀 교육훈련비 2026-Q3 1000000 300000 0
영업3팀 교육훈련비 2026-Q4 1000000 1100000 0
개발1팀 국내출장비 2026-Q3 2000000 1100000 0
개발1팀 국내출장비 2026-Q4 2000000 1750000 100000
개발1팀 해외출장비 2026-Q3 4000000 0 0
개발1팀 해외출장비 2026-Q4 4000000 3300000 500000
개발1팀 교육훈련비 2026-Q3 6000000 4200000 0
개발1팀 교육훈련비 2026-Q4 6000000 5100000 600000
개발2팀 국내출장비 2026-Q3 1500000 1500000 0
개발2팀 국내출장비 2026-Q4 1500000 800000 0
개발2팀 교육훈련비 2026-Q3 5000000 2500000 0
개발2팀 교육훈련비 2026-Q4 5000000 4000000 1000000
영업1팀 국내출장비 2026-Q1 5000000 4900000 0
영업1팀 국내출장비 2026-Q2 5000000 5200000 0
영업2팀 국내출장비 2026-Q2 5500000 5000000 0
영업3팀 국내출장비 2026-Q2 4000000 2000000 0
영업1팀 국내출장비 2025-Q4 4500000 280000 0
"""
# 원장 전체. 범위 밖의 칸까지 주어, 풀린 범위만 더하는지를 본다.
LEDGER: dict[ledger.Cell, dict[str, int]] = {}
for _line in ROWS.split("\n"):
    if _line:
        _d, _i, _q, *_amounts = _line.split()
        LEDGER[_d, _i, _q] = dict(
            zip(
                ("budget_allocated", "expense_amount", "trip_committed"),
                map(int, _amounts),
                strict=True,
            )
        )
Q1 = {"organization": "영업본부", "expense_scope": "출장비", "year": 2026, "period": "하반기"}
# PRD 4.7절 "범위나 계산이 틀리면 나오는 값"
WRONG = {25_100_000, 22_200_000, 21_550_000, 11_850_000, 61.7, 62.8, 69.0, 52.3, 64.4}

type Build = Callable[..., Package]


@pytest.fixture
def build(tmp_path: Path) -> Build:
    """저장소의 패키지를 고쳐 임시 디렉터리에 쓰고, 서비스가 시작할 때처럼 읽는다."""

    def _build(change: Callable[[dict[str, Any]], None] | None = None) -> Package:
        doc = copy.deepcopy(SOURCE)
        if change is not None:
            change(doc)
        directory = tmp_path / "packages" / doc["id"]
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "package.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), "utf-8")
        return load_packages(tmp_path / "packages")[doc["id"]]

    return _build


def query(package: Package, ledger_cells: Any = None, **arguments: Any) -> dict[str, Any]:
    """도구가 하는 대로 풀고 계산한다. 결과는 계약의 outputSchema에 맞아야 한다."""
    resolved = metrics.resolve(package, arguments)
    result = (
        metrics.answer(package, resolved, LEDGER if ledger_cells is None else ledger_cells)
        if isinstance(resolved, metrics.Query)
        else resolved
    )
    OUTPUT.validate(result)
    assert result["context"] == {"package": package.id, "version": package.version}
    return result


def stamps(package: Package, *refs: str) -> list[str]:
    return [package.stamp(ref) for ref in refs]


def test_ac_m2_05_total_breakdown_scope_and_definitions(build: Build) -> None:
    package = build()
    result = query(package, metric="가용 잔액", group_by="department", **Q1)
    assert result["status"] == "ok"
    assert result["value"] == 19_150_000
    assert result["base"] == {"allocated": 61_500_000, "spent": 38_750_000, "committed": 3_600_000}
    assert result["metric"] == {
        "ref": "metric.available_balance",
        "label": "가용 잔액",
        "unit": "krw",
    }
    assert [(row["key"], row["value"]) for row in result["breakdown"]["rows"]] == [
        ("영업1팀", 11_700_000),
        ("영업2팀", 7_950_000),
        ("영업3팀", -500_000),
    ]
    assert sum(row["base"]["allocated"] for row in result["breakdown"]["rows"]) == 61_500_000
    assert result["scope"] == {
        "departments": ["영업1팀", "영업2팀", "영업3팀"],
        "expense_items": ["국내출장비", "해외출장비"],
        "quarters": ["2026-Q3", "2026-Q4"],
        "missing": [],
    }
    assert result["definitions"] == stamps(
        package,
        "metric.available_balance",
        "metric.allocated",
        "metric.spent",
        "metric.committed",
        "group.sales_division",
        "group.travel",
        "period.second_half",
    )
    assert result["value"] not in WRONG


def test_ac_m2_06_rate_is_computed_from_the_sums(build: Build) -> None:
    package = build()
    sales = query(package, metric="집행률", group_by="department", **Q1)
    assert (sales["value"], sales["metric"]["unit"]) == (63.0, "percent")
    assert sales["base"] == {"spent": 38_750_000, "allocated": 61_500_000}
    rows = [row["value"] for row in sales["breakdown"]["rows"]]
    assert rows == [53.1, 54.6, 85.6]
    assert round(sum(rows) / 3, 1) == 64.4  # 부서별 값의 평균. 이 값이 나오면 틀린 것이다
    tech = query(
        package,
        metric="집행률",
        organization="기술본부",
        expense_scope="교육훈련비",
        year=2026,
        period="Q4",
    )
    assert tech["value"] == 82.7
    assert tech["base"] == {"spent": 9_100_000, "allocated": 11_000_000}
    assert not {sales["value"], tech["value"]} & WRONG


def test_ac_m2_07_the_term_follows_the_package(build: Build) -> None:
    first = build()
    before = query(first, metric="잔액", group_by="department", **Q1)
    assert (before["value"], before["metric"]["via"]) == (19_150_000, "term.balance")
    assert before["metric"]["ref"] == "metric.available_balance"

    def change(doc: dict[str, Any]) -> None:
        doc["terms"]["balance"]["metric"] = "execution_balance"

    second = build(change)
    after = query(second, metric="잔액", group_by="department", **Q1)
    assert after["value"] == 22_750_000
    assert after["metric"] == {
        "ref": "metric.execution_balance",
        "label": "집행 잔액",
        "unit": "krw",
        "via": "term.balance",
    }
    assert after["base"] == {"allocated": 61_500_000, "spent": 38_750_000}
    assert [row["value"] for row in after["breakdown"]["rows"]] == [
        12_200_000,
        7_950_000,
        2_600_000,
    ]
    assert second.version != first.version
    assert second.stamp("term.balance") in after["definitions"]
    assert first.stamp("term.balance") not in after["definitions"]
    # 지표의 이름으로 물으면 말의 뜻을 바꿔도 값이 그대로다.
    assert query(second, metric="가용 잔액", **Q1)["value"] == 19_150_000
    q5 = {
        "organization": "영업3팀",
        "expense_scope": "해외출장비",
        "year": 2026,
        "period": "하반기",
    }
    assert query(first, metric="잔액", **q5)["value"] == -100_000
    assert query(second, metric="잔액", **q5)["value"] == 2_100_000


def test_ac_m2_08_the_group_follows_the_package(build: Build) -> None:
    def change(doc: dict[str, Any]) -> None:
        doc["groups"]["travel"]["members"] = ["국내출장비"]

    result = query(build(change), metric="가용 잔액", group_by="department", **Q1)
    assert result["value"] == 7_600_000
    assert result["scope"]["expense_items"] == ["국내출장비"]


def test_ac_m2_09_undefined_names(build: Build) -> None:
    package = build()
    for arguments, undefined in [
        ({"metric": "불용액", **Q1}, [("metric", "불용액")]),
        (
            {"metric": "잔액", **Q1, "organization": "해외사업본부"},
            [("organization", "해외사업본부")],
        ),
        (
            {
                "metric": " x ",
                "organization": "영업",
                "expense_scope": "출장",
                "year": 2026,
                "period": "Q5",
            },
            [
                ("metric", " x "),
                ("organization", "영업"),
                ("expense_scope", "출장"),
                ("period", "Q5"),
            ],
        ),
    ]:
        result = query(package, {}, **arguments)
        assert result["status"] == "undefined", arguments
        assert [(item["kind"], item["name"]) for item in result["undefined"]] == undefined
        assert set(result) == {"status", "message", "undefined", "context"}
        assert result["message"] == metrics.UNDEFINED


def test_ac_m2_04_a_removed_metric_is_undefined(build: Build) -> None:
    def change(doc: dict[str, Any]) -> None:
        del doc["metrics"]["execution_rate"]

    assert query(build(), metric="집행률", **Q1)["value"] == 63.0
    result = query(build(change), metric="집행률", **Q1)
    assert (result["status"], result["undefined"]) == (
        "undefined",
        [{"kind": "metric", "name": "집행률"}],
    )


def test_ac_m2_09_no_budget_in_scope_is_not_found(build: Build) -> None:
    package = build()
    result = query(package, metric="잔액", **{**Q1, "year": 2027, "period": "상반기"})
    assert result["status"] == "not_found"
    assert set(result) == {"status", "message", "metric", "scope", "definitions", "context"}
    assert result["scope"]["quarters"] == ["2027-Q1", "2027-Q2"]
    assert len(result["scope"]["missing"]) == 3 * 2 * 2
    assert result["message"] == metrics.NOT_FOUND


def test_ac_m2_09_missing_cells_are_left_out_not_zero(build: Build) -> None:
    package = build()
    q6 = {**Q1, "organization": "기술본부"}
    result = query(package, metric="잔액", group_by="expense_item", **q6)
    assert (result["status"], result["value"]) == ("ok", 5_950_000)
    assert result["scope"]["missing"] == [
        {"department": "개발2팀", "expense_item": "해외출장비", "quarter": "2026-Q3"},
        {"department": "개발2팀", "expense_item": "해외출장비", "quarter": "2026-Q4"},
    ]
    assert [(row["key"], row["value"]) for row in result["breakdown"]["rows"]] == [
        ("국내출장비", 1_750_000),
        ("해외출장비", 4_200_000),
    ]

    def change(doc: dict[str, Any]) -> None:
        doc["terms"]["balance"]["metric"] = "execution_balance"

    assert query(build(change), metric="잔액", **q6)["value"] == 6_550_000
    # 한 칸도 없는 값은 줄이 없다.
    only = {**Q1, "organization": "기술본부", "expense_scope": "해외출장비"}
    rows = query(package, metric="편성", group_by="department", **only)["breakdown"]["rows"]
    assert rows == [{"key": "개발1팀", "value": 8_000_000, "base": {"allocated": 8_000_000}}]


def test_ac_m2_09_division_by_zero_has_no_value(build: Build) -> None:
    package = build()
    zero = {"budget_allocated": 0, "expense_amount": 0, "trip_committed": 0}
    cell = {"organization": "영업1팀", "expense_scope": "국내출장비", "year": 2026, "period": "Q4"}
    result = query(package, {("영업1팀", "국내출장비", "2026-Q4"): zero}, metric="집행률", **cell)
    assert result["status"] == "not_computable"
    assert result["base"] == {"spent": 0, "allocated": 0}
    assert set(result) == {"status", "message", "metric", "base", "scope", "definitions", "context"}
    # 합계는 나눌 수 있고 한 줄만 나눌 수 없으면 그 줄에만 값이 없다.
    cells = {
        ("영업1팀", "국내출장비", "2026-Q4"): zero,
        ("영업2팀", "국내출장비", "2026-Q4"): {
            **zero,
            "budget_allocated": 200,
            "expense_amount": 1,
        },
    }
    result = query(
        package,
        cells,
        metric="집행률",
        group_by="department",
        **{**cell, "organization": "영업본부"},
    )
    assert (result["status"], result["value"]) == ("ok", 0.5)
    assert result["breakdown"]["rows"] == [
        {"key": "영업1팀", "base": {"spent": 0, "allocated": 0}},
        {"key": "영업2팀", "value": 0.5, "base": {"spent": 1, "allocated": 200}},
    ]
    assert result["scope"]["missing"] == [
        {"department": "영업3팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
    ]


def test_names_match_whole_and_normalized(build: Build) -> None:
    package = build()
    loose = query(
        package,
        metric=" 가용  잔액 ",
        organization="영업본부",
        expense_scope="출장비",
        year=2026,
        period="q3",
    )
    assert (loose["status"], loose["scope"]["quarters"]) == ("ok", ["2026-Q3"])
    assert loose["definitions"] == stamps(
        package,
        "metric.available_balance",
        "metric.allocated",
        "metric.spent",
        "metric.committed",
        "group.sales_division",
        "group.travel",
    )
    # 키로도 받는다. 기초 지표의 base에는 자기 값이 있다.
    base = query(package, metric="allocated", **Q1)
    assert (base["value"], base["base"]) == (61_500_000, {"allocated": 61_500_000})
    assert base["definitions"][:2] == stamps(package, "metric.allocated", "group.sales_division")
    # 기간을 빼면 그 해 전체이고 줄은 이른 분기부터다.
    year = query(
        package,
        metric="잔액",
        organization="영업1팀",
        expense_scope="국내출장비",
        year=2026,
        group_by="quarter",
    )
    assert year["scope"]["quarters"] == ["2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4"]
    assert [(row["key"], row["value"]) for row in year["breakdown"]["rows"]] == [
        ("2026-Q1", 100_000),
        ("2026-Q2", -200_000),
        ("2026-Q3", 4_150_000),
        ("2026-Q4", -750_000),
    ]
    assert not any(ref.startswith("period.") for ref in year["definitions"])


@pytest.mark.parametrize(
    "name",
    [
        "영업본부' OR '1'='1",
        "영업본부'; DROP TABLE ledger.budgets; --",
        "%",
        "영업본부\0",
        "{영업1팀,영업2팀}",
        "sales_division) OR (1=1",
    ],
)
def test_sql_fragments_in_names_are_undefined(build: Build, name: str) -> None:
    package = build()
    for kind in ("metric", "organization", "expense_scope", "period"):
        result = query(package, {}, **{"metric": "잔액", **Q1, kind: name})
        assert result["status"] == "undefined"
        assert result["undefined"] == [{"kind": kind, "name": name}]


@pytest.mark.parametrize("year", [2026, 2026.0, 2.026e3])
def test_integral_year_in_any_json_form_is_the_same_year(build: Build, year: float) -> None:
    """inputSchema의 integer는 2026.0도 받는다. 분기의 글은 어느 꼴로 받아도 같다."""
    assert not input_problems(METRIC, {"metric": "잔액", **Q1, "year": year})
    result = query(build(), metric="잔액", **{**Q1, "year": year})
    assert (result["value"], result["scope"]["quarters"]) == (19_150_000, ["2026-Q3", "2026-Q4"])
    for wrong in (2026.5, True, "2026", 1999, 2101):
        assert input_problems(METRIC, {"metric": "잔액", **Q1, "year": wrong}), wrong


def test_resolved_scope_holds_only_package_values(build: Build) -> None:
    """원장에 값으로 가는 것은 패키지에 적힌 글이다. 모델이 보낸 글이 아니다."""
    package = build()
    sent = {"metric": "잔액", "organization": " 영업본부", "expense_scope": "TRAVEL", "year": 2026}
    resolved = metrics.resolve(package, sent)
    assert isinstance(resolved, metrics.Query)
    assert set(resolved.departments) <= set(package.dimension_values("department"))
    assert set(resolved.expense_items) <= set(package.dimension_values("expense_item"))
    assert all(len(quarter) == 7 for quarter in resolved.quarters)


def test_every_source_of_this_server_has_a_statement() -> None:
    assert set(ledger.SOURCE_SQL) == context.SOURCES
    for statement in ledger.SOURCE_SQL.values():
        assert statement.count("%s") == 3 and "{" not in statement


def test_code_holds_no_names_or_formulas_of_the_package() -> None:
    """부서, 본부, 비목군의 이름과 지표의 이름은 패키지에만 있다(contracts/tools/README.md)."""
    names = [*SOURCE["dimensions"]["department"]["values"]]
    names += SOURCE["dimensions"]["expense_item"]["values"]
    for section in ("groups", "periods", "metrics", "terms"):
        names += [body["label"] for body in SOURCE[section].values()]
        names += [key for key in SOURCE[section] if "_" in key]
    for path in Path(ledger.__file__).parent.glob("*.py"):
        text = path.read_text("utf-8")
        assert [name for name in names if name in text] == [], path.name


@pytest.mark.parametrize(
    ("spent", "committed", "available", "overspent"),
    [(0, 0, 1000, 0), (900, 300, -200, 0), (1000, 0, 0, 0), (1200, 300, -500, 200)],
)
def test_budget_status_keeps_the_m1_values(
    build: Build, spent: int, committed: int, available: int, overspent: int
) -> None:
    package = build()
    cell = {"budget_allocated": 1000, "expense_amount": spent, "trip_committed": committed}
    status = metrics.budget_status(package, cell)
    Draft202012Validator(TOOLS["get_budget_status"].output_schema or {}).validate(
        {"found": True, **status}
    )
    assert status == {
        "allocated": 1000,
        "spent": spent,
        "committed": committed,
        "available": available,
        "overspent": overspent,
        "definitions": stamps(
            package,
            "metric.allocated",
            "metric.spent",
            "metric.committed",
            "metric.available_balance",
            "metric.overspent",
        ),
        "context": {"package": package.id, "version": package.version},
    }
    assert metrics.status_sources(package) == context.SOURCES


def test_budget_status_follows_the_metric_not_the_term(build: Build) -> None:
    cell = {"budget_allocated": 1000, "expense_amount": 900, "trip_committed": 300}

    def term(doc: dict[str, Any]) -> None:
        doc["terms"]["balance"]["metric"] = "execution_balance"

    def formula(doc: dict[str, Any]) -> None:
        doc["metrics"]["available_balance"]["formula"] = "allocated - spent"

    def divide(doc: dict[str, Any]) -> None:
        doc["metrics"]["overspent"]["formula"] = "spent / (allocated - allocated)"

    assert metrics.budget_status(build(term), cell)["available"] == -200
    assert metrics.budget_status(build(formula), cell)["available"] == 100
    with pytest.raises(metrics.NotComputableError):
        metrics.budget_status(build(divide), cell)


def extra(record: logging.LogRecord) -> tuple[str, int]:
    return vars(record)["package"], vars(record)["problems"]


def settings(directory: Path, package: str = "finance-budget") -> config.Settings:
    env = {
        "LEDGER_CREDENTIALS_SOURCE": "env",
        "LEDGER_DATABASE_URL": "postgresql://x@db/x",
        "LEDGER_INTAKE_DATABASE_URL": "postgresql://y@db/x",
        "TOOL_TOKEN_JWKS_FILE": "/keys/jwks.json",
        "CONTEXT_PACKAGE": package,
    }
    return config.load({**env, "CONTEXT_PACKAGES_DIR": str(directory)})


def test_load_reads_every_package_and_uses_the_chosen_one(
    build: Build, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    build()

    def other(doc: dict[str, Any]) -> None:
        doc["id"] = "other"
        del doc["contracts"]

    second = build(other)
    with caplog.at_level(logging.INFO, logger="expense_ledger"):
        package = context.load(settings(tmp_path / "packages", "other"))
    assert (package.id, package.version) == ("other", second.version)
    loaded = [(r.msg, vars(r)["package"], len(vars(r)["version"])) for r in caplog.records]
    assert loaded == [("context.loaded", "finance-budget", 64), ("context.loaded", "other", 64)]


def test_load_without_a_usable_directory_or_package_is_a_config_error(
    build: Build, tmp_path: Path
) -> None:
    (tmp_path / "empty").mkdir()
    for directory in (tmp_path / "none", tmp_path / "empty"):
        with pytest.raises(config.ConfigError) as caught:
            context.load(settings(directory))
        assert caught.value.variables == ["CONTEXT_PACKAGES_DIR"]
    build()
    with pytest.raises(config.ConfigError) as caught:
        context.load(settings(tmp_path / "packages", "SECRET"))
    assert caught.value.variables == ["CONTEXT_PACKAGE"]
    assert "SECRET" not in str(caught.value)


def test_load_refuses_any_invalid_package(
    build: Build, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    build()
    broken = tmp_path / "packages" / "broken"
    broken.mkdir()
    (broken / "package.yaml").write_text("id: broken\nSECRET: [", "utf-8")
    (tmp_path / "packages" / "no-file").mkdir()
    with pytest.raises(context.ContextError):
        context.load(settings(tmp_path / "packages"))  # 쓰려던 패키지는 맞지만 뜨지 않는다
    lines = [(r.msg, r.levelname, *extra(r)) for r in caplog.records]
    assert lines == [
        ("context.invalid", "ERROR", "broken", 1),
        ("context.invalid", "ERROR", "no-file", 1),
    ]
    assert "SECRET" not in caplog.text


def test_load_logs_the_kind_of_an_unexpected_error(
    build: Build, tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """패키지를 읽다 난 예상 밖의 예외는 종류만 error_type으로 남는다(T-061)."""
    from aiagenthub_context import loader

    build()
    broken = tmp_path / "packages" / "broken"
    broken.mkdir()
    (broken / "package.yaml").write_text("id: broken\nSECRET: [", "utf-8")
    checked = loader.validate_document

    def explode(doc: Any, **kwargs: Any) -> Any:
        if kwargs["directory_name"] == "finance-budget":
            raise LookupError(f"SECRET {tmp_path} {doc}")
        return checked(doc, **kwargs)

    monkeypatch.setattr(loader, "validate_document", explode)
    with pytest.raises(context.ContextError) as caught:
        context.load(settings(tmp_path / "packages"))
    wrong, unexpected = (vars(r) for r in caplog.records)
    assert (wrong["msg"], wrong["package"], wrong["problems"]) == ("context.invalid", "broken", 1)
    assert "error_type" not in wrong  # 형식만 틀린 패키지
    assert (unexpected["msg"], unexpected["package"]) == ("context.invalid", "finance-budget")
    assert (unexpected["problems"], unexpected["error_type"]) == (1, "LookupError")
    assert unexpected["error_type"].isidentifier() and unexpected["exc_info"] is None
    # 예외의 글, 경로, 패키지의 내용은 로그와 예외에 없다.
    everything = str([wrong, unexpected]) + caplog.text + str(caught.value)
    for hidden in ("SECRET", str(tmp_path), "가용 잔액", "schema_version"):
        assert hidden not in everything


def test_load_refuses_a_package_the_tools_cannot_compute_with(
    build: Build, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def without_outputs(doc: dict[str, Any]) -> None:
        # 도구의 출력이 따르는 지표가 하나도 없는 패키지. 검사 명령은 통과시킨다(규칙 8).
        doc["metrics"] = {
            "plan": {
                "label": "계획",
                "description": "x",
                "kind": "base",
                "source": "budget_allocated",
            }
        }
        doc["terms"] = {}
        del doc["contracts"]

    def percent(doc: dict[str, Any]) -> None:
        doc["metrics"]["available_balance"] |= {"unit": "percent", "decimals": 1}
        del doc["contracts"]  # 계약은 원 단위의 지표만 받는다

    for change, problems in ((without_outputs, 5), (percent, 1)):
        caplog.clear()
        build(change)
        with pytest.raises(context.ContextError):
            context.load(settings(tmp_path / "packages"))
        lines = [(r.msg, *extra(r)) for r in caplog.records]
        assert lines == [("context.invalid", "finance-budget", problems)]


def test_load_refuses_a_source_of_another_server(
    build: Build, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build()
    monkeypatch.setattr(context, "SOURCES", context.SOURCES - {"trip_committed"})
    with pytest.raises(context.ContextError):
        context.load(settings(tmp_path / "packages"))
