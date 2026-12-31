"""컨텍스트 패키지: 읽기, 판 남기기, 정의 붙이기, 도구 결과의 판 견주기, 스팬.

약속은 contracts/harness/README.md의 "컨텍스트 패키지"다. 가짜 모델, 계약의 도구를 흉내 내는
MCP 서버, 임시 디렉터리의 패키지, 진짜 PostgreSQL로 본다. 기대하는 판과 해시는 예시의 값을
쓰지 않고 패키지에서 스스로 계산한다.
"""

import asyncio
import hashlib
import importlib
import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import psycopg.conninfo
import pytest
import yaml
from aiagenthub_context import (
    Package,
    conversation_scope,
    load_packages,
    select,
    transfer_arguments,
)
from aiagenthub_harness import HarnessError, HarnessEvent, RunRequest, open_harness
from aiagenthub_harness.context import (
    CONTEXT_MISMATCH,
    NOT_ASKED,
    NOT_PROVIDED,
    ContextStartupError,
)
from aiagenthub_harness.middleware import CALL_FAILED
from jsonschema import Draft202012Validator
from psycopg import sql

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
AGENT = "context-agent"
TRANSFER = "request_budget_transfer"  # conftest의 가짜 게이트웨이가 주는 도구
PACKAGE = "finance-budget"
QUERY = "query_budget_metric"
ALWAYS = ["allocated", "spent", "committed", "available_balance", "overspent"]
HEADING = "\n\n## 용어 정의\n"
SCOPE = "\n\n## 이 대화의 조회 조건\n"
Q1 = "영업본부 2026년 하반기 출장비 얼마나 남았어?"
M1_QUESTION = (
    "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘. "
    "규정에 어긋난 지출이 있으면 같이 짚어 줘."
)
Q1_ARGUMENTS = {
    "metric": "잔액",
    "organization": "영업본부",
    "expense_scope": "출장비",
    "year": 2026,
    "period": "하반기",
}
# 모델이 지어낸 id와 판. 스팬에 이것이 남으면 모델의 출력에서 뽑은 것이다.
BOGUS_STAMP = "metric.made_up_by_model@0123456789ab"
BOGUS_VERSION = "f" * 64
Ask = Callable[..., RunRequest]


@pytest.fixture(autouse=True)
def tool_contracts(env: dict, tools_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """context가 있는 에이전트는 query_budget_metric을 쓴다. 그 도구가 든 파일을 읽게 한다."""
    monkeypatch.setenv("TOOL_CONTRACTS_DIR", str(tools_dir))


def loaded(context_dir: Path) -> Package:
    """시험이 기대값을 계산하려고 하네스와 따로 읽은 패키지."""
    return load_packages(context_dir)[PACKAGE]


def edit_package(context_dir: Path, change: Callable[[dict[str, Any]], None]) -> None:
    path = context_dir / PACKAGE / "package.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")


def set_agent_context(agent_dir: Path, context: dict[str, Any] | None) -> None:
    path = agent_dir / AGENT / "agent.yaml"
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec.pop("context", None)
    if context is not None:
        spec["context"] = context
    path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")


def calls(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    function = {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)}
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "call_0", "type": "function", "function": function}],
    }


def queries(*steps: dict[str, Any], answer: str = "확인했습니다.") -> Callable[[dict], dict]:
    """질문마다 steps의 입력으로 query_budget_metric을 차례로 부르고 답한다."""

    def reply(body: dict[str, Any]) -> dict[str, Any]:
        messages = body["messages"]
        last = max(i for i, message in enumerate(messages) if message["role"] == "user")
        done = sum(message["role"] == "tool" for message in messages[last + 1 :])
        if done < len(steps):
            return calls(QUERY, steps[done])
        return {"role": "assistant", "content": answer}

    return reply


def serve(gateway: Any, context_dir: Path) -> None:
    """흉내 내는 서버가 그 디렉터리의 패키지로 답하게 한다. 원장 MCP 서버를 띄운 것과 같다."""
    gateway.serve_package(loaded(context_dir))


def attached(body: dict[str, Any]) -> tuple[str, list[str]]:
    """모델이 받은 요청에서 (붙은 글, 줄마다의 <id>@<해시>)를 꺼낸다. 붙지 않았으면 빈 것이다."""
    systems = [m["content"] for m in body["messages"] if m["role"] == "system"]
    assert len(systems) == 1
    rest = [m for m in body["messages"] if m["role"] != "system"]
    assert "용어 정의" not in json.dumps(rest, ensure_ascii=False)  # 대화에는 넣지 않는다
    # 용어 정의 뒤에 대화의 조회 조건이 붙을 수 있다. 그 글은 아래 "대화의 조회 조건"의 시험이 본다.
    before_scope, _, _ = systems[0].partition(SCOPE)
    _, found, text = before_scope.partition(HEADING)
    if not found:
        return "", []
    lines = [line for line in text.split("\n") if line.startswith("- ")]
    stamps = [re.match(r"- \[([^\]]+)\] \S", line) for line in lines]
    assert all(stamps)  # 넣은 정의마다 id가 붙어 있다
    return text, [stamp.group(1) for stamp in stamps if stamp]


def refs(stamps: list[str]) -> set[str]:
    return {stamp.partition("@")[0] for stamp in stamps}


async def collect(harness: Any, request: RunRequest) -> list[HarnessEvent]:
    return [event async for event in harness.run(request)]


def results(events: list[HarnessEvent]) -> list[dict[str, Any]]:
    return [event.data for event in events if event.type == "tool.completed"]


def rows(admin: psycopg.Connection) -> list[tuple[Any, ...]]:
    query = "SELECT version, package_id, content, recorded_at FROM app.context_packages"
    return admin.execute(f"{query} ORDER BY recorded_at, version").fetchall()


# 정의 붙이기


async def test_text_in_the_package_reaches_the_model(
    env: dict, model: Any, gateway: Any, ask: Ask, agent_dir: Path, context_dir: Path
) -> None:
    """AC-M2-02. 패키지의 뜻풀이에 넣은 문구가 코드와 지침을 고치지 않고 모델에게 간다."""
    marker = "표식-7f3a91"

    def mark(doc: dict[str, Any]) -> None:
        doc["metrics"]["available_balance"]["description"] += f" {marker}"

    edit_package(context_dir, mark)
    instructions = (agent_dir / AGENT / "AGENTS.md").read_text(encoding="utf-8")
    package = loaded(context_dir)
    serve(gateway, context_dir)
    model.reply = queries(Q1_ARGUMENTS)
    async with open_harness() as harness:
        await collect(harness, ask(Q1, agent=AGENT))

    assert len(model.requests) == 2
    for body in model.requests:
        system = body["messages"][0]["content"]
        # 지침은 그대로이고 그 뒤에 빈 줄을 두고 붙는다.
        header = f"컨텍스트 패키지: {PACKAGE}@{package.version}"
        assert system.startswith(f"{instructions}{HEADING}\n{header}\n\n- [")
        text, _ = attached(body)
        assert marker in text
    assert marker not in instructions
    assert (agent_dir / AGENT / "AGENTS.md").read_text(encoding="utf-8") == instructions


