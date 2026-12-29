"""도구 결과의 판 견주기와 패키지 읽기. 외부 구성요소 없이 돈다."""

import json
import logging
import shutil
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_context import Package, load_packages
from aiagenthub_harness import definition
from aiagenthub_harness.context import (
    AgentContext,
    ContextStartupError,
    check_result,
    definition_attributes,
    load_context,
    record_packages,
)

ROOT = Path(__file__).resolve().parents[3]
AGENT_DEFS = Path(__file__).resolve().parent / "agent-defs"
PACKAGE = "finance-budget"


@pytest.fixture(scope="module")
def package() -> Package:
    return load_packages(ROOT / "packages/context")[PACKAGE]


def result_of(package: Package) -> dict[str, Any]:
    return {
        "status": "ok",
        "value": 19_150_000,
        "metric": {"ref": "metric.available_balance", "label": "가용 잔액", "unit": "krw"},
        "scope": {"departments": ["영업1팀"], "expense_items": [], "quarters": [], "missing": []},
        "definitions": [package.stamp("metric.available_balance"), package.stamp("group.travel")],
        "context": {"package": package.id, "version": package.version},
    }


def test_matching_result_is_copied_to_the_span(package: Package) -> None:
    result = result_of(package)
    checked = check_result(AgentContext(package, ()), json.dumps(result, ensure_ascii=False))
    assert checked.matches
    attributes = checked.attributes
    assert json.loads(attributes["aiagenthub.context.definitions"]) == result["definitions"]
    assert json.loads(attributes["aiagenthub.context.resolved"]) == {
        "metric": result["metric"],
        "scope": result["scope"],
    }
    key = "langfuse.observation.metadata.context_def_metric_available_balance"
    assert attributes[key] == package.definition_hash("metric.available_balance")
    assert "value" not in attributes["aiagenthub.context.resolved"]


