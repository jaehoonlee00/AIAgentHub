"""AC-M2-03: 질문에 나온 말의 정의와 그것이 기대는 정의만 모델에게 간다."""

import re

from aiagenthub_evals.prompts import PACKAGE_LINE, Injected, injected, system_text
from aiagenthub_evals.scenarios import conversation


def attached(request: dict) -> str:
    """하네스가 지침 뒤에 붙인 글. 계약이 정한 판의 줄부터 본다. 제목은 하네스가 정한다."""
    text = system_text(request)
    head = PACKAGE_LINE.search(text)
    assert head is not None, "정의가 붙지 않은 요청이다"
    return text[head.start() :]


# docs/prd/prd-v0.md 4.1절의 첫 질문
M1_QUESTION = (
    "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘. "
    "규정에 어긋난 지출이 있으면 같이 짚어 줘."
)
HASH = re.compile(r"- \[[a-z]+\.[a-z0-9_]+@[0-9a-f]{12}\] \S")


def given(asked) -> list[Injected]:
    found = [item for request in asked.requests if (item := injected(request)) is not None]
    assert found and len(found) == len(asked.requests), "정의가 붙지 않은 요청이 있다"
    return found


def lines_of_definitions(request: dict) -> list[str]:
    """붙은 글에서 정의를 적은 줄"""
    return [line for line in attached(request).split("\n") if line.startswith("-")]


def test_ac_m2_03_q1_gets_what_it_names_and_what_that_needs(stack, ask) -> None:
    asked = ask("Q1")
    for found, request in zip(given(asked), asked.requests, strict=True):
        assert (found.package, found.version) == ("finance-budget", stack.package_version())
        # 가용 잔액, 그것이 기대는 편성, 집행, 약정, 그리고 출장비와 하반기
        assert {
            "metric.available_balance",
            "metric.allocated",
            "metric.spent",
            "metric.committed",
            "group.travel",
            "period.second_half",
        } <= found.ids
        # 질문의 "남았"이 가리키는 말과, 질문에 나온 본부도 간다.
        assert {"term.balance", "group.sales_division"} <= found.ids
        assert not {"concept.policy_excess", "concept.lodging_limit"} & found.ids
        assert "metric.execution_rate" not in found.ids
        assert "규정 초과액" not in attached(request)
        assert "숙박 한도" not in attached(request)

        # 넣은 정의마다 id가 붙어 있다. id 없이 적힌 정의의 줄이 없다.
        lines = lines_of_definitions(request)
        assert len(lines) == len(found.refs) == len(found.ids)
        assert all(HASH.match(line) for line in lines)


def test_ac_m2_03_m1_question_gets_the_policy_term(ask) -> None:
    asked = ask(M1_QUESTION, script=conversation("Q8"))
    for found, request in zip(given(asked), asked.requests, strict=True):
        assert "concept.policy_excess" in found.ids
        assert "규정 초과액" in found.texts["concept.policy_excess"]
        assert "metric.execution_rate" not in found.ids
        assert "집행률" not in attached(request)
        lines = lines_of_definitions(request)
        assert len(lines) == len(found.refs) and all(HASH.match(line) for line in lines)
