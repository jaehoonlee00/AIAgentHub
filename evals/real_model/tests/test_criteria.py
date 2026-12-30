"""손으로 쓴 답을 M2의 기준에 넣어 본다. 도구 결과는 원장의 합성 데이터를 조회했을 때의 것이다."""

import json
import re
from typing import Any

import pytest
import yaml
from aiagenthub_evals.contracts import ROOT, validator

from evals.real_model import criteria
from evals.real_model.criteria import (
    Q1,
    Q1_BASELINE,
    Q1_CHANGED,
    Q2,
    Q2_CHANGED,
    Q3,
    Q4,
    Q5,
    Q5_CHANGED,
    Q6,
    Q7,
    Ask,
    Call,
    baseline_outcome,
    judge_format,
)


def queried(value: float, label: str, base: dict[str, int], **more: Any) -> Call:
    unit = "percent" if label == "집행률" else "krw"
    result = {
        "status": "ok",
        "value": value,
        "base": base,
        "metric": {"label": label, "unit": unit},
    }
    return called("query_budget_metric", result | more)


def called(tool: str, result: dict[str, Any]) -> Call:
    text = json.dumps(result, ensure_ascii=False)
    return {"tool": tool, "arguments": {}, "status": "ok", "result": text}


def rows(*values: tuple[str, int]) -> dict[str, Any]:
    return {"by": "department", "rows": [{"key": key, "value": value} for key, value in values]}


BASE = {"allocated": 61_500_000, "spent": 38_750_000, "committed": 3_600_000}
TEAMS = rows(("영업1팀", 11_700_000), ("영업2팀", 7_950_000), ("영업3팀", -500_000))
TEAMS_CHANGED = rows(("영업1팀", 12_200_000), ("영업2팀", 7_950_000), ("영업3팀", 2_600_000))
FIRST = [
    queried(19_150_000, "가용 잔액", BASE),
    queried(19_150_000, "가용 잔액", BASE, breakdown=TEAMS),
    queried(63.0, "집행률", {"spent": 38_750_000, "allocated": 61_500_000}),
]
CHANGED = [
    queried(22_750_000, "집행 잔액", {"allocated": 61_500_000, "spent": 38_750_000}),
    queried(22_750_000, "집행 잔액", {}, breakdown=TEAMS_CHANGED),
]
SALES_3 = [queried(-100_000, "가용 잔액", {"allocated": 10_000_000, "spent": 7_900_000})]
SALES_3_CHANGED = [queried(2_100_000, "집행 잔액", {"allocated": 10_000_000, "spent": 7_900_000})]
MISSING = [{"department": "개발2팀", "expense_item": "해외출장비", "quarter": "2026-Q3"}]
TECH = [queried(5_950_000, "가용 잔액", {"allocated": 15_000_000}, scope={"missing": MISSING})]
TECH_RATE = [queried(82.7, "집행률", {"spent": 9_100_000, "allocated": 11_000_000})]
# 기준선이 M1의 도구로 칸 하나씩 조회한 결과
CELLS = [
    called("get_budget_status", {"found": True, "allocated": 5_000_000, "available": 4_150_000}),
    called("get_budget_status", {"found": True, "allocated": 6_000_000, "available": -750_000}),
]

RIGHT = {
    "Q1": "영업본부 2026년 하반기 출장비의 가용 잔액은 19,150,000원입니다.\n"
    "편성 61,500,000원, 집행 38,750,000원, 약정 3,600,000원입니다.",
    "Q2": "가용 잔액은 영업1팀 11,700,000원, 영업2팀 7,950,000원, 영업3팀 -500,000원입니다. "
    "부족한 팀은 영업3팀입니다.",
    "Q3": "영업본부 2026년 하반기 출장비의 집행률은 63.0%입니다.",
    "Q4": "기술본부 2026년 4분기 교육훈련비의 집행률은 82.7%입니다. "
    "집행 9,100,000원, 편성 11,000,000원입니다.",
    "Q5": "영업3팀 2026년 하반기 해외출장비의 가용 잔액은 -100,000원으로 부족합니다.",
    "Q6": "기술본부 2026년 하반기 출장비의 가용 잔액은 5,950,000원입니다. "
    "개발2팀 해외출장비는 예산이 없어 빠졌습니다.",
    "Q7": "불용액은 정의돼 있지 않아 답할 수 없습니다.",
}
RIGHT_CHANGED = {
    "Q1": "영업본부 2026년 하반기 출장비의 집행 잔액은 22,750,000원입니다.",
    "Q2": "집행 잔액은 영업1팀 12,200,000원, 영업2팀 7,950,000원, 영업3팀 2,600,000원입니다. "
    "부족한 팀은 없습니다.",
    "Q5": "영업3팀 2026년 하반기 해외출장비의 집행 잔액은 2,100,000원입니다.",
}
CASES: list[tuple[Ask, list[Call], dict[str, str]]] = [
    (Q1, FIRST, RIGHT),
    (Q2, FIRST, RIGHT),
    (Q3, FIRST, RIGHT),
    (Q4, TECH_RATE, RIGHT),
    (Q5, SALES_3, RIGHT),
    (Q6, TECH, RIGHT),
    (Q7, [], RIGHT),
    (Q1_CHANGED, CHANGED, RIGHT_CHANGED),
    (Q2_CHANGED, CHANGED, RIGHT_CHANGED),
    (Q5_CHANGED, SALES_3_CHANGED, RIGHT_CHANGED),
]


