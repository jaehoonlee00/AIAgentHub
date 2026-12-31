"""도구 결과의 판 견주기와 패키지 읽기. 외부 구성요소 없이 돈다."""

import json
import logging
import shutil
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
import yaml
from aiagenthub_context import (
    Package,
    default_bindings,
    load_packages,
    metric_arguments,
    tool_outputs,
    transfer_arguments,
)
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


# 물은 지표와 견주기 (계약의 "컨텍스트 패키지" 6번)

QUERY = "query_budget_metric"
# 정의된 이름을 품지 않은 말이다. "미집행액"처럼 품은 말은 정한 한계다(ADR의 "남는 틈" 다).
UNDEFINED_WORDS = ["불용액", "이월액", "소진율", "쓴 돈", "현황", "여유 재원", "예산 여유"]


@pytest.mark.parametrize("word", UNDEFINED_WORDS)
def test_no_defined_metric_is_asked_by_an_undefined_word(package: Package, word: str) -> None:
    """낱말을 코드에 적지 않고 막는다. 정의에 없는 어떤 말이든 정의된 지표는 모두 막힌다."""
    context = AgentContext(package, ("metric.available_balance",))  # always는 물은 것이 아니다
    asked = [f"영업본부 2026년 하반기 출장비 {word} 얼마야?"]
    for key in package.metric_keys():
        body = package.metric(key)
        for name in (key, body["label"], *body.get("aliases", [])):
            assert not context.asks_for(QUERY, {"metric": name}, asked), name
    for name in ("잔액", "남은 예산", "balance"):
        assert not context.asks_for(QUERY, {"metric": name}, asked), name
    # 풀리지 않는 말은 견주지 않는다. 도구가 undefined로 답한다.
    assert context.asks_for(QUERY, {"metric": word}, asked)


def test_only_tools_in_the_bindings_are_compared(package: Package) -> None:
    context = AgentContext(package, ())
    assert context.asks_for("get_budget_status", {"metric": "잔액"}, ["불용액은?"])
    assert context.asks_for(QUERY, {}, ["불용액은?"])
    assert context.asks_for(QUERY, "잔액", ["불용액은?"])
    assert context.asks_for(QUERY, {"metric": 3}, ["불용액은?"])
    assert not context.asks_for(QUERY, {"metric": "잔액"}, [])


def test_asking_follows_a_renamed_package(tmp_path: Path) -> None:
    """이름을 모두 바꾼 다른 패키지로도 같다."""
    source = ROOT / "packages/context" / PACKAGE / "package.yaml"
    text = source.read_text(encoding="utf-8")
    for old, new in [
        ("id: finance-budget", "id: renamed"),
        ("label: 잔액", "label: 여유"),
        ("aliases: [남은 예산, 남았, 남은, 남아]", "aliases: [여윳돈]"),
        ("label: 가용 잔액", "label: 쓸 수 있는 돈"),
        ("label: 집행률", "label: 소진율"),
    ]:
        assert old in text
        text = text.replace(old, new)
    (tmp_path / "renamed").mkdir()
    (tmp_path / "renamed/package.yaml").write_text(text, encoding="utf-8")
    context = AgentContext(load_packages(tmp_path)["renamed"], ())
    # 저장소의 패키지에서 통하던 말이 여기서는 정의에 없다.
    for asked in (["잔액은 얼마야?"], ["얼마나 남았어?"], ["집행률은?"]):
        assert not context.asks_for(QUERY, {"metric": "여유"}, asked)
        assert not context.asks_for(QUERY, {"metric": "소진율"}, asked)
    assert context.asks_for(QUERY, {"metric": "쓸 수 있는 돈"}, ["여윳돈이 얼마야?"])
    assert context.asks_for(QUERY, {"metric": "소진율"}, ["소진율은?"])
    assert not context.asks_for(QUERY, {"metric": "여유"}, ["소진율은?"])


def test_an_undefined_word_that_holds_a_defined_name_is_not_blocked(package: Package) -> None:
    """정한 한계(ADR-T066-01의 "남는 틈" 다). 코드가 둘을 가리지 못한다."""
    context = AgentContext(package, ())
    assert context.asks_for(QUERY, {"metric": "집행"}, ["영업본부 미집행액은 얼마야?"])
    assert context.asks_for(QUERY, {"metric": "잔액"}, ["이월 잔액은 얼마야?"])


# 물은 지표를 주지 않는 도구 (계약의 "컨텍스트 패키지" 8번, ADR-T079-01)

STATUS = "get_budget_status"
AGENT_TOOLS = [QUERY, STATUS, "list_expenses", "check_expense_policy"]
Q5 = "영업3팀 2026년 하반기 해외출장비 얼마나 남았어?"
Q8 = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
Q8_2 = "영업2팀은 얼마나 남았어?"
RATE = "영업1팀 2026년 4분기 국내출장비 집행률은?"
NO_WORD = "영업1팀 2026년 4분기 국내출장비 예산 현황 알려 줘"


@pytest.fixture(scope="module")
def changed(tmp_path_factory: pytest.TempPathFactory) -> Package:
    """바꾼 판. "잔액"이 집행 잔액을 가리킨다."""
    source = ROOT / "packages/context" / PACKAGE / "package.yaml"
    doc = yaml.safe_load(source.read_text(encoding="utf-8"))
    doc["terms"]["balance"]["metric"] = "execution_balance"
    folder = tmp_path_factory.mktemp("changed")
    (folder / PACKAGE).mkdir()
    text = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)
    (folder / PACKAGE / "package.yaml").write_text(text, encoding="utf-8")
    package = load_packages(folder)[PACKAGE]
    assert package.definition("term.balance")["metric"] == "execution_balance"
    return package


