"""진짜 고르기와 붙이기(aiagenthub_context)가 만든 글로 읽는 쪽을 본다."""

from typing import Any

import pytest
from aiagenthub_context import load_packages, select
from aiagenthub_evals.contracts import ROOT
from aiagenthub_evals.prompts import injected, system_text, tool_names
from aiagenthub_evals.scenarios import QUESTIONS

PACKAGE = load_packages(ROOT / "packages/context")["finance-budget"]


def request(*system: Any) -> dict[str, Any]:
    messages = [{"role": "system", "content": content} for content in system]
    messages.append({"role": "user", "content": "- [metric.spent@000000000000] 질문에 적은 글"})
    tools = [{"type": "function", "function": {"name": "query_budget_metric"}}]
    return {"body": {"messages": messages, "tools": tools}}


def rendered(question: str) -> str:
    return select(PACKAGE, (), [question]).text


def test_injected_definitions() -> None:
    made = request("# 지침\n\n- 규칙 하나\n\n" + rendered(QUESTIONS["Q1"]))
    found = injected(made)
    assert found is not None
    assert (found.package, found.version) == ("finance-budget", PACKAGE.version)
    assert {"metric.available_balance", "term.balance", "group.travel"} <= found.ids
    assert "concept.policy_excess" not in found.ids
    assert found.refs == select(PACKAGE, (), [QUESTIONS["Q1"]]).stamps
    assert found.texts["term.balance"].endswith("가용 잔액")
    assert tool_names(made) == ["query_budget_metric"]


def test_parts_and_no_definitions() -> None:
    parts = [{"type": "text", "text": "지침"}, {"type": "text", "text": rendered("집행률은?")}]
    found = injected(request(parts))
    assert found is not None and "metric.execution_rate" in found.ids
    # 사용자의 글에 적힌 것은 붙은 정의가 아니다.
    assert injected(request("지침")) is None
    assert system_text(request("하나", "둘")) == "하나\n둘"


def test_text_that_breaks_the_contract_is_an_error() -> None:
    text = rendered(QUESTIONS["Q1"])
    [head] = [line for line in text.split("\n") if line.startswith("컨텍스트 패키지")]
    [line] = [line for line in text.split("\n") if "[metric.spent@" in line]
    for broken, reason in (
        (text.replace(head, ""), "줄이 없다"),
        (f"{text}\n{head}", "여럿"),
        (f"{text}\n{line}", "두 번"),
        (text.replace("[metric.spent@", "[metric.spent#"), "계약과 다르다"),
    ):
        with pytest.raises(ValueError, match=reason):
            injected(request(broken))