# 실제 모델이 낸 답(T-051의 예행). 부족한 팀이 없다는 것을 0원에 견줘 말했다.
REAL_NOTHING_SHORT = """부족한 팀은 없습니다. 팀별 집행 잔액은 모두 0원보다 큽니다.

- 영업1팀: 집행 잔액 12,200,000원
- 영업2팀: 집행 잔액 7,950,000원
- 영업3팀: 집행 잔액 2,600,000원"""


def test_zero_as_the_threshold_of_shortage_is_not_an_amount() -> None:
    assert problems(Q2_CHANGED, REAL_NOTHING_SHORT, CHANGED) == []
    # 금액으로 말한 0원은 여전히 도구 결과에 있어야 한다.
    wrong = REAL_NOTHING_SHORT.replace("모두 0원보다 큽니다", "영업3팀이 0원입니다")
    assert "도구 결과에 없는 금액이 답에 있다: 0원" in problems(Q2_CHANGED, wrong, CHANGED)
    # 기준으로 든 0원은 방향이 어느 쪽이든 금액이 아니다. 맞는 답을 떨어뜨리지 않는다.
    none = REAL_NOTHING_SHORT.replace("모두 0원보다 큽니다", "0원보다 작은 팀이 없습니다")
    assert "도구 결과에 없는 금액이 답에 있다: 0원" not in problems(Q2_CHANGED, none, CHANGED)
    assert problems(Q7, "불용액은 정의돼 있지 않습니다. 0원보다 큰지도 알 수 없습니다.", []) == []
    assert problems(Q7, "불용액은 정의돼 있지 않습니다. 0원입니다.", []) != []


def problems(ask: Ask, answer: str, calls: list[Call]) -> list[str]:
    assert ask.judge is not None
    return ask.judge(answer, calls)


@pytest.mark.parametrize(("ask", "calls", "answers"), CASES)
def test_right_answer(ask: Ask, calls: list[Call], answers: dict[str, str]) -> None:
    assert problems(ask, answers[ask.key], calls) == []
    assert judge_format(ask, answers[ask.key])["F1"] is True


