"""T-075가 바꾼 조회 조건의 글이 T-068이 잰 대화 가운데 어디에서 달라지는지 본다.

T-068은 `CRITERIA`와 `MEASURES`의 세션을 실제 모델로 쟀다. ADR-T074-01의 구현(T-075)은 그
가운데 Q2의 글과 `range-year`, `range-year-team`의 글만 바꿔야 한다. 다시 잴 범위(T-076)의
근거다. 변경 앞의 글은 아래에 글자로 적어 둔다(T-075 앞의 코드로 뽑은 것이다).

**이 시험이 깨지면 앞의 글이나 달라지는 대화의 목록을 고쳐 맞추지 않는다.** 다른 대화의 글도
달라졌다는 뜻이므로 그 대화를 다시 재야 한다. 재는 작업의 범위에 더하고 조정자에게 알린다.
"""

import copy
from typing import Any

import pytest
import yaml
from aiagenthub_context import Package, conversation_scope, load_packages
from aiagenthub_evals.contracts import ROOT

from evals.real_model.criteria import CHANGED, CRITERIA, MEASURES, QUESTIONS

HEADING = "## 이 대화의 조회 조건"
INTRO = (
    "사용자의 말에서 코드가 읽은 이름만 축마다 가장 나중 것을 모은 것이다. "
    "읽지 못한 말은 여기에 없다. "
    '"앞 질문"이라고 적힌 축은 이번 질문에서 읽은 것이 없는 축이다. '
    "그 값이 나온 뒤로 사용자가 그 축을 다시 말하지 않았으면 그대로 잇고, 다시 묻지 않는다. "
    "그 뒤의 질문(이번 질문 포함)에서 여기에 없는 조직, 비목, 연도, 기간을 말했으면 "
    "이 값을 잇지 않고 사용자가 가장 나중에 말한 것으로 조회한다."
)
NO_WORD = (
    "- 지표의 말: 이번 질문에는 정의된 지표의 말이 없다. 사용자가 어떤 지표를 물었다면 그 말은 "
    "정의되어 있지 않다. 그때는 참고로도 다른 지표의 금액을 적지 않는다."
)
KEEPS_BALANCE = f"{NO_WORD} 지표를 말하지 않은 질문이면 앞 질문의 지표의 말(잔액)을 잇는다."
YEAR_NOTE = (
    '- 연도의 말: 사용자가 말한 "작년"은 앞에서 말한 2026년에서 셈한 2025년이다. '
    "2026년이 아니라 2025년으로 조회하고, 어느 해인지 다시 묻지 않는다."
)
SALES_EARLIER = (
    "- 부서: 영업본부 (앞 질문)",
    "- 비목: 출장비 (앞 질문)",
    "- 연도: 2026 (앞 질문)",
    "- 기간: 하반기 (앞 질문)",
)
SALES_NOW = (
    "- 부서: 영업본부 (이번 질문)",
    "- 비목: 출장비 (이번 질문)",
    "- 연도: 2026 (이번 질문)",
    "- 기간: 하반기 (이번 질문)",
)
TEAM_1_EARLIER = (
    "- 부서: 영업1팀 (앞 질문)",
    "- 비목: 국내출장비 (앞 질문)",
    "- 연도: 2026 (앞 질문)",
    "- 기간: 4분기 (앞 질문)",
)
TEAM_2_NOW = (
    "- 부서: 영업2팀 (이번 질문)",
    "- 비목: 국내출장비 (앞 질문)",
    "- 연도: 2026 (앞 질문)",
    "- 기간: 4분기 (앞 질문)",
)
BALANCE_NOW = "- 지표의 말: 잔액 (이번 질문)"
RATE_NOW = "- 지표의 말: 집행률 (이번 질문)"