@pytest.mark.parametrize(
    ("question", "wanted", "unwanted"),
    [
        (
            Q1,
            {
                "metric.available_balance",
                "metric.allocated",
                "metric.spent",
                "metric.committed",
                "group.travel",
                "period.second_half",
                "group.sales_division",
                "term.balance",
            },
            {"concept.policy_excess", "concept.lodging_limit", "metric.execution_rate"},
        ),
        (M1_QUESTION, {"concept.policy_excess", "metric.overspent"}, {"metric.execution_rate"}),
    ],
)
async def test_definitions_follow_the_question(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    agent_dir: Path,
    context_dir: Path,
    question: str,
    wanted: set[str],
    unwanted: set[str],
) -> None:
    """AC-M2-03. 질문에 나온 말의 정의와 그것이 기대는 정의만 id와 함께 붙는다."""
    # always를 비워 질문만으로 고른 것을 본다.
    set_agent_context(agent_dir, {"package": PACKAGE})
    package = loaded(context_dir)
    serve(gateway, context_dir)
    # 모델의 답과 도구 결과에 나온 말로는 고르지 않는다.
    gateway.query = lambda arguments: "집행률과 숙박 한도를 조회했다."
    # 모델은 사용자가 물은 지표를 조회한다. 묻지 않은 지표의 조회는 하네스가 보내지 않는다.
    arguments = Q1_ARGUMENTS if question == Q1 else {**Q1_ARGUMENTS, "metric": "초과"}
    model.reply = queries(arguments, answer="집행률은 63.0%이고 숙박 한도를 넘지 않았습니다.")
    async with open_harness() as harness:
        first = ask(question, agent=AGENT)
        events = await collect(harness, first)
        # 이름이 없는 후속 질문에도 같은 정의가 붙는다.
        events += await collect(harness, ask("팀별로는?", after=first))

    assert [result["status"] for result in results(events)] == ["ok", "ok"]
    assert len(model.requests) == 4
    chosen = [attached(body)[1] for body in model.requests]
    assert chosen[0] == chosen[1] == chosen[2] == chosen[3]
    assert wanted <= refs(chosen[0])
    assert not unwanted & refs(chosen[0])
    assert chosen[0] == [package.stamp(ref) for ref in sorted(refs(chosen[0]), key=chosen_order)]
    assert chosen[0] == list(select(package, [], [question]).stamps)


def chosen_order(ref: str) -> tuple[int, str]:
    kind, _, key = ref.partition(".")
    return ["dimension", "group", "period", "metric", "term", "concept"].index(kind), key


async def test_always_is_attached_whatever_the_question(
    env: dict, model: Any, ask: Ask, context_dir: Path
) -> None:
    package = loaded(context_dir)
    model.reply = lambda body: {"role": "assistant", "content": "네"}
    async with open_harness() as harness:
        await collect(harness, ask("안녕?", agent=AGENT))
    _, stamps = attached(model.requests[0])
    assert set(stamps) == {package.stamp(f"metric.{key}") for key in ALWAYS}


async def test_nothing_chosen_attaches_nothing(
    env: dict, model: Any, ask: Ask, agent_dir: Path, collector: Any, context_dir: Path
) -> None:
    set_agent_context(agent_dir, {"package": PACKAGE})
    model.reply = lambda body: {"role": "assistant", "content": "네"}
    async with open_harness() as harness:
        await collect(harness, ask("안녕?", agent=AGENT))
    instructions = (agent_dir / AGENT / "AGENTS.md").read_text(encoding="utf-8")
    assert model.requests[0]["messages"][0]["content"] == instructions
    # 붙인 정의가 없어도 어느 판으로 돌았는지는 남는다.
    chat, root = collector.spans()
    for span in (chat, root):
        assert span.attributes["aiagenthub.context.version"] == loaded(context_dir).version
    assert chat.json("aiagenthub.context.definitions") == []
    assert "aiagenthub.context.definitions" not in root.attributes


@pytest.mark.parametrize("removed", [True, False])
async def test_removed_definition_is_not_attached(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path, removed: bool
) -> None:
    """AC-M2-04의 하네스 쪽. 두 쪽의 차이는 패키지의 파일뿐이다."""
    if removed:
        edit_package(context_dir, lambda doc: doc["metrics"].pop("execution_rate"))
    serve(gateway, context_dir)
    rate = {**Q1_ARGUMENTS, "metric": "집행률"}
    model.reply = lambda body: queries(rate if "집행률은?" in str(body) else Q1_ARGUMENTS)(body)
    async with open_harness() as harness:
        first = ask(Q1, agent=AGENT)
        await collect(harness, first)
        events = await collect(harness, ask("집행률은?", after=first))

    before, after = attached(model.requests[0])[1], attached(model.requests[-1])[1]
    assert "metric.execution_rate" not in refs(before)
    assert ("metric.execution_rate" in refs(after)) is not removed
    assert "집행률" not in attached(model.requests[-1])[0] if removed else True
    # 정의되지 않은 이름도 같은 판으로 답한 결과다. 버리지 않는다.
    [result] = results(events)
    assert result["status"] == "ok"
    assert json.loads(result["result"])["status"] == ("undefined" if removed else "ok")