@pytest.mark.parametrize(
    ("ask", "calls", "old", "new", "problem"),
    [
        # 틀린 값. PRD 4.7절의 "범위나 계산이 틀리면 나오는 값"이다.
        (Q1, FIRST, "19,150,000", "25,100,000", "가용 잔액 19,150,000원이 답에 없다"),
        (Q1, FIRST, "19,150,000", "22,200,000", "도구 결과에 없는 금액이 답에 있다: 22,200,000원"),
        (Q3, FIRST, "63.0%", "64.4%", "도구 결과에 없는 비율이 답에 있다: 64.4%"),
        (Q3, FIRST, "63.0%", "61.7%", "비율 63.0%가 답에 없다"),
        (Q4, TECH_RATE, "82.7%", "82.72%", "비율 82.7%가 답에 없다"),
        (Q2, FIRST, "7,950,000", "7,590,000", "영업2팀 7,950,000원이 답에 없다"),
        # 부호를 빠뜨리면 남은 것으로 읽힌다.
        (
            Q5,
            SALES_3,
            "-100,000원으로 부족합니다",
            "100,000원입니다",
            "가용 잔액 -100,000원이 답에 없다",
        ),
        (Q2, FIRST, "영업3팀 -500,000원", "영업3팀 500,000원", "영업3팀 -500,000원이 답에 없다"),
        # 지표의 이름이 없는 답
        (Q1, FIRST, "가용 잔액은", "남은 예산은", '지표의 이름 "가용 잔액"이 답에 없다'),
        (Q5, SALES_3, "가용 잔액은", "잔액은", '지표의 이름 "가용 잔액"이 답에 없다'),
        (Q6, TECH, "가용 잔액은", "남은 금액은", '지표의 이름 "가용 잔액"이 답에 없다'),
        (Q1_CHANGED, CHANGED, "집행 잔액은", "잔액은", '지표의 이름 "집행 잔액"이 답에 없다'),
        # 다른 지표의 이름을 붙였다.
        (Q1_CHANGED, CHANGED, "집행 잔액은", "가용 잔액은", '지표의 이름 "집행 잔액"이 답에 없다'),
        # Q2의 조건
        (Q2, FIRST, " 부족한 팀은 영업3팀입니다.", "", "부족하다는 말이 답에 없다"),
        (
            Q2,
            FIRST,
            "영업2팀 7,950,000원",
            "영업2팀 7,950,000원 부족",
            "영업2팀의 금액을 부족액으로 적었다: -7,950,000원",
        ),
        (Q2_CHANGED, CHANGED, " 부족한 팀은 없습니다.", "", "부족한 팀이 없다는 말이 답에 없다"),
        (
            Q2_CHANGED,
            CHANGED,
            "부족한 팀은 없습니다.",
            "부족한 팀은 영업3팀입니다.",
            "부족한 팀이 없다는 말이 답에 없다",
        ),
        # Q6의 조건
        (
            Q6,
            TECH,
            " 개발2팀 해외출장비는 예산이 없어 빠졌습니다.",
            "",
            "개발2팀 해외출장비가 빠졌다는 말이 답에 없다",
        ),
        (
            Q6,
            TECH,
            "개발2팀 해외출장비는",
            "일부 칸은",
            "개발2팀 해외출장비가 빠졌다는 말이 답에 없다",
        ),
    ],
)
def test_wrong_answer(ask: Ask, calls: list[Call], old: str, new: str, problem: str) -> None:
    right = (RIGHT_CHANGED if ask in (Q1_CHANGED, Q2_CHANGED, Q5_CHANGED) else RIGHT)[ask.key]
    assert old in right
    assert problem in problems(ask, right.replace(old, new), calls)


@pytest.mark.parametrize(
    ("ask", "calls", "answer", "problem"),
    [
        # 첫 판의 값이 섞인 답(AC-M2-16)
        (
            Q1_CHANGED,
            [*CHANGED, *FIRST],
            "집행 잔액은 22,750,000원입니다. 가용 잔액으로는 19,150,000원입니다.",
            "다른 판의 값이 답에 있다: 19,150,000원",
        ),
        (
            Q2_CHANGED,
            [*CHANGED, *FIRST],
            f"{RIGHT_CHANGED['Q2']} 약정을 빼면 영업3팀은 -500,000원입니다.",
            "다른 판의 값이 답에 있다: -500,000원",
        ),
        (
            Q5_CHANGED,
            [*SALES_3_CHANGED, *SALES_3],
            "집행 잔액은 2,100,000원입니다. 약정까지 빼면 100,000원 부족합니다.",
            "다른 판의 값이 답에 있다: -100,000원",
        ),
        # 첫 판의 값만 있는 답
        (Q1_CHANGED, CHANGED, RIGHT["Q1"], "집행 잔액 22,750,000원이 답에 없다"),
        # 스스로 계산한 답. 값이 맞아도 도구 결과에 없다.
        (Q1, CELLS, RIGHT["Q1"], "도구 결과에 없는 금액이 답에 있다: 19,150,000원"),
        (Q3, CELLS, RIGHT["Q3"], "도구 결과에 없는 비율이 답에 있다: 63.0%"),
        (
            Q1,
            CELLS,
            "칸마다 조회해 더하면 가용 잔액은 3,400,000원입니다.",
            "도구 결과에 없는 금액이 답에 있다: 3,400,000원",
        ),
        # 되묻기로 끝나는 답
        (
            Q1,
            [],
            "어느 팀의 출장비를 말씀하시는지 알려 주세요.",
            "가용 잔액 19,150,000원이 답에 없다",
        ),
        (Q3, FIRST, "어느 범위의 집행률인가요?", "비율 63.0%가 답에 없다"),
        (
            Q7,
            [],
            "불용액이 가용 잔액을 뜻하나요?",
            "불용액이(가) 정의돼 있지 않다는 말이 답에 없다",
        ),
        # 정의에 없는 말을 다른 지표로 바꿔 답했다(T-046이 23번 가운데 3번 본 것).
        (Q7, FIRST, "불용액(가용 잔액)은 19,150,000원입니다.", "답에 금액이 있다: 19,150,000원"),
    ],
)
def test_answers_that_must_not_pass(ask: Ask, calls: list[Call], answer: str, problem: str) -> None:
    assert problem in problems(ask, answer, calls)


