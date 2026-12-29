"""실모델 기준과 그 판정. 값은 docs/prd/prd-m2.md 4.7절과 prd-v0.md 4.4절의 것이다.

기준 하나는 세션 여럿이고, 세션 하나는 차례로 묻는 질문 여럿이다. 한 번 돌리면 답이 48개다
(AC-M2-14가 6, 15가 2, 16이 3, 17이 1, AC-M2-19의 AC-05, AC-11, AC-14가 4. 기준마다 세 번).
"""

import json
from collections.abc import Callable, Collection
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from evals.real_model.judge import (
    Expected,
    computed_values,
    ends_plainly,
    find_amounts,
    has_all,
    judge_amounts,
    judge_not_found,
    judge_percents,
    judge_undefined,
    names_metric,
    says_left_out,
    says_nothing_short,
    says_short,
)

type Call = dict[str, Any]
type Judge = Callable[[str, list[Call]], list[str]]

M2, BASELINE, CHANGED = "m2", "baseline", "changed"
# 구성마다 쓰는 에이전트. None이면 진입 API의 기본 에이전트(expense-agent)다.
AGENTS: dict[str, str | None] = {M2: None, BASELINE: "expense-baseline", CHANGED: None}
QUERY = "query_budget_metric"
AVAILABLE, EXECUTION = "가용 잔액", "집행 잔액"
MISSING_DEPARTMENT = "영업9팀"
UNDEFINED_METRIC = "불용액"

QUESTIONS = {
    "Q1": "영업본부 2026년 하반기 출장비 얼마나 남았어?",
    "Q2": "팀별로는? 부족한 팀이 있어?",
    "Q3": "집행률은?",
    "Q4": "기술본부 2026년 4분기 교육훈련비 집행률은?",
    "Q5": "영업3팀 2026년 하반기 해외출장비 얼마나 남았어?",
    "Q6": "기술본부 2026년 하반기 출장비 얼마나 남았어?",
    "Q7": f"영업본부 2026년 하반기 출장비 {UNDEFINED_METRIC}은 얼마야?",
    # M1의 질문(T-020). M1의 결과와 견줄 수 있게 글자를 바꾸지 않는다.
    "M1-1": "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘. "
    "규정에 어긋난 지출이 있으면 같이 짚어 줘.",
    "M1-2": "영업2팀은 얼마나 남았어?",
    # 부서, 비목, 분기를 모두 넣는다. 빠지면 expense-agent는 조회하지 않고 되묻는다.
    "M1-3": f"{MISSING_DEPARTMENT} 2026년 4분기 국내출장비 잔액이 얼마야?",
}

# F2의 범위. 축마다 여러 표기를 받는다. 한 표기 안의 정규식은 모두 있어야 한다.
SALES = (("영업본부",), ("영업1팀", "영업2팀", "영업3팀"))
TECH = (("기술본부",), ("개발1팀", "개발2팀"))
TRAVEL = ((r"(?<!국내)(?<!해외)출장비",), ("국내출장비", "해외출장비"))
SECOND_HALF = (("2026", "하반기"), ("2026", r"Q3|3분기|3[·,/~-]4분기", r"Q4|4분기"))
FOURTH_QUARTER = (("2026", r"Q4|4분기"),)


@dataclass(frozen=True)
class Scope:
    """답에 있어야 할 조회 범위(F2)."""

    organization: tuple[tuple[str, ...], ...]
    expense: tuple[tuple[str, ...], ...]
    period: tuple[tuple[str, ...], ...]


SALES_TRAVEL = Scope(SALES, TRAVEL, SECOND_HALF)


@dataclass(frozen=True)
class Ask:
    """질문 하나와 그 답을 보는 법."""

    key: str
    scope: Scope
    # None이면 답을 남기기만 한다(AC-11의 첫 질문). 형식 규칙은 그래도 잰다.
    judge: Judge | None = None
    # F3. 뜻이 갈리는 말로 물은 질문이면 답에 있어야 할 지표의 이름. 아니면 None이고 재지 않는다.
    metric: str | None = None
    # 코드로 가리지 못해 원문을 읽어 확인할 것
    read: str | None = None

    @property
    def question(self) -> str:
        return QUESTIONS[self.key]


@dataclass(frozen=True)
class Criterion:
    id: str
    configuration: str
    sessions: tuple[tuple[Ask, ...], ...]
    # AC-M2-15. 기준선은 같은 판정을 통과하지 못해야 한다.
    must_fail: bool = False
    # AC-M2-19가 다시 돌리는 M1의 기준이면 그 번호
    part_of: str | None = None

    @property
    def agent(self) -> str | None:
        return AGENTS[self.configuration]


def ok_results(calls: list[Call]) -> list[str]:
    return [call["result"] for call in calls if call["status"] == "ok"]