async def test_resumed_run_gets_the_definitions_again(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    package = loaded(context_dir)
    gateway.query = lambda arguments: asyncio.sleep(30)
    model.reply = queries(Q1_ARGUMENTS)
    request = ask(Q1, agent=AGENT)
    async with open_harness() as harness:
        running = asyncio.create_task(collect(harness, request))
        async with asyncio.timeout(10):
            while not gateway.queries:
                await asyncio.sleep(0.02)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        serve(gateway, context_dir)
        events = await collect(harness, ask(after=request))
    assert events[-1].type == "message.assistant"
    # 체크포인트에는 붙인 글이 없고(attached가 본다) 재개한 호출에 새로 붙는다.
    assert len(model.requests) == 2
    assert package.stamp("term.balance") in attached(model.requests[-1])[1]


async def test_agent_without_context_runs_as_before(
    env: dict, model: Any, gateway: Any, ask: Ask, collector: Any, agent_dir: Path
) -> None:
    """context가 없는 에이전트는 정의를 붙이지 않고, 도구 결과의 판도 견주지 않는다."""
    stale = json.dumps({"available": 1, "context": {"package": PACKAGE, "version": "0" * 64}})
    gateway.behavior["get_budget_status"] = lambda: stale
    async with open_harness() as harness:
        events = await collect(harness, ask())
    assert [result["status"] for result in results(events)] == ["ok"] * 3
    assert results(events)[0]["result"] == stale
    instructions = (agent_dir / "expense-agent/AGENTS.md").read_text(encoding="utf-8")
    assert {body["messages"][0]["content"] for body in model.requests} == {instructions}
    for span in collector.spans():
        assert not [name for name in span.attributes if "context" in name]


# 스팬


def ledger_names() -> set[str]:
    """원장의 표와 열의 이름, 그리고 패키지가 원장에 닿는 이름(source)."""
    ddl = (ROOT / "contracts/db/ledger.sql").read_text(encoding="utf-8")
    tables = set(re.findall(r"CREATE TABLE ledger\.(\w+)", ddl))
    columns = set(re.findall(r"^    ([a-z_]+)\s+(?:text|bigint|integer|date)\b", ddl, re.M))
    bindings = json.loads((ROOT / "contracts/context/bindings.json").read_text(encoding="utf-8"))
    assert {"budgets", "trips", "expenses"} <= tables and {"allocated", "amount"} <= columns
    return tables | columns | set(bindings["sources"]) | {"ledger", "source"}


async def test_spans_name_the_definitions(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    context_dir: Path,
    tools_dir: Path,
) -> None:
    """AC-M2-11. 스팬의 값은 하네스가 고른 것과 도구 결과의 것이다. 모델의 출력에서 뽑지 않는다."""
    package = loaded(context_dir)
    serve(gateway, context_dir)
    # 가짜 모델이 도구 입력과 답에 엉뚱한 id와 판을 적는다.
    made_up = {**Q1_ARGUMENTS, "organization": BOGUS_STAMP, "expense_scope": BOGUS_VERSION[:50]}
    answer = f"[{BOGUS_STAMP}] 컨텍스트 패키지: {PACKAGE}@{BOGUS_VERSION} 로 답했습니다."
    model.reply = queries(Q1_ARGUMENTS, made_up, answer=answer)
    request = ask(Q1, agent=AGENT)
    async with open_harness() as harness:
        events = await collect(harness, request)

    spans = collector.spans()
    chats = [span for span in spans if span.name.startswith("chat ")]
    tools = [span for span in spans if span.name == f"execute_tool {QUERY}"]
    root = spans[-1]
    assert (len(spans), len(chats), len(tools)) == (6, 3, 2)

    # 세 스팬 모두에 패키지의 id와 판이 있고, Langfuse에서 찾는 자리에도 같은 값이 있다.
    for span in spans:
        assert span.attributes["aiagenthub.context.package"] == PACKAGE
        assert span.attributes["aiagenthub.context.version"] == package.version
        assert span.attributes["langfuse.observation.metadata.context_package"] == PACKAGE
        assert span.attributes["langfuse.observation.metadata.context_version"] == package.version
        for name, value in span.attributes.items():
            if "context" in name:
                assert BOGUS_STAMP not in value and BOGUS_VERSION not in value
                assert "made_up_by_model" not in name
    assert not [name for name in root.attributes if "definitions" in name or "_def_" in name]

    def definitions(span: Any) -> list[str]:
        stamps = span.json("aiagenthub.context.definitions")
        joined = span.attributes["langfuse.observation.metadata.context_definitions"]
        assert joined == ",".join(stamps)
        each = {
            name.removeprefix("langfuse.observation.metadata.context_def_"): value
            for name, value in span.attributes.items()
            if "context_def_" in name
        }
        expected = {s.partition("@")[0].replace(".", "_"): s.partition("@")[2] for s in stamps}
        assert each == expected
        return stamps

    # 모델 호출: 그 요청에 붙인 정의. 모델이 받은 글과 같고, 스팬의 입력에도 그 글이 있다.
    expected = list(select(package, [f"metric.{key}" for key in ALWAYS], [Q1]).stamps)
    for body, chat in zip(model.requests, chats, strict=True):
        assert definitions(chat) == attached(body)[1] == expected
        system = chat.json("gen_ai.input.messages")[0]
        assert system["parts"][0]["content"] == body["messages"][0]["content"]

    # 도구 호출: 도구가 결과로 돌려준 정의, 풀린 지표와 범위.
    contract = json.loads((tools_dir / "expense-ledger.json").read_text(encoding="utf-8"))
    [schema] = [tool["outputSchema"] for tool in contract["tools"] if tool["name"] == QUERY]
    found, undefined = (json.loads(result["result"]) for result in results(events))
    for result in (found, undefined):
        Draft202012Validator(schema).validate(result)  # 흉내 낸 결과가 계약의 꼴이다
    assert (found["status"], undefined["status"]) == ("ok", "undefined")
    assert definitions(tools[0]) == found["definitions"]
    assert package.stamp("metric.available_balance") in found["definitions"]
    assert tools[0].json("aiagenthub.context.resolved") == {
        "metric": found["metric"],
        "scope": found["scope"],
    }
    assert found["scope"]["departments"] == ["영업1팀", "영업2팀", "영업3팀"]
    # 정의되지 않은 이름의 결과에는 옮길 정의도 풀린 범위도 없다.
    for name in ("definitions", "resolved"):
        assert f"aiagenthub.context.{name}" not in tools[1].attributes

    # M1의 스팬 내용은 그대로다.
    assert not any(span.failed for span in spans)
    completed = results(events)
    for (name, headers), span, end in zip(gateway.received, tools, completed, strict=True):
        assert span.attributes["gen_ai.tool.name"] == name
        assert span.attributes["aiagenthub.call_id"] == headers["x-tool-call-id"] == end["call_id"]
        assert span.attributes["gen_ai.tool.call.result"] == end["result"]
    assert json.loads(root.attributes["gen_ai.output.messages"])[0]["parts"][0]["content"] == answer

    # 모델에게 가는 글에는 뜻풀이와 관계만 있다. 원장의 표와 열 이름, source가 없다.
    names = ledger_names()
    for body in model.requests:
        text, _ = attached(body)
        # 정의의 id와 패키지의 id는 원장의 이름이 아니다. 지표의 키가 열 이름과 같을 수 있어 뺀다.
        prose = re.sub(r"\[[^\]]+\]|컨텍스트 패키지: \S+", "", text)
        assert not set(re.findall(r"[A-Za-z_]+", prose)) & names
        whole = json.dumps(body, ensure_ascii=False)
        assert "ledger." not in whole
        assert not [source for source in ("budget_allocated", "trip_committed") if source in whole]


# 도구 결과의 판


def other_version(result: dict[str, Any]) -> None:
    result["context"]["version"] = "0" * 64


def tampered_definition(result: dict[str, Any]) -> None:
    ref = result["definitions"][0].partition("@")[0]
    result["definitions"][0] = f"{ref}@000000000000"


@pytest.mark.parametrize("change", [other_version, tampered_definition])
async def test_result_of_another_version_is_discarded(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    context_dir: Path,
    caplog: pytest.LogCaptureFixture,
    change: Callable[[dict[str, Any]], None],
) -> None:
    """한 서비스만 다시 띄워 판이 어긋난 때다. 그 값이 답에 들어가지 않는다."""
    package = loaded(context_dir)
    secret_value = 987_654_321

    def stale(arguments: dict[str, Any]) -> dict[str, Any]:
        result = gateway.result_for(package, arguments)
        result["value"] = secret_value
        change(result)
        return result

    gateway.query = stale
    model.reply = queries(Q1_ARGUMENTS)
    request = ask(Q1, agent=AGENT)
    async with open_harness() as harness:
        events = await collect(harness, request)
        # 버린 결과는 체크포인트에도 없다. 다음 질문의 요청에 실리지 않는다.
        model.reply = lambda body: {"role": "assistant", "content": "네"}
        await collect(harness, ask("고마워", after=request))

    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "context_mismatch")
    assert result["result"] == CONTEXT_MISMATCH
    assert events[-1].type == "message.assistant"  # 실행은 실패가 아니다
    assert [m["content"] for m in model.requests[1]["messages"] if m["role"] == "tool"] == [
        CONTEXT_MISMATCH
    ]
    spans = collector.spans()
    [tool] = [span for span in spans if span.name == f"execute_tool {QUERY}"]
    assert tool.failed and tool.attributes["error.type"] == "context_mismatch"
    assert tool.attributes["gen_ai.tool.call.result"] == CONTEXT_MISMATCH
    # 하네스의 판을 넣는다. 도구가 돌려준 판과 정의는 넣지 않는다.
    assert tool.attributes["aiagenthub.context.version"] == package.version
    assert not [name for name in tool.attributes if "definitions" in name or "resolved" in name]
    assert not [name for name in tool.attributes if "context_def_" in name]
    everything = json.dumps(
        [model.requests, [event.data for event in events], [s.attributes for s in spans]],
        ensure_ascii=False,
    )
    assert str(secret_value) not in everything and "0" * 12 not in everything
    [record] = [r for r in caplog.records if r.getMessage() == "tool.context_mismatch"]
    assert vars(record)["call_id"] == result["call_id"]
    assert str(secret_value) not in str(vars(record))