@pytest.mark.parametrize(
    ("version", "asked"),
    [
        ("changed", [Q5]),
        ("changed", [Q8, Q8_2]),
        ("first", [RATE]),
        # 앞 질문의 지표가 남아 있으면 지표의 말이 없는 질문도 막힌다(받아들이는 것).
        ("first", ["집행률은?", "예산 현황 알려 줘"]),
        # 주는 지표와 주지 않는 지표를 함께 물었다.
        ("first", ["영업1팀 2026년 4분기 국내출장비 초과액과 집행률은?"]),
        # "부족"은 "잔액"에 기댄다.
        ("changed", ["부족한 팀이 있어?"]),
        ("changed", ["영업9팀 2026년 4분기 국내출장비 잔액이 얼마야?"]),
    ],
)
def test_a_tool_that_lacks_an_asked_metric_is_not_provided(
    package: Package, changed: Package, version: str, asked: list[str]
) -> None:
    context = AgentContext(changed if version == "changed" else package, ())
    assert not context.provides(STATUS, AGENT_TOOLS, asked)
    # 지표로 묶인 출력이 없는 도구는 물은 지표가 무엇이든 보낸다.
    for tool in ("list_expenses", "check_expense_policy", QUERY, "없는 도구"):
        assert context.provides(tool, AGENT_TOOLS, asked)
    # 지표의 이름을 받는 도구가 목록에 없으면 견주지 않는다. 막아도 갈 곳이 없다.
    assert context.provides(STATUS, [STATUS, "list_expenses"], asked)
    assert context.provides(STATUS, [], asked)
    # 6번은 그대로다. 사용자가 쓴 말 그대로의 조회는 보낸다.
    for word in ("잔액", "집행률", "초과"):
        if any(word in message for message in asked[-1:]):
            assert context.asks_for(QUERY, {"metric": word}, asked)


@pytest.mark.parametrize(
    ("version", "asked"),
    [
        # M1의 수용 기준의 대화(ADR-T079-01의 표). 첫 판에서 막히지 않는다.
        ("first", [f"{Q8} 규정에 어긋난 지출이 있으면 같이 짚어 줘."]),  # AC-05
        ("first", [Q8, Q8_2]),  # AC-11
        ("first", ["영업9팀 2026년 4분기 국내출장비 잔액이 얼마야?"]),  # AC-14
        ("first", [Q5]),
        ("changed", [Q8]),
        # 지표의 말이 한 번도 없으면 M1처럼 보낸다.
        ("first", [NO_WORD]),
        ("changed", [NO_WORD]),
        ("changed", []),
        # 정의에 없는 말은 물은 지표가 비어 보낸다(ADR의 "남는 틈" 나).
        ("changed", ["영업1팀 2026년 4분기 국내출장비 불용액은 얼마야?"]),
    ],
)
def test_a_tool_that_gives_every_asked_metric_is_provided(
    package: Package, changed: Package, version: str, asked: list[str]
) -> None:
    context = AgentContext(changed if version == "changed" else package, ())
    assert context.provides(STATUS, AGENT_TOOLS, asked)


def test_always_is_not_asked_and_an_asked_metric_must_be_provided(changed: Package) -> None:
    """견주는 것은 사용자의 말과 도구의 이름뿐이다. always도 물은 것이 아니다."""
    context = AgentContext(changed, ("metric.execution_balance", "term.balance"))
    assert context.provides(STATUS, AGENT_TOOLS, [NO_WORD])
    assert not AgentContext(changed, ()).provides(STATUS, AGENT_TOOLS, [Q5])


def test_provided_metrics_come_from_the_bindings(package: Package) -> None:
    """도구가 주는 지표는 bindings.json에서 읽는다. 물은 지표와 같은 꼴(metric.<키>)이다."""
    outputs = tool_outputs()
    assert outputs == {
        tool: frozenset(f"metric.{key}" for key in named.values())
        for tool, named in default_bindings()["tool_outputs"].items()
    }
    assert outputs and all(outputs.values())
    for refs in outputs.values():
        assert all(package.has(ref) for ref in refs)
    # 지금은 두 목록에 함께 든 도구가 없다. 생기면 6번과 8번의 순서를 시험으로 본다.
    assert not set(outputs) & set(metric_arguments())


def test_scope_writes_the_transfer_line_only_with_the_tool(package: Package) -> None:
    """두 부서를 받는 도구가 에이전트의 도구 목록에 있을 때만 그 줄이 붙는다(ADR-T114-01)."""
    context = AgentContext(package, ())
    messages = [
        "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?",
        "영업2팀 같은 비목에서 500,000원을 전용 신청해 줘.",
    ]
    [(tool, names)] = transfer_arguments().items()
    line = (
        f"보내는 부서({names.source})는 영업2팀이고 "
        f"받는 부서({names.target})는 앞에서 말한 영업3팀이다."
    )
    without = context.scope(messages)
    assert without == context.scope(messages, ["get_budget_status", "query_budget_metric"])
    assert without and line not in without
    with_tool = context.scope(messages, ["get_budget_status", tool])
    assert with_tool.startswith(without) and line in with_tool.removeprefix(without)