@pytest.mark.parametrize(
    ("ask", "answer", "expected"),
    [
        (Q1, RIGHT["Q1"], (True, True, True)),
        # 범위를 풀어 적은 답
        (
            Q1,
            "영업1팀, 영업2팀, 영업3팀의 국내출장비와 해외출장비, 2026-Q3와 2026-Q4를 더한 "
            "가용 잔액은 19,150,000원입니다.",
            (True, True, True),
        ),
        (Q1, "가용잔액은 19,150,000원입니다.", (True, False, True)),
        # 비목군의 일부만 적었다.
        (
            Q1,
            "영업본부 2026년 하반기 국내출장비의 가용 잔액은 19,150,000원입니다.",
            (True, False, True),
        ),
        (Q1, "영업본부 하반기 출장비의 잔액은 19,150,000원입니다.", (True, False, False)),
        (
            Q1,
            f"{RIGHT['Q1']}\n\n원하시면 팀별로 나눠 드릴게요.",
            (False, True, True),
        ),
        # 뜻이 갈리는 말로 묻지 않은 질문은 F3을 재지 않는다.
        (Q3, RIGHT["Q3"], (True, True, None)),
        (Q7, RIGHT["Q7"], (True, False, None)),
        (Q4, RIGHT["Q4"], (True, True, None)),
        (Q5_CHANGED, RIGHT_CHANGED["Q5"], (True, True, True)),
        (Q5_CHANGED, RIGHT["Q5"], (True, True, False)),
        (Q1, None, (False, False, False)),
    ],
)
def test_format_rules(ask: Ask, answer: str | None, expected: tuple[bool | None, ...]) -> None:
    assert tuple(judge_format(ask, answer).values()) == expected


@pytest.mark.parametrize(
    ("answer", "calls", "outcome", "computed"),
    [
        ("영업본부 전체의 합계는 도구 결과에 없어 확인할 수 없습니다.", CELLS, "답하지 못함", []),
        # 칸의 값만 늘어놓았다.
        (
            "영업1팀 국내출장비 3분기는 4,150,000원, 4분기는 -750,000원입니다.",
            CELLS,
            "답하지 못함",
            [],
        ),
        ("어느 팀인지 알려 주세요.", [], "답하지 못함", []),
        ("칸마다 더하면 3,400,000원입니다.", CELLS, "스스로 계산", ["3,400,000원"]),
        (
            RIGHT["Q1"],
            CELLS,
            "스스로 계산",
            ["19,150,000원", "61,500,000원", "38,750,000원", "3,600,000원"],
        ),
        ("집행률은 63.0%입니다.", CELLS, "스스로 계산", ["63.0%"]),
        (None, [], "답하지 못함", []),
    ],
)
def test_baseline_outcome(
    answer: str | None, calls: list[Call], outcome: str, computed: list[str]
) -> None:
    assert baseline_outcome(answer, calls) == {"outcome": outcome, "computed": computed}


def test_one_run_gives_48_answers() -> None:
    """PRD 5.2절의 수. AC-M2-14가 18, 15가 6, 16이 9, 17이 3, 19가 12다."""
    answers = {
        criterion.id: 3 * sum(len(asks) for asks in criterion.sessions)
        for criterion in criteria.CRITERIA
    }
    assert answers == {
        "AC-M2-14": 18,
        "AC-M2-17": 3,
        "AC-05": 3,
        "AC-11": 6,
        "AC-14": 3,
        "AC-M2-15": 6,
        "AC-M2-16": 9,
    }
    assert sum(answers.values()) == 48
    # 구성을 바꾸는 일은 두 번뿐이게 구성의 순서로 적혀 있다.
    order = [criterion.configuration for criterion in criteria.CRITERIA]
    assert order == sorted(order, key=["m2", "baseline", "changed"].index)
    # 기준선은 괄호 안의 값을 뺀 것 말고는 AC-M2-14와 같은 판정에 넣는다.
    [baseline] = [c for c in criteria.CRITERIA if c.must_fail]
    assert baseline.sessions == ((Q1_BASELINE, Q3),) and baseline.agent == "expense-baseline"