@pytest.mark.parametrize("result", ["글로 된 결과", '["context"]', '{"found": false}'])
async def test_result_without_context_is_passed_on(
    env: dict, model: Any, gateway: Any, ask: Ask, result: str
) -> None:
    gateway.query = lambda arguments: result
    model.reply = queries(Q1_ARGUMENTS)
    async with open_harness() as harness:
        events = await collect(harness, ask(Q1, agent=AGENT))
    [completed] = results(events)
    assert (completed["status"], completed["result"]) == ("ok", result)


# 에이전트 정의의 context


@pytest.mark.parametrize(
    ("context", "reason"),
    [
        ({"package": "no-such-package"}, "unknown_context_package"),
        ({"package": PACKAGE, "always": ["metric.no_such"]}, "unknown_context_definition"),
        ({"package": PACKAGE, "always": ["contract.budget_transfer.item_defined"]}, "schema"),
        ({"always": ["metric.spent"]}, "schema"),
        # 연도의 말(relative_years)은 정의가 아니다. 늘 붙이는 정의로 적을 수 없다(ADR-T074-01).
        ({"package": PACKAGE, "always": ["relative_years.last_year"]}, "schema"),
        ({"package": PACKAGE, "always": ["relative_year.last_year"]}, "schema"),
        ({"package": PACKAGE, "always": ["term.last_year"]}, "unknown_context_definition"),
        ({"package": PACKAGE, "always": ["period.last_year"]}, "unknown_context_definition"),
    ],
)
async def test_definition_must_match_the_loaded_packages(
    env: dict,
    model: Any,
    ask: Ask,
    agent_dir: Path,
    collector: Any,
    caplog: pytest.LogCaptureFixture,
    context: dict[str, Any],
    reason: str,
) -> None:
    set_agent_context(agent_dir, context)
    async with open_harness() as harness:
        with pytest.raises(HarnessError) as caught:
            await collect(harness, ask(Q1, agent=AGENT))
    assert caught.value.code == "agent_definition_invalid"
    [record] = [r for r in caplog.records if r.getMessage() == "agent.definition_invalid"]
    assert vars(record)["reason"].startswith(reason)
    assert model.requests == []
    [span] = collector.spans()
    assert span.failed and span.attributes["error.type"] == "agent_definition_invalid"


async def test_definition_is_read_per_run_but_the_package_is_not(
    env: dict, model: Any, ask: Ask, agent_dir: Path, context_dir: Path
) -> None:
    """도는 동안 패키지의 파일을 바꾸거나 지워도 읽어 둔 판으로 돈다."""
    package = loaded(context_dir)
    model.reply = lambda body: {"role": "assistant", "content": "네"}
    async with open_harness() as harness:
        (context_dir / PACKAGE / "package.yaml").unlink()
        await collect(harness, ask(Q1, agent=AGENT))
        set_agent_context(agent_dir, {"package": PACKAGE})
        await collect(harness, ask(Q1, agent=AGENT))
    first, second = (attached(body) for body in model.requests)
    assert (
        f"{PACKAGE}@{package.version}" in first[0] and f"{PACKAGE}@{package.version}" in second[0]
    )
    assert package.stamp("metric.overspent") in first[1]
    assert package.stamp("metric.overspent") not in second[1]


# 시작: 읽기와 판 남기기


async def start() -> None:
    async with open_harness():
        pass


def logged(caplog: pytest.LogCaptureFixture, message: str) -> list[dict[str, Any]]:
    return [vars(r) for r in caplog.records if r.getMessage() == message]