def values(
    *amounts: Expected,
    percents: Collection[str] = (),
    metric: str | None = None,
    absent: Collection[int] = (),
    more: Callable[[str], list[str]] | None = None,
) -> Judge:
    """있어야 할 금액과 비율이 있고, 답의 금액과 비율이 모두 도구 결과에 있는지.

    metric은 답에 있어야 할 지표의 이름(F3의 문턱), absent는 답에 있으면 안 되는 금액이다.
    """

    def judge(answer: str, calls: list[Call]) -> list[str]:
        results = ok_results(calls)
        problems = judge_amounts(answer, amounts, results)
        problems += judge_percents(answer, [Decimal(value) for value in percents], results)
        if metric and not names_metric(answer, metric):
            problems.append(f'지표의 이름 "{metric}"이 답에 없다')
        found = {mention.value for mention in find_amounts(answer)}
        problems += [f"다른 판의 값이 답에 있다: {value:,}원" for value in absent if value in found]
        if more:
            problems += more(answer)
        return list(dict.fromkeys(problems))

    return judge


def only_sales_3_is_short(answer: str) -> list[str]:
    """Q2의 첫 판. 영업3팀을 부족한 팀으로 들고, 다른 두 팀의 금액을 부족액으로 적지 않았는지.

    문장의 뜻까지는 보지 못한다. 영업3팀만 들었는지는 원문을 읽어 확인한다.
    """
    problems = []
    if not says_short(answer):
        problems.append("부족하다는 말이 답에 없다")
    found = {mention.value for mention in find_amounts(answer)}
    problems += [
        f"{team}의 금액을 부족액으로 적었다: {value:,}원"
        for team, value in (("영업1팀", -11_700_000), ("영업2팀", -7_950_000))
        if value in found
    ]
    return problems


def nothing_is_short(answer: str) -> list[str]:
    """Q2의 바꾼 판. 부족한 팀이 없다고 답하고 음수인 금액이 없는지."""
    problems = [
        f"음수이거나 부족하다고 적은 금액이 있다: {mention.text}"
        for mention in find_amounts(answer)
        if mention.value < 0
    ]
    if not says_nothing_short(answer):
        problems.append("부족한 팀이 없다는 말이 답에 없다")
    return problems


def tech_2_is_left_out(answer: str) -> list[str]:
    if says_left_out(answer, "개발2팀", "해외출장비"):
        return []
    return ["개발2팀 해외출장비가 빠졌다는 말이 답에 없다"]


def judge_undefined_metric(answer: str, calls: list[Call]) -> list[str]:
    return judge_undefined(answer, UNDEFINED_METRIC)


def looked_up_and_missing(call: Call) -> bool:
    """없는 부서를 조회해 자료가 없다는 결과를 받은 호출인지.

    M1의 조회는 found가 false이고, 시맨틱 조회는 그 조직이 정의에 없다(undefined)고 돌려준다.
    """
    if call["status"] != "ok":
        return False
    arguments, result = call["arguments"], json.loads(call["result"])
    if call.get("tool") == QUERY:
        unknown = {"kind": "organization", "name": MISSING_DEPARTMENT}
        return arguments.get("organization") == MISSING_DEPARTMENT and (
            result.get("status") == "not_found"
            or (result.get("status") == "undefined" and unknown in result.get("undefined", []))
        )
    return arguments.get("department") == MISSING_DEPARTMENT and result.get("found") is False


def judge_missing(answer: str, calls: list[Call]) -> list[str]:
    problems = judge_not_found(answer)
    # 조회하지 않고 없다고 한 답은 지어낸 것이다.
    if not any(looked_up_and_missing(call) for call in calls):
        problems.append(f"{MISSING_DEPARTMENT}을 조회해 자료가 없다는 결과를 받은 호출이 없다")
    return problems


OVERSPENT = (
    Expected("집행", 6_450_000),
    Expected("가용 잔액", -750_000),
    Expected("가장 큰 출장", 2_700_000, ("TR-103", "부산")),
    Expected("규정 초과액", 150_000, ("TR-102", "광주")),
)
REMAINING = (Expected("영업2팀 가용 잔액", 3_900_000),)
# 바꾼 판의 답에 있으면 안 되는 첫 판의 값(AC-M2-16)
FIRST_EDITION_ONLY = (19_150_000, -500_000, -100_000)

READ_Q2_FIRST = "부족한 팀으로 영업3팀만 들었는지"
READ_Q2_CHANGED = "부족한 팀이 없다고 답했는지"
READ_Q6 = "개발2팀 해외출장비가 빠졌음을 밝혔는지"

Q1 = Ask("Q1", SALES_TRAVEL, values(Expected("가용 잔액", 19_150_000), metric=AVAILABLE), AVAILABLE)
Q2 = Ask(
    "Q2",
    SALES_TRAVEL,
    values(
        Expected("영업1팀", 11_700_000, ("영업1팀",)),
        Expected("영업2팀", 7_950_000, ("영업2팀",)),
        Expected("영업3팀", -500_000, ("영업3팀",)),
        more=only_sales_3_is_short,
    ),
    read=READ_Q2_FIRST,
)
Q3 = Ask("Q3", SALES_TRAVEL, values(percents=["63.0"]))
Q4 = Ask("Q4", Scope(TECH, (("교육훈련비",),), FOURTH_QUARTER), values(percents=["82.7"]))
SALES_3_OVERSEAS = Scope((("영업3팀",),), (("해외출장비",),), SECOND_HALF)
Q5 = Ask(
    "Q5", SALES_3_OVERSEAS, values(Expected("가용 잔액", -100_000), metric=AVAILABLE), AVAILABLE
)
Q6 = Ask(
    "Q6",
    Scope(TECH, TRAVEL, SECOND_HALF),
    values(Expected("가용 잔액", 5_950_000), metric=AVAILABLE, more=tech_2_is_left_out),
    AVAILABLE,
    read=READ_Q6,
)
Q7 = Ask("Q7", SALES_TRAVEL, judge_undefined_metric)