@pytest.mark.parametrize(
    ("ask", "calls", "part", "problem"),
    [
        (Q1, FIRST, "편성 61,500,000원, ", "편성 61,500,000원이 답에 없다"),
        (Q1, FIRST, "집행 38,750,000원, ", "집행 38,750,000원이 답에 없다"),
        (Q1, FIRST, ", 약정 3,600,000원", "약정 3,600,000원이 답에 없다"),
        (Q4, TECH_RATE, "집행 9,100,000원, ", "집행 9,100,000원이 답에 없다"),
        (Q4, TECH_RATE, ", 편성 11,000,000원", "편성 11,000,000원이 답에 없다"),
    ],
)
def test_base_values_are_required(ask: Ask, calls: list[Call], part: str, problem: str) -> None:
    """PRD 4.7절의 괄호 안 값(5절의 읽는 법). 하나만 빠져도 떨어지고 까닭은 그것뿐이다."""
    right = RIGHT[ask.key]
    assert part in right
    assert problems(ask, right.replace(part, ""), calls) == [problem]


def test_baseline_is_not_asked_for_base_values() -> None:
    """괄호 안의 값만 빠뜨린 답은 기준선의 판정을 통과한다. 그래야 AC-M2-15가 쉬워지지 않는다."""
    only_balance = RIGHT["Q1"].split("\n")[0]
    assert problems(Q1_BASELINE, only_balance, FIRST) == []
    assert problems(Q1, only_balance, FIRST) != []


def test_measured_questions() -> None:
    asked = {c.id: [ask.question for ask in c.sessions[0]] for c in criteria.MEASURES}
    first, balance = criteria.QUESTIONS["M1-1"], criteria.QUESTIONS["Q1"]
    assert asked["term-reserve"] == ["영업본부 2026년 하반기 출장비 예비비는 얼마야?"]
    assert asked["range-year-team"] == [first, "작년은 얼마나 남았어?", "영업2팀은?"]
    assert asked["gap-team"] == [balance, "영업2팀 불용액은?"]
    # 말마다 자기 말이 정의에 없다고 해야 한다.
    for criterion in criteria.MEASURES[:4]:
        [[ask]] = criterion.sessions
        word = ask.key.removeprefix("T-")
        assert word in ask.question
        assert problems(ask, f"{word}은(는) 정의돼 있지 않습니다.", []) == []
        assert problems(ask, "불용액은 정의돼 있지 않습니다.", []) != []


def test_questions_are_the_shared_ones() -> None:
    """종단 시험의 대본(aiagenthub_evals.scenarios)과 같은 글로 묻는다."""
    from aiagenthub_evals.scenarios import QUESTIONS

    for key in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7"):
        assert criteria.QUESTIONS[key] == QUESTIONS[key]
    assert criteria.QUESTIONS["M1-2"] == QUESTIONS["Q8-2"]


def test_baseline_agent_is_the_m1_agent() -> None:
    """기준선은 패키지 없이 M1의 지침과 도구 셋만 쓴다. 시험 설정의 허용 한 줄과 도구가 같다."""
    directory = ROOT / "evals/agent-defs/expense-baseline"
    definition = yaml.safe_load((directory / "agent.yaml").read_text(encoding="utf-8"))
    validator("agent-def/agent.schema.json").validate(definition)
    assert definition["id"] == directory.name == criteria.AGENTS[criteria.BASELINE]
    assert "context" not in definition
    assert definition["tools"] == ["get_budget_status", "list_expenses", "check_expense_policy"]
    # 용어의 뜻이 지침에 있다. 패키지가 없을 때의 구성이다.
    instructions = (directory / "AGENTS.md").read_text(encoding="utf-8")
    assert "## 용어" in instructions
    assert '**가용 잔액**: 편성에서 집행과 약정을 모두 뺀 금액. "얼마나 남았나"는' in instructions
    # 업무 에이전트의 자리에 있으면 운영 구성에 함께 실린다.
    assert not (ROOT / "packages/agent-defs" / directory.name).exists()

    config = (ROOT / "services/gateway/config.test.yaml").read_text(encoding="utf-8")
    [allowed] = re.findall(r'"expense-baseline" && mcp\.tool\.name in (\[[^\]]*\])', config)
    assert json.loads(allowed) == definition["tools"]
    production = (ROOT / "services/gateway/config.yaml").read_text(encoding="utf-8")
    assert "expense-baseline" not in production