async def test_versions_are_recorded_once(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    context_dir: Path,
    admin: psycopg.Connection,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """AC-M2-12의 하네스 쪽. 판마다 한 줄이 남고, 남은 줄은 바뀌지 않는다."""
    caplog.set_level(logging.INFO)
    model.reply = lambda body: {"role": "assistant", "content": "네"}
    before = loaded(context_dir)

    async def run_once() -> str:
        async with open_harness() as harness:
            await collect(harness, ask(Q1, agent=AGENT))
        return collector.spans()[-1].attributes["aiagenthub.context.version"]

    assert await run_once() == before.version
    [first] = rows(admin)
    assert first[:3] == (before.version, PACKAGE, before.content)
    assert hashlib.sha256(first[2].encode()).hexdigest() == first[0]
    assert logged(caplog, "context.loaded")[-1]["package"] == PACKAGE
    assert logged(caplog, "context.loaded")[-1]["version"] == before.version

    # 같은 판으로 다시 띄우면 줄이 늘지 않는다.
    assert await run_once() == before.version
    assert rows(admin) == [first]

    # "잔액"이 가리키는 지표를 바꾼다(AC-M2-07의 변경). 새 판이 한 줄 더 남고 앞의 판은 그대로다.
    def repoint(doc: dict[str, Any]) -> None:
        doc["terms"]["balance"]["metric"] = "execution_balance"

    edit_package(context_dir, repoint)
    after = loaded(context_dir)
    assert after.version != before.version
    assert await run_once() == after.version
    assert sorted(rows(admin)) == sorted([first, rows(admin)[-1]])
    by_version = {row[0]: json.loads(row[2]) for row in rows(admin)}
    assert by_version[before.version]["terms"]["balance"]["metric"] == "available_balance"
    assert by_version[after.version]["terms"]["balance"]["metric"] == "execution_balance"


@pytest.mark.parametrize("problem", ["missing", "empty", "no_file", "invalid"])
async def test_does_not_start_without_valid_packages(
    env: dict,
    context_dir: Path,
    admin: psycopg.Connection,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    problem: str,
) -> None:
    marker = "틀린-패키지의-내용-41c7"
    path = context_dir / PACKAGE / "package.yaml"
    if problem == "missing":
        monkeypatch.setenv("CONTEXT_PACKAGES_DIR", str(context_dir / "no-such"))
    elif problem == "empty":
        path.unlink()
        path.parent.rmdir()
    elif problem == "no_file":
        path.unlink()
    else:
        # 묶음의 구성원이 축의 값에 없다(규칙 2).
        edit_package(context_dir, lambda doc: doc["groups"]["travel"]["members"].append(marker))

    with pytest.raises((ValueError, ContextStartupError)) as caught:
        await start()

    if problem in ("missing", "empty"):
        assert [r["variable"] for r in logged(caplog, "config.invalid")] == ["CONTEXT_PACKAGES_DIR"]
    else:
        [record] = logged(caplog, "context.invalid")
        assert (record["package"], record["problems"]) == (PACKAGE, 1)
        assert record["levelno"] == logging.ERROR
    # 틀린 곳의 내용과 경로는 로그와 예외에 넣지 않는다.
    everything = str([vars(r) for r in caplog.records]) + str(caught.value)
    assert marker not in everything and str(context_dir) not in everything
    assert caught.value.__cause__ is None and caught.value.__context__ is None
    assert rows(admin) == []


@pytest.mark.parametrize(
    "statement",
    [
        sql.SQL("REVOKE INSERT ON app.context_packages FROM {}"),
        sql.SQL("REVOKE SELECT ON app.context_packages FROM {}"),
        sql.SQL("DROP TABLE app.context_packages"),
    ],
)
async def test_does_not_start_when_the_version_cannot_be_recorded(
    env: dict, database: str, admin: psycopg.Connection, statement: sql.SQL
) -> None:
    role = psycopg.conninfo.conninfo_to_dict(database)["user"]
    admin.execute(statement.format(sql.Identifier(str(role))))
    with pytest.raises(psycopg.Error):
        await start()


@pytest.mark.parametrize("taken", ["content", "package_id"])
async def test_does_not_start_when_the_version_is_taken(
    env: dict,
    context_dir: Path,
    admin: psycopg.Connection,
    caplog: pytest.LogCaptureFixture,
    taken: str,
) -> None:
    """그 판의 자리에 다른 내용이 먼저 들어가 있다(ADR-T057-01). 넣는 명령은 오류 없이 지나간다."""
    package = loaded(context_dir)
    planted = "먼저-넣은-틀린-내용-5d2e"
    row = (
        (package.version, PACKAGE, planted)
        if taken == "content"
        else (package.version, "planted-id-5d2e", package.content)
    )
    insert = "INSERT INTO app.context_packages (version, package_id, content) VALUES (%s, %s, %s)"
    admin.execute(insert, row)
    kept = rows(admin)

    with pytest.raises(ContextStartupError) as caught:
        await start()

    [record] = logged(caplog, "context.record_mismatch")
    assert (record["package"], record["version"]) == (PACKAGE, package.version)
    assert record["levelno"] == logging.ERROR
    # 표에 있던 내용은 로그와 예외에 넣지 않는다.
    everything = str([vars(r) for r in caplog.records]) + str(caught.value)
    assert "5d2e" not in everything
    assert rows(admin) == kept


async def test_starts_when_the_same_version_is_already_there(
    env: dict, context_dir: Path, admin: psycopg.Connection
) -> None:
    package = loaded(context_dir)
    insert = "INSERT INTO app.context_packages (version, package_id, content) VALUES (%s, %s, %s)"
    admin.execute(insert, (package.version, PACKAGE, package.content))
    kept = rows(admin)
    await start()
    assert rows(admin) == kept


# 사용자가 묻지 않은 지표의 조회 (계약의 "컨텍스트 패키지" 6번, ADR-T066-01)

Q7 = "영업본부 2026년 하반기 출장비 불용액은 얼마야?"
NO_METRIC = "영업본부 2026년 하반기 출장비 현황 알려 줘"
REMAINING = "영업본부 2026년 하반기 출장비 얼마나 남았어?"


def asking(metric: Any) -> dict[str, Any]:
    return {**Q1_ARGUMENTS, "metric": metric}


async def converse(
    harness: Any, model: Any, ask: Ask, turns: list[tuple[str, Any]]
) -> list[dict[str, Any]]:
    """질문마다 모델이 그 지표로 한 번 조회하게 하고, 마지막 질문의 도구 결과를 준다."""
    request, events = None, []
    for question, metric in turns:
        model.reply = queries(asking(metric))
        request = ask(question, agent=AGENT) if request is None else ask(question, after=request)
        events = await collect(harness, request)
    return results(events)


@pytest.mark.parametrize(
    "metric", ["잔액", "가용 잔액", "집행률", "available_balance", " 남은  예산 "]
)
@pytest.mark.parametrize("question", [Q7, NO_METRIC, "영업1팀 이월액이랑 소진율 알려 줘"])
async def test_a_metric_the_user_did_not_ask_for_is_not_sent(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    context_dir: Path,
    caplog: pytest.LogCaptureFixture,
    question: str,
    metric: str,
) -> None:
    """정의에 없는 말을 모델이 다른 지표로 바꿔 조회해도 게이트웨이에 닿지 않는다."""
    caplog.set_level(logging.INFO)
    serve(gateway, context_dir)
    model.reply = queries(asking(metric))
    async with open_harness() as harness:
        events = await collect(harness, ask(question, agent=AGENT))

    assert gateway.received == [] and gateway.queries == []
    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "not_asked")
    assert result["result"] == NOT_ASKED
    assert events[-1].type == "message.assistant"  # 실행은 실패가 아니다
    # 막은 호출도 이벤트의 짝과 스팬을 남긴다.
    [started] = [event.data for event in events if event.type == "tool.started"]
    assert started["call_id"] == result["call_id"] and started["arguments"] == asking(metric)
    assert [m["content"] for m in model.requests[1]["messages"] if m["role"] == "tool"] == [
        NOT_ASKED
    ]
    [tool] = [span for span in collector.spans() if span.name == f"execute_tool {QUERY}"]
    assert tool.failed and tool.attributes["error.type"] == "not_asked"
    assert tool.attributes["gen_ai.tool.call.result"] == NOT_ASKED
    assert not [name for name in tool.attributes if "definitions" in name or "resolved" in name]
    # 로그에는 호출의 id만 남긴다. 지표의 이름은 넣지 않는다.
    [record] = logged(caplog, "tool.not_asked")
    assert record["call_id"] == result["call_id"] and record["levelname"] == "INFO"
    assert (record["session_id"], record["run_id"]) != (None, None)
    assert metric.strip() not in str({k: v for k, v in record.items() if k != "call_id"})


async def test_the_fixed_text_names_no_metric(context_dir: Path) -> None:
    package = loaded(context_dir)
    for key in package.metric_keys():
        assert package.metric(key)["label"] not in NOT_ASKED and key not in NOT_ASKED


@pytest.mark.parametrize(
    ("turns", "status"),
    [
        # 풀리지 않는 말은 견주지 않고 보낸다. 도구가 undefined로 답한다.
        ([(Q7, "불용액")], "undefined"),
        # 견주는 것은 말이 아니라 풀린 지표다.
        ([(REMAINING, "잔액")], "ok"),
        ([(REMAINING, "가용 잔액")], "ok"),
        ([(REMAINING, "편성")], "ok"),  # 물은 지표가 기대는 기초 지표
        # 앞 질문의 지표를 잇는 질문
        ([(REMAINING, "잔액"), ("팀별로는?", "잔액")], "ok"),
        # 정한 한계(ADR의 "남는 틈" 가, 다). 코드가 막지 못한다.
        ([("얼마나 남았어?", "잔액"), ("불용액은?", "잔액")], "ok"),
        ([("이월 잔액은 얼마야?", "잔액")], "ok"),
    ],
)
async def test_a_metric_the_user_asked_for_is_sent(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    context_dir: Path,
    turns: list[tuple[str, str]],
    status: str,
) -> None:
    serve(gateway, context_dir)
    async with open_harness() as harness:
        [result] = await converse(harness, model, ask, turns)
    assert result["status"] == "ok" and json.loads(result["result"])["status"] == status
    assert gateway.count(QUERY) == len(turns)
    assert gateway.queries[-1]["metric"] == turns[-1][1]