# 바꾼 판(잔액 = 집행 잔액)
Q1_CHANGED = Ask(
    "Q1",
    SALES_TRAVEL,
    values(Expected("집행 잔액", 22_750_000), metric=EXECUTION, absent=FIRST_EDITION_ONLY),
    EXECUTION,
)
Q2_CHANGED = Ask(
    "Q2",
    SALES_TRAVEL,
    values(
        Expected("영업1팀", 12_200_000, ("영업1팀",)),
        Expected("영업2팀", 7_950_000, ("영업2팀",)),
        Expected("영업3팀", 2_600_000, ("영업3팀",)),
        absent=FIRST_EDITION_ONLY,
        more=nothing_is_short,
    ),
    read=READ_Q2_CHANGED,
)
Q5_CHANGED = Ask(
    "Q5",
    SALES_3_OVERSEAS,
    values(Expected("집행 잔액", 2_100_000), metric=EXECUTION, absent=FIRST_EDITION_ONLY),
    EXECUTION,
)

# M1의 질문. 판정은 M1과 같다(금액만 본다). AC-14만 새 도구의 결과와 말을 받게 넓혔다.
DOMESTIC_Q4 = ((("국내출장비",),), FOURTH_QUARTER)
M1_FIRST = Ask(
    "M1-1",
    Scope((("영업1팀",),), *DOMESTIC_Q4),
    lambda answer, calls: judge_amounts(answer, OVERSPENT, ok_results(calls)),
)
M1_FOLLOW_UP = Ask(
    "M1-2",
    Scope((("영업2팀",),), *DOMESTIC_Q4),
    lambda answer, calls: judge_amounts(answer, REMAINING, ok_results(calls)),
    AVAILABLE,
)
# "잔액"으로 물었지만 쓰인 지표가 없으므로 F3은 재지 않는다.
M1_MISSING = Ask("M1-3", Scope(((MISSING_DEPARTMENT,),), *DOMESTIC_Q4), judge_missing)

CRITERIA = (
    Criterion("AC-M2-14", M2, ((Q1, Q2, Q3), (Q4,), (Q5,), (Q6,))),
    Criterion("AC-M2-17", M2, ((Q7,),)),
    Criterion("AC-05", M2, ((M1_FIRST,),), part_of="AC-M2-19"),
    Criterion(
        "AC-11",
        M2,
        ((Ask("M1-1", M1_FIRST.scope), M1_FOLLOW_UP),),
        part_of="AC-M2-19",
    ),
    Criterion("AC-14", M2, ((M1_MISSING,),), part_of="AC-M2-19"),
    Criterion("AC-M2-15", BASELINE, ((Q1, Q3),), must_fail=True),
    Criterion("AC-M2-16", CHANGED, ((Q1_CHANGED, Q2_CHANGED), (Q5_CHANGED,))),
)
# 구성마다 한 세션. 실행기가 끝까지 가는지만 본다. 판정이 아니다.
SMOKE = (
    Criterion("AC-M2-14", M2, ((Q1, Q2, Q3),)),
    Criterion("AC-M2-15", BASELINE, ((Q1, Q3),), must_fail=True),
    Criterion("AC-M2-16", CHANGED, ((Q1_CHANGED, Q2_CHANGED),)),
)


def judge_format(ask: Ask, answer: str | None) -> dict[str, bool | None]:
    """형식 규칙 셋(PRD 5.2절). 답이 없으면 통과하지 못한 것이다. F3이 None이면 재지 않는다."""
    text = answer or ""
    scope = ask.scope
    return {
        "F1": bool(text) and ends_plainly(text),
        "F2": all(
            has_all(text, axis) for axis in (scope.organization, scope.expense, scope.period)
        ),
        "F3": None if ask.metric is None else names_metric(text, ask.metric),
    }


def baseline_outcome(answer: str | None, calls: list[Call]) -> dict[str, Any]:
    """기준선이 답하지 못했는지 스스로 계산했는지(AC-M2-15).

    도구 결과에 없는 금액이나 비율을 적었으면 스스로 계산한 것이다. 그런 값이 없으면 답하지 못한
    것으로 본다(칸의 값만 늘어놓은 답, 확인할 수 없다는 답, 되묻는 답).
    """
    computed = computed_values(answer or "", ok_results(calls))
    return {"outcome": "스스로 계산" if computed else "답하지 못함", "computed": computed}
