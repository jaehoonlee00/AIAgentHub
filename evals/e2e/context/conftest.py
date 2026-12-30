"""컨텍스트 경로의 종단 시험(AC-M2-02~09, 11, 12)이 함께 쓰는 것.

질문을 보내고, 그 세션에서 모델이 받은 요청과 도구 결과를 모아 준다.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml
from aiagenthub_evals.scenarios import QUERY, QUESTIONS, conversation, query

ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Asked:
    """질문을 차례로 보내 끝난 한 세션."""

    session_id: str
    requests: list[dict[str, Any]]  # 이 세션에서 모델이 받은 요청. 받은 순서다
    results: list[dict[str, Any]]  # 끝난 도구 호출의 결과. JSON으로 읽은 것이다
    events: list[dict[str, Any]]


@pytest.fixture
def ask(stack) -> Callable[..., Asked]:
    """ask("Q1", "Q3")는 새 세션에서 두 질문을 보낸다. script로 대본을 바꾼다.

    changed는 "잔액"의 뜻을 바꾼 판의 대본을 고른다(scenarios.CHANGED_TURNS).
    """

    def run(*names: str, script: dict[str, Any] | None = None, changed: bool = False) -> Asked:
        stack.model.write_script(script or conversation(*names, changed=changed))
        before = len(stack.model.requests())
        api = stack.api()
        first, *rest = [QUESTIONS.get(name, name) for name in names]
        session_id = api.start(first)
        assert api.wait(session_id)["status"] == "completed"
        for question in rest:
            api.send(session_id, question)
            assert api.wait(session_id)["status"] == "completed"
        events = list(api.events(session_id))
        done = [e["data"] for e in events if e["type"] == "tool.completed"]
        results = [json.loads(call["result"]) for call in done if call["status"] == "ok"]
        return Asked(session_id, stack.model.requests()[before:], results, events)

    return run


@pytest.fixture
def lookup(ask) -> Callable[..., dict[str, Any]]:
    """시맨틱 조회를 한 번 부르고 그 결과를 준다. 인자는 scenarios.query와 같다.

    하네스와 진짜 게이트웨이를 거친다. 질문의 글에는 조회할 지표의 말만 넣는다. 하네스는
    사용자가 묻지 않은 지표의 조회를 게이트웨이로 보내지 않는다(ADR-T066-01).
    """

    def run(metric: str, *scope: Any, **more: Any) -> dict[str, Any]:
        turn = {"steps": [[query(metric, *scope, **more)]], "answer": "조회했습니다."}
        asked = ask(f"{metric} 조회해 줘.", script={"turns": [turn]})
        done = [e["data"] for e in asked.events if e["type"] == "tool.completed"]
        assert [(call["tool"], call["status"]) for call in done] == [(QUERY, "ok")]
        [result] = asked.results
        return result

    return run


@pytest.fixture
def unchanged_code() -> Callable[[Any], None]:
    """정의를 바꾼 뒤에 부른다. 시험 구성이 읽는 에이전트 정의가 저장소의 것 그대로다."""

    def check(stack: Any) -> None:
        source = ROOT / "packages/agent-defs/expense-agent"
        copy = stack.agent_def("expense-agent")
        for name in ("AGENTS.md", "agent.yaml"):
            assert (copy / name).read_bytes() == (source / name).read_bytes(), name

    return check


@dataclass(frozen=True)
class LedgerNames:
    """원장의 이름. 모델에게 가는 요청에 없어야 하는 것이다."""

    qualified: set[str]  # ledger.budgets 같은 표의 이름과 패키지의 source
    bare: set[str]  # 표와 열의 이름 낱말. 도구 입력의 이름과 겹치는 것이 있다


@pytest.fixture
def ledger_names(stack) -> LedgerNames:
    """띄워 둔 DB의 ledger 스키마에서 표와 열의 이름을 읽는다."""
    dump = stack.database_dump()
    tables = re.findall(r"^CREATE TABLE (ledger\.\w+) \((.*?)^\);", dump, re.M | re.S)
    assert len(tables) >= 3, "원장의 표를 찾지 못했다"
    columns = {
        line.split()[0]
        for _, body in tables
        for line in body.strip().split("\n")
        if not line.strip().startswith("CONSTRAINT")
    }
    package = yaml.safe_load(stack.package_file().read_text(encoding="utf-8"))
    sources = {m["source"] for m in package["metrics"].values() if "source" in m}
    assert len(sources) == 3 and len(columns) >= 6
    names = {name for name, _ in tables}
    return LedgerNames(names | sources, {n.split(".")[1] for n in names} | columns | sources)