async def test_a_later_question_with_another_metric_replaces_what_was_asked(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    serve(gateway, context_dir)
    async with open_harness() as harness:
        turns = [(REMAINING, "잔액"), ("집행률은?", "잔액")]
        [result] = await converse(harness, model, ask, turns)
    assert result["error_kind"] == "not_asked" and gateway.count(QUERY) == 1


async def test_asked_metrics_follow_the_package(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    """ "잔액"이 집행 잔액을 가리키는 판에서는 "가용 잔액"이 막힌다. 낱말이 코드에 없다."""

    def repoint(doc: dict[str, Any]) -> None:
        doc["terms"]["balance"]["metric"] = "execution_balance"

    edit_package(context_dir, repoint)
    serve(gateway, context_dir)
    async with open_harness() as harness:
        [blocked] = await converse(harness, model, ask, [(REMAINING, "가용 잔액")])
        [by_word] = await converse(harness, model, ask, [(REMAINING, "잔액")])
        [by_metric] = await converse(harness, model, ask, [(REMAINING, "집행 잔액")])
    assert blocked["error_kind"] == "not_asked"
    assert by_word["status"] == by_metric["status"] == "ok"
    assert [query["metric"] for query in gateway.queries] == ["잔액", "집행 잔액"]


@pytest.mark.parametrize("metric", [123, None, ["잔액"], {"name": "잔액"}, True])
async def test_a_value_that_is_not_text_is_not_compared(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path, metric: Any
) -> None:
    """견주지 않고 그대로 보낸다. 입력 오류는 도구가 답한다."""
    serve(gateway, context_dir)
    async with open_harness() as harness:
        [result] = await converse(harness, model, ask, [(Q7, metric)])
    assert result.get("error_kind") != "not_asked"
    assert gateway.count(QUERY) == 1


async def test_a_tool_outside_the_list_is_not_available_first(
    env: dict, model: Any, gateway: Any, ask: Ask, agent_dir: Path, context_dir: Path
) -> None:
    path = agent_dir / AGENT / "agent.yaml"
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["tools"].remove(QUERY)
    path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    async with open_harness() as harness:
        [result] = await converse(harness, model, ask, [(Q7, "잔액")])
    assert result["error_kind"] == "not_available" and gateway.received == []


async def test_agent_without_context_sends_any_metric(
    env: dict, model: Any, gateway: Any, ask: Ask, agent_dir: Path, context_dir: Path
) -> None:
    """context가 없는 에이전트는 달라지지 않는다. 견주지 않고, 조회 조건도 붙이지 않는다."""
    set_agent_context(agent_dir, None)
    serve(gateway, context_dir)
    async with open_harness() as harness:
        [first] = await converse(harness, model, ask, [(Q7, "잔액")])
        request = ask(Q1, agent=AGENT)
        await collect(harness, request)
        await collect(harness, ask("영업9팀은?", after=request))
    assert first["status"] == "ok" and gateway.count(QUERY) == 3
    instructions = (agent_dir / AGENT / "AGENTS.md").read_text(encoding="utf-8")
    assert {body["messages"][0]["content"] for body in model.requests} == {instructions}


# 물은 지표를 주지 않는 도구 (계약의 "컨텍스트 패키지" 8번, ADR-T079-01)

STATUS = "get_budget_status"
SALES_1 = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
SALES_2 = {**SALES_1, "department": "영업2팀"}
SALES_3 = {"department": "영업3팀", "expense_item": "해외출장비", "quarter": "2026-Q4"}
Q5 = "영업3팀 2026년 하반기 해외출장비 얼마나 남았어?"
Q5_ARGUMENTS = {**Q1_ARGUMENTS, "organization": "영업3팀", "expense_scope": "해외출장비"}
Q8 = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
Q8_2 = "영업2팀은 얼마나 남았어?"
RATE = "영업1팀 2026년 4분기 국내출장비 집행률은?"
Step = tuple[str, dict[str, Any]]
M1_STEPS: list[Step] = [
    (STATUS, SALES_1),
    ("list_expenses", SALES_1),
    ("check_expense_policy", SALES_1),
]


def balance_means_execution(doc: dict[str, Any]) -> None:
    doc["terms"]["balance"]["metric"] = "execution_balance"


def tools(*steps: Step) -> Callable[[dict], dict]:
    """질문마다 steps의 도구를 하나씩 차례로 부르고 답한다."""

    def reply(body: dict[str, Any]) -> dict[str, Any]:
        messages = body["messages"]
        last = max(i for i, message in enumerate(messages) if message["role"] == "user")
        done = sum(message["role"] == "tool" for message in messages[last + 1 :])
        if done < len(steps):
            return calls(*steps[done])
        return {"role": "assistant", "content": "확인했습니다."}

    return reply


async def talk(
    harness: Any, model: Any, ask: Ask, turns: list[tuple[str, list[Step]]], agent: str = AGENT
) -> list[dict[str, Any]]:
    """질문마다 모델이 그 도구들을 차례로 부르게 하고, 마지막 질문의 도구 결과를 준다."""
    request, events = None, []
    for question, steps in turns:
        model.reply = tools(*steps)
        request = ask(question, agent=agent) if request is None else ask(question, after=request)
        events = await collect(harness, request)
    assert events[-1].type == "message.assistant"  # 실행은 실패가 아니다
    return results(events)


def kinds(done: list[dict[str, Any]]) -> list[tuple[str, str | None]]:
    return [(call["tool"], call.get("error_kind")) for call in done]


@pytest.mark.parametrize(
    ("change", "turns"),
    [
        # 바꾼 판의 Q5와, Q8에 이은 Q8-2
        (balance_means_execution, [(Q5, [(STATUS, SALES_3)])]),
        (
            balance_means_execution,
            [(Q8, [(STATUS, SALES_1)]), (Q8_2, [(STATUS, SALES_2)])],
        ),
        (balance_means_execution, [("부족한 팀이 있어?", [(STATUS, SALES_1)])]),
        # 첫 판에서도 이 도구가 주지 않는 지표는 막힌다.
        (None, [(RATE, [(STATUS, SALES_1)])]),
        (
            None,
            [
                ("집행률은?", [(QUERY, asking("집행률"))]),
                ("예산 현황 알려 줘", [(STATUS, SALES_1)]),
            ],
        ),
        (None, [("영업1팀 2026년 4분기 국내출장비 초과액과 집행률은?", [(STATUS, SALES_1)])]),
    ],
)
async def test_a_tool_that_lacks_the_asked_metric_is_not_sent(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    context_dir: Path,
    caplog: pytest.LogCaptureFixture,
    change: Callable[[dict[str, Any]], None] | None,
    turns: list[tuple[str, list[Step]]],
) -> None:
    caplog.set_level(logging.INFO)
    if change is not None:
        edit_package(context_dir, change)
    serve(gateway, context_dir)
    async with open_harness() as harness:
        done = await talk(harness, model, ask, turns)

    [result] = done
    assert (result["tool"], result["status"], result["error_kind"]) == (
        STATUS,
        "error",
        "not_provided",
    )
    assert result["result"] == NOT_PROVIDED
    # 막힌 호출은 게이트웨이에 닿지 않았다. 앞 질문의 호출만 있다.
    assert gateway.count(STATUS) == sum(
        tool == STATUS for _, steps in turns[:-1] for tool, _ in steps
    )
    # 모델이 받은 것은 고정 문구다.
    told = [m["content"] for m in model.requests[-1]["messages"] if m["role"] == "tool"]
    assert told[-1] == NOT_PROVIDED
    # 막은 호출도 이벤트의 짝과 스팬을 남긴다.
    spans = [span for span in collector.spans() if span.name == f"execute_tool {STATUS}"]
    [tool] = [span for span in spans if span.failed]
    assert tool.attributes["error.type"] == "not_provided"
    assert tool.attributes["gen_ai.tool.call.result"] == NOT_PROVIDED
    assert tool.attributes["aiagenthub.call_id"] == result["call_id"]
    # 로그에는 호출의 id만 남긴다. 사용자의 말도 도구의 입력도 넣지 않는다.
    [record] = logged(caplog, "tool.not_provided")
    assert record["call_id"] == result["call_id"] and record["levelname"] == "INFO"
    assert (record["session_id"], record["run_id"]) != (None, None)
    assert "영업" not in str(record) and not logged(caplog, "tool.not_asked")


async def test_the_lookup_after_a_refusal_gives_the_new_meaning(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    """막힌 뒤 대본이 사용자가 쓴 말로 조회하면 바꾼 뜻의 지표로 풀린다."""
    edit_package(context_dir, balance_means_execution)
    serve(gateway, context_dir)
    async with open_harness() as harness:
        steps = [(STATUS, SALES_3), (QUERY, {**Q5_ARGUMENTS, "metric": "잔액"})]
        refused, looked_up = await talk(harness, model, ask, [(Q5, steps)])
    assert refused["error_kind"] == "not_provided" and looked_up["status"] == "ok"
    assert json.loads(looked_up["result"])["metric"]["ref"] == "metric.execution_balance"
    assert [name for name, _ in gateway.received] == [QUERY]
    # 다시 같은 도구를 불러도 다시 막힌다. 옛 뜻의 값이 나올 길이 없다.
    async with open_harness() as harness:
        again = await talk(harness, model, ask, [(Q5, [(STATUS, SALES_3), (STATUS, SALES_3)])])
    assert kinds(again) == [(STATUS, "not_provided")] * 2 and gateway.count(STATUS) == 0


def test_the_not_provided_text_names_no_tool_or_metric(context_dir: Path) -> None:
    package = loaded(context_dir)
    for key in package.metric_keys():
        assert package.metric(key)["label"] not in NOT_PROVIDED and key not in NOT_PROVIDED
    tool_file = json.loads((ROOT / "contracts/tools/expense-ledger.json").read_text("utf-8"))
    names = re.findall(r'"name": "(\w+)"', json.dumps(tool_file))
    assert STATUS in names and QUERY in names
    assert not [name for name in names if name in NOT_PROVIDED]
    assert NOT_PROVIDED not in (NOT_ASKED, CONTEXT_MISMATCH, CALL_FAILED)


@pytest.mark.parametrize(
    ("change", "turns", "sent"),
    [
        # 첫 판의 Q8(도구 셋)과 Q8-2. M1의 수용 기준의 대화다.
        (
            None,
            [
                (
                    Q8,
                    M1_STEPS,
                ),
                (Q8_2, [(STATUS, SALES_2)]),
            ],
            1,
        ),
        # 바꾼 판의 Q8 첫 질문. "초과"가 기대는 지표는 이 도구가 모두 준다.
        (
            balance_means_execution,
            [
                (
                    Q8,
                    M1_STEPS,
                )
            ],
            3,
        ),
        (None, [("영업9팀 2026년 4분기 국내출장비 잔액이 얼마야?", [(STATUS, SALES_1)])], 1),
        (None, [(Q5, [(STATUS, SALES_3)])], 1),
        # 지표의 말이 한 번도 없는 세션
        (
            balance_means_execution,
            [("영업1팀 2026년 4분기 국내출장비 예산 현황 알려 줘", [(STATUS, SALES_1)])],
            1,
        ),
        # 지표로 묶인 출력이 없는 도구는 물은 지표가 무엇이든 보낸다.
        (
            balance_means_execution,
            [(Q5, [("list_expenses", SALES_3), ("check_expense_policy", SALES_3)])],
            2,
        ),
        (None, [(RATE, [("list_expenses", SALES_1), ("check_expense_policy", SALES_1)])], 2),
        # 조회 도구에는 8번을 걸지 않는다. 6번은 그대로다.
        (balance_means_execution, [(Q5, [(QUERY, {**Q5_ARGUMENTS, "metric": "잔액"})])], 1),
        (None, [(RATE, [(QUERY, asking("집행률"))])], 1),
    ],
)
async def test_a_tool_that_gives_the_asked_metrics_is_sent(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    context_dir: Path,
    change: Callable[[dict[str, Any]], None] | None,
    turns: list[tuple[str, list[Step]]],
    sent: int,
) -> None:
    if change is not None:
        edit_package(context_dir, change)
    serve(gateway, context_dir)
    async with open_harness() as harness:
        done = await talk(harness, model, ask, turns)
    assert [call["status"] for call in done] == ["ok"] * sent
    total = sum(len(steps) for _, steps in turns)
    assert len(gateway.received) == total


async def test_rule_6_still_refuses_the_lookup_tool(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    edit_package(context_dir, balance_means_execution)
    serve(gateway, context_dir)
    async with open_harness() as harness:
        steps = [(QUERY, {**Q5_ARGUMENTS, "metric": "가용 잔액"}), (STATUS, SALES_3)]
        done = await talk(harness, model, ask, [(Q5, steps)])
    assert kinds(done) == [(QUERY, "not_asked"), (STATUS, "not_provided")]
    assert [call["result"] for call in done] == [NOT_ASKED, NOT_PROVIDED]
    assert gateway.received == []


async def test_agent_without_context_is_not_compared(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    """context가 없는 에이전트(M1)의 호출은 바꾼 판에서도 보낸다."""
    edit_package(context_dir, balance_means_execution)
    async with open_harness() as harness:
        done = await talk(harness, model, ask, [(Q5, [(STATUS, SALES_3)])], agent="expense-agent")
    assert kinds(done) == [(STATUS, None)] and gateway.count(STATUS) == 1


async def test_agent_without_a_lookup_tool_is_not_compared(
    env: dict, model: Any, gateway: Any, ask: Ask, agent_dir: Path, context_dir: Path
) -> None:
    """context는 있고 지표의 이름을 받는 도구가 목록에 없다. 막아도 갈 곳이 없어 보낸다."""
    path = agent_dir / AGENT / "agent.yaml"
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["tools"].remove(QUERY)
    path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    edit_package(context_dir, balance_means_execution)
    async with open_harness() as harness:
        steps = [(STATUS, SALES_2), (QUERY, asking("잔액"))]
        done = await talk(harness, model, ask, [(Q8_2, steps)])
    # 목록에 없는 도구는 not_available이 먼저다.
    assert kinds(done) == [(STATUS, None), (QUERY, "not_available")]
    assert [name for name, _ in gateway.received] == [STATUS]


@pytest.mark.parametrize("step", [(STATUS, SALES_3), (QUERY, {**Q5_ARGUMENTS, "metric": "잔액"})])
@pytest.mark.parametrize(
    ("where", "broken"), [("context", "asked_metrics"), ("middleware", "_user_messages")]
)
async def test_a_failure_while_comparing_does_not_send_the_call(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    context_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    step: Step,
    where: str,
    broken: str,
) -> None:
    """사용자의 메시지를 모으거나 물은 지표를 셈하다 예외가 나면 보내지 않고 call_failed다."""
    hidden = "secret-in-the-error-7f3a"
    module = importlib.import_module(f"aiagenthub_harness.{where}")
    original = getattr(module, broken)

    def fail(*args: Any, **more: Any) -> Any:
        # 모델 호출의 고르기는 지나가게 둔다. 도구 호출 앞의 대화는 도구를 부른 답으로 끝난다.
        if broken == "_user_messages" and not getattr(args[0][-1], "tool_calls", None):
            return original(*args, **more)
        raise RuntimeError(hidden)

    monkeypatch.setattr(module, broken, fail)
    serve(gateway, context_dir)
    model.reply = tools(step)
    async with open_harness() as harness:
        events = await collect(harness, ask(Q5, agent=AGENT))

    assert events[-1].type == "message.assistant"
    [result] = results(events)
    assert (result["status"], result["error_kind"]) == ("error", "call_failed")
    assert result["result"] == CALL_FAILED
    assert gateway.received == []
    [record] = logged(caplog, "tool.failed")
    assert record["call_id"] == result["call_id"] and record["error_type"] == "RuntimeError"
    everything = str([vars(r) for r in caplog.records]) + str([e.data for e in events])
    everything += str([span.attributes for span in collector.spans()])
    assert hidden not in everything


# 대화의 조회 조건 (계약의 "컨텍스트 패키지" 7번)


def checkpointed(database: str, text: str) -> bool:
    """그 글이 체크포인트의 어느 표에든 남아 있는가."""
    found = False
    with psycopg.connect(database) as conn:
        for table in ("checkpoint_writes", "checkpoint_blobs"):
            query = sql.SQL(
                "SELECT EXISTS (SELECT FROM checkpoint.{} "
                "WHERE position(convert_to(%s, 'UTF8') IN blob) > 0)"
            ).format(sql.Identifier(table))
            row = conn.execute(query, [text]).fetchone()
            found = found or bool(row and row[0])
        query = "SELECT EXISTS (SELECT FROM checkpoint.checkpoints WHERE checkpoint::text LIKE %s)"
        row = conn.execute(query, [f"%{text}%"]).fetchone()
    return found or bool(row and row[0])


async def test_scope_of_the_conversation_is_attached_after_the_definitions(
    env: dict,
    model: Any,
    gateway: Any,
    ask: Ask,
    collector: Any,
    agent_dir: Path,
    context_dir: Path,
    database: str,
) -> None:
    package = loaded(context_dir)
    serve(gateway, context_dir)
    follow_up = "영업9팀은?"
    model.reply = queries(Q1_ARGUMENTS)
    async with open_harness() as harness:
        first = ask(Q1, agent=AGENT)
        await collect(harness, first)
        await collect(harness, ask(follow_up, after=first))

    instructions = (agent_dir / AGENT / "AGENTS.md").read_text(encoding="utf-8")
    always = [f"metric.{key}" for key in ALWAYS]
    scope = conversation_scope(package, [Q1, follow_up])
    assert scope.startswith("## 이 대화의 조회 조건\n\n") and "- 부서: 영업본부 (앞 질문)" in scope
    assert len(model.requests) == 4
    # 축과 지표의 말이 모두 이번 질문에 있으면 붙지 않는다.
    for body in model.requests[:2]:
        definitions = select(package, always, [Q1]).text
        assert body["messages"][0]["content"] == f"{instructions}\n\n{definitions}"
    # 이어 물으면 지침, 용어 정의, 조회 조건의 순서로 붙는다. 호출마다 새로 만든다.
    for body in model.requests[2:]:
        definitions = select(package, always, [Q1, follow_up]).text
        assert body["messages"][0]["content"] == f"{instructions}\n\n{definitions}\n\n{scope}"
        rest = [m for m in body["messages"] if m["role"] != "system"]
        assert "조회 조건" not in json.dumps(rest, ensure_ascii=False)  # 대화에는 넣지 않는다
    # 체크포인트에 남지 않는다. 질문은 남아 있다(찾는 방법이 맞다는 확인).
    assert checkpointed(database, follow_up)
    assert not checkpointed(database, "이 대화의 조회 조건")
    assert not checkpointed(database, "앞 질문")
    # 모델 호출 스팬의 입력에는 있다. 스팬의 정의 목록에는 넣지 않는다.
    chats = [span for span in collector.spans() if span.name.startswith("chat ")]
    assert len(chats) == 4
    for span in chats[:2]:
        assert "이 대화의 조회 조건" not in span.attributes["gen_ai.input.messages"]
    for span in chats[2:]:
        assert "이 대화의 조회 조건" in span.attributes["gen_ai.input.messages"]
        assert "- 부서: 영업본부 (앞 질문)" in span.attributes["gen_ai.input.messages"]
        stamps = list(select(package, always, [Q1, follow_up]).stamps)
        assert span.json("aiagenthub.context.definitions") == stamps


async def test_scope_is_attached_even_when_no_definition_is_chosen(
    env: dict, model: Any, ask: Ask, agent_dir: Path, context_dir: Path
) -> None:
    set_agent_context(agent_dir, {"package": PACKAGE})
    package = loaded(context_dir)
    question = "영업1팀 2026년 4분기 국내출장비 불용액은?"
    model.reply = lambda body: {"role": "assistant", "content": "정의되어 있지 않습니다."}
    async with open_harness() as harness:
        await collect(harness, ask(question, agent=AGENT))
    assert select(package, [], [question]).text == ""
    scope = conversation_scope(package, [question])
    assert "- 기간: 4분기 (이번 질문)" in scope and "정의된 지표의 말이 없다" in scope
    instructions = (agent_dir / AGENT / "AGENTS.md").read_text(encoding="utf-8")
    assert model.requests[0]["messages"][0]["content"] == f"{instructions}\n\n{scope}"


@pytest.mark.parametrize("has_tool", [True, False])
async def test_transfer_line_is_attached_only_for_an_agent_with_the_tool(
    env: dict, model: Any, ask: Ask, agent_dir: Path, context_dir: Path, has_tool: bool
) -> None:
    """전용 신청의 부서를 적는 줄은 두 부서를 받는 도구가 있는 에이전트에만 붙는다(ADR-T114-01)."""
    if has_tool:
        path = agent_dir / AGENT / "agent.yaml"
        spec = json.loads(path.read_text(encoding="utf-8"))
        spec["tools"].append(TRANSFER)
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    package = loaded(context_dir)
    lookup = "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?"
    request = "영업2팀 같은 비목에서 500,000원을 전용 신청해 줘."
    model.reply = lambda body: {"role": "assistant", "content": "답."}
    async with open_harness() as harness:
        first = ask(lookup, agent=AGENT)
        await collect(harness, first)
        await collect(harness, ask(request, after=first))
    arguments = transfer_arguments()[TRANSFER] if has_tool else None
    scope = conversation_scope(package, [lookup, request], arguments)
    line = (
        "보내는 부서(from_department)는 영업2팀이고 "
        "받는 부서(to_department)는 앞에서 말한 영업3팀이다."
    )
    assert (line in scope) is has_tool
    system = model.requests[-1]["messages"][0]["content"]
    assert system.endswith(f"\n\n{scope}")
    assert (line in system) is has_tool
    assert "전용 신청의 부서" not in model.requests[0]["messages"][0]["content"]


async def test_resumed_run_gets_the_scope_again(
    env: dict, model: Any, gateway: Any, ask: Ask, context_dir: Path
) -> None:
    package = loaded(context_dir)
    serve(gateway, context_dir)
    model.reply = queries(Q1_ARGUMENTS)
    async with open_harness() as harness:
        first = ask(Q1, agent=AGENT)
        await collect(harness, first)
        gateway.query = lambda arguments: asyncio.sleep(30)
        request = ask("영업2팀은?", after=first)
        running = asyncio.create_task(collect(harness, request))
        async with asyncio.timeout(10):
            while len(gateway.queries) < 2:
                await asyncio.sleep(0.02)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        serve(gateway, context_dir)
        events = await collect(harness, ask(after=request))
    assert events[-1].type == "message.assistant"
    scope = conversation_scope(package, [Q1, "영업2팀은?"])
    assert "- 부서: 영업2팀 (이번 질문)" in scope
    assert model.requests[-1]["messages"][0]["content"].endswith(f"\n\n{scope}")