def change(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def apply(result: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        target: Any = result
        for name in parents:
            target = target[name]
        target[last] = value

    return apply


@pytest.mark.parametrize(
    "tamper",
    [
        change("context.version", "0" * 64),
        change("context.version", None),
        change("context.package", "other-package"),
        change("context", "finance-budget"),
        change("context", {}),
        change("context", None),
        change("definitions", "metric.available_balance"),
        change("definitions", ["metric.available_balance@000000000000"]),
        change("definitions", ["metric.no_such@000000000000"]),
        change("definitions", ["metric.available_balance"]),
        change("definitions", [{"ref": "metric.available_balance"}]),
        # 조항은 계산에 쓰는 정의가 아니다. 해시가 맞아도 받지 않는다.
        lambda result: result["definitions"].append("contract.budget_transfer.item_defined@x"),
    ],
)
def test_untrusted_result_that_does_not_match(
    package: Package, tamper: Callable[[dict[str, Any]], None]
) -> None:
    result = result_of(package)
    tamper(result)
    checked = check_result(AgentContext(package, ()), json.dumps(result, ensure_ascii=False))
    assert not checked.matches
    assert checked.attributes == {}


def test_contract_clause_is_not_a_definition_a_tool_may_name(package: Package) -> None:
    result = result_of(package)
    result["definitions"] = [package.stamp("contract.budget_transfer.item_defined")]
    assert not check_result(AgentContext(package, ()), json.dumps(result)).matches


@pytest.mark.parametrize(
    "text",
    ["", "글", "[1, 2]", "null", '{"status": "ok"}', "[" * 100_000, '{"context"', "NaN", "12"],
)
def test_result_without_a_top_level_context_is_not_checked(package: Package, text: str) -> None:
    checked = check_result(AgentContext(package, ()), text)
    assert checked.matches and checked.attributes == {}


def test_nested_context_is_not_the_tool_s_context(package: Package) -> None:
    text = json.dumps({"rows": [{"context": {"package": "x", "version": "y"}}]})
    assert check_result(AgentContext(package, ()), text).matches


def test_result_with_only_a_context(package: Package) -> None:
    """정의되지 않은 이름의 결과처럼 definitions, metric, scope가 없어도 판이 같으면 받는다."""
    text = json.dumps({"context": {"package": package.id, "version": package.version}})
    checked = check_result(AgentContext(package, ()), text)
    assert checked.matches and checked.attributes == {}


def test_definition_attributes_follow_the_telemetry_contract(package: Package) -> None:
    stamps = (package.stamp("term.balance"), package.stamp("period.second_half"))
    attributes = definition_attributes(stamps)
    assert attributes == {
        "aiagenthub.context.definitions": json.dumps(list(stamps)),
        "langfuse.observation.metadata.context_definitions": ",".join(stamps),
        "langfuse.observation.metadata.context_def_term_balance": stamps[0].partition("@")[2],
        "langfuse.observation.metadata.context_def_period_second_half": stamps[1].partition("@")[2],
    }
    assert definition_attributes(()) == {
        "aiagenthub.context.definitions": "[]",
        "langfuse.observation.metadata.context_definitions": "",
    }


def test_load_context_logs_what_it_read(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    packages = load_context(ROOT / "packages/context")
    records = [vars(r) for r in caplog.records if r.getMessage() == "context.loaded"]
    assert [(r["package"], r["version"]) for r in records] == [
        (p.id, p.version) for p in packages.values()
    ]


@pytest.mark.parametrize("problem", ["missing", "empty", "invalid"])
def test_load_context_refuses(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, problem: str
) -> None:
    directory = tmp_path / "context"
    if problem != "missing":
        directory.mkdir()
    if problem == "invalid":
        shutil.copytree(ROOT / "packages/context" / PACKAGE, directory / "renamed-package")
    with pytest.raises(ContextStartupError) as caught:
        load_context(directory)
    [record] = [vars(r) for r in caplog.records]
    if problem == "invalid":
        # id가 디렉터리 이름과 다르다(규칙 1).
        assert (record["msg"], record["package"]) == ("context.invalid", "renamed-package")
        assert record["problems"] >= 1
    else:
        assert (record["msg"], record["variable"]) == ("config.invalid", "CONTEXT_PACKAGES_DIR")
    assert record["levelno"] == logging.ERROR
    assert str(tmp_path) not in str(record) + str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__context__ is None


class NoRows:
    """남긴 줄을 돌려주지 않는 가짜 연결. 받은 명령과 값을 남긴다.

    runtime 역할은 줄을 지울 수 없어 진짜 DB로는 이 경우를 만들지 못한다.
    """

    def __init__(self) -> None:
        self.executed: list[tuple[str, tuple[Any, ...]]] = []

    @asynccontextmanager
    async def connection(self) -> AsyncGenerator["NoRows"]:
        yield self

    async def execute(self, query: str, params: tuple[Any, ...]) -> "NoRows":
        self.executed.append((" ".join(query.split()), params))
        return self

    async def fetchone(self) -> None:
        return None


async def test_record_packages_refuses_when_the_recorded_row_is_gone(
    package: Package, caplog: pytest.LogCaptureFixture
) -> None:
    pool: Any = NoRows()
    with pytest.raises(ContextStartupError) as caught:
        await record_packages(pool, {package.id: package})
    assert str(caught.value) == "남긴 판의 줄이 없다"
    # 넣은 뒤에 그 판을 다시 읽었고, 줄이 없자 거기서 멈췄다.
    insert, reread = pool.executed
    assert insert[0].startswith("INSERT INTO app.context_packages")
    assert insert[1] == (package.version, package.id, package.content)
    assert reread[0].startswith("SELECT") and reread[1] == (package.version,)
    # 내용이 다른 때와 다른 길이다. 그 로그는 남지 않는다.
    assert not caplog.records


def parse(tmp_path: Path, package: Package, context: Any) -> Any:
    """시험용 정의에 context를 넣어 해석한다."""
    target = tmp_path / "agent-defs"
    shutil.copytree(AGENT_DEFS, target)
    spec = {"id": "expense-agent", "description": "시험", "tools": [], "context": context}
    (target / "expense-agent/agent.yaml").write_text(json.dumps(spec), encoding="utf-8")
    source = definition.read_source(target, "expense-agent")
    return definition._parse(
        source, target, ROOT / "contracts/tools", {package.id: package}, "expense-agent"
    )


def test_definition_context_is_bound_to_the_loaded_package(
    tmp_path: Path, package: Package
) -> None:
    parsed = parse(tmp_path, package, {"package": PACKAGE, "always": ["metric.spent"]})
    assert parsed.context == AgentContext(package, ("metric.spent",))
    assert parsed.context.package is package


@pytest.mark.parametrize(
    ("context", "reason"),
    [
        ({"package": "other"}, "unknown_context_package"),
        ({"package": PACKAGE, "always": ["metric.no_such"]}, "unknown_context_definition"),
        (
            {"package": PACKAGE, "always": ["contract.budget_transfer.item_defined"]},
            "schema_mismatch",
        ),
        ({"package": PACKAGE, "extra": 1}, "schema_mismatch"),
        ({"package": "../finance-budget"}, "schema_mismatch"),
        (None, "schema_mismatch"),
    ],
)
def test_definition_context_that_cannot_be_used(
    tmp_path: Path, package: Package, context: Any, reason: str
) -> None:
    assert parse(tmp_path, package, context) == reason


def test_load_context_logs_the_kind_of_an_unexpected_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """패키지를 읽다 난 예상 밖의 예외는 종류만 error_type으로 남는다(T-061)."""
    from aiagenthub_context import loader

    marker = "예외의-글-41c7"
    checked = loader.validate_document

    def explode(doc: Any, **kwargs: Any) -> Any:
        if kwargs["directory_name"] == PACKAGE:
            raise LookupError(f"{marker} {tmp_path} {doc}")
        return checked(doc, **kwargs)

    directory = tmp_path / "context"
    shutil.copytree(ROOT / "packages/context", directory)
    # 형식만 틀린 패키지. id가 디렉터리 이름과 다르다(규칙 1).
    shutil.copytree(ROOT / "packages/context" / PACKAGE, directory / "renamed-package")
    monkeypatch.setattr(loader, "validate_document", explode)
    with pytest.raises(ContextStartupError) as caught:
        load_context(directory)
    records = {vars(r)["package"]: vars(r) for r in caplog.records}
    assert len(caplog.records) == 2 and records.keys() == {PACKAGE, "renamed-package"}
    assert {r["msg"] for r in records.values()} == {"context.invalid"}
    unexpected = records[PACKAGE]
    assert (unexpected["problems"], unexpected["error_type"]) == (1, "LookupError")
    assert unexpected["error_type"].isidentifier() and unexpected["exc_info"] is None
    assert "error_type" not in records["renamed-package"]
    # 예외의 글, 경로, 패키지의 내용은 로그와 예외에 없다.
    everything = str(list(records.values())) + caplog.text + str(caught.value)
    for hidden in (marker, str(tmp_path), "가용 잔액", "schema_version"):
        assert hidden not in everything
    assert caught.value.__cause__ is None and caught.value.__context__ is None