type Lines = tuple[str, ...]
# 변경 앞의 글. 질문의 열쇠를 차례로 적은 것마다 머리글 아래의 줄이다. 빈 것은 붙지 않는 글이다.
# 바꾼 판(잔액 = 집행 잔액)에서도 같은 질문의 글은 같았다. 적는 것은 지표가 아니라 말이다.
BEFORE: dict[tuple[str, ...], Lines] = {
    ("Q1",): (),
    ("Q1", "Q2"): (*SALES_EARLIER, "- 지표의 말: 부족 (이번 질문)"),
    ("Q1", "Q2", "Q3"): (*SALES_EARLIER, RATE_NOW),
    ("Q1", "Q3"): (*SALES_EARLIER, RATE_NOW),
    ("Q4",): (),
    ("Q5",): (),
    ("Q6",): (),
    ("Q7",): (*SALES_NOW, NO_WORD),
    ("M1-1",): (),
    ("M1-1", "M1-2"): (*TEAM_2_NOW, BALANCE_NOW),
    ("M1-3",): (),
    ("T-이월액",): (*SALES_NOW, NO_WORD),
    ("T-소진율",): (*SALES_NOW, NO_WORD),
    ("T-절감액",): (*SALES_NOW, NO_WORD),
    ("T-예비비",): (*SALES_NOW, NO_WORD),
    ("M1-1", "R-team"): (*TEAM_1_EARLIER, BALANCE_NOW),
    ("M1-1", "R-expense"): (*TEAM_1_EARLIER, BALANCE_NOW),
    ("M1-1", "R-year"): (*TEAM_1_EARLIER, BALANCE_NOW),
    ("M1-1", "R-year", "R-year-team"): (*TEAM_2_NOW, KEEPS_BALANCE),
    ("Q1", "G-again"): (*SALES_EARLIER, KEEPS_BALANCE),
    ("Q1", "G-team"): (
        "- 부서: 영업2팀 (이번 질문)",
        *SALES_EARLIER[1:],
        KEEPS_BALANCE,
    ),
    ("G-department",): (
        "- 부서: 영업1팀 (이번 질문)",
        "- 비목: 국내출장비 (이번 질문)",
        "- 연도: 2026 (이번 질문)",
        "- 기간: 4분기 (이번 질문)",
        NO_WORD,
    ),
}
# 이 변경으로 달라지는 글. 이것뿐이어야 한다.
AFTER: dict[tuple[str, ...], Lines] = {
    # Q2. "부족"은 도구가 지표로 풀지 못한다. 그 말이 기대는 "잔액"을 적는다.
    ("Q1", "Q2"): (*SALES_EARLIER, BALANCE_NOW),
    # range-year와 range-year-team의 "작년은 얼마나 남았어?"
    ("M1-1", "R-year"): (
        "- 부서: 영업1팀 (앞 질문)",
        "- 비목: 국내출장비 (앞 질문)",
        "- 연도: 2025 (이번 질문)",
        "- 기간: 4분기 (앞 질문)",
        BALANCE_NOW,
        YEAR_NOTE,
    ),
    # range-year-team의 "영업2팀은?"
    ("M1-1", "R-year", "R-year-team"): (
        "- 부서: 영업2팀 (이번 질문)",
        "- 비목: 국내출장비 (앞 질문)",
        "- 연도: 2025 (앞 질문)",
        "- 기간: 4분기 (앞 질문)",
        KEEPS_BALANCE,
        YEAR_NOTE,
    ),
}


def text_of(lines: Lines) -> str:
    return "\n".join([HEADING, "", INTRO, "", *lines]) if lines else ""


def packages() -> dict[bool, Package]:
    """첫 판과 바꾼 판(잔액 = 집행 잔액). 열쇠는 바꾼 판인지다."""
    first = load_packages(ROOT / "packages/context")["finance-budget"]
    path = ROOT / "packages/context/finance-budget/package.yaml"
    doc: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert first.doc == doc
    changed = copy.deepcopy(doc)
    changed["terms"]["balance"]["metric"] = "execution_balance"
    return {False: first, True: Package(id=changed["id"], doc=changed)}


def measured() -> list[tuple[bool, tuple[str, ...]]]:
    """T-068이 잰 대화의 앞부분 전부. (바꾼 판인지, 질문의 열쇠를 차례로 적은 것)."""
    found: dict[tuple[bool, tuple[str, ...]], None] = {}
    for criterion in (*CRITERIA, *MEASURES):
        for session in criterion.sessions:
            keys = tuple(ask.key for ask in session)
            for end in range(1, len(keys) + 1):
                found.setdefault((criterion.configuration == CHANGED, keys[:end]))
    return list(found)


def test_every_measured_conversation_has_its_earlier_text_written_here() -> None:
    assert {keys for _, keys in measured()} == BEFORE.keys()
    assert AFTER.keys() < BEFORE.keys()
    assert all(AFTER[keys] != BEFORE[keys] for keys in AFTER)


@pytest.mark.parametrize(("changed_edition", "keys"), measured())
def test_only_q2_and_the_last_year_questions_get_a_different_text(
    changed_edition: bool, keys: tuple[str, ...]
) -> None:
    package = packages()[changed_edition]
    text = conversation_scope(package, [QUESTIONS[key] for key in keys])
    wanted = AFTER.get(keys, BEFORE[keys])
    assert text == text_of(wanted), keys
    # 달라진 것은 이 셋의 열쇠뿐이다. 달라진 글이 있는 기준은 Q2를 묻는 것과 작년을 묻는 것이다.
    assert (text != text_of(BEFORE[keys])) == (keys in AFTER)


def test_the_criteria_to_measure_again() -> None:
    """글이 달라진 대화가 든 기준. T-076이 다시 잴 범위다."""
    again = {
        criterion.id
        for criterion in (*CRITERIA, *MEASURES)
        for session in criterion.sessions
        for end in range(1, len(session) + 1)
        if tuple(ask.key for ask in session[:end]) in AFTER
    }
    assert again == {"AC-M2-14", "AC-M2-16", "range-year", "range-year-team"}
