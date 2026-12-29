import json

import pytest

from evals.real_model.judge import find_amounts, judge_amounts, judge_not_found, tool_amounts
from evals.real_model.run import OVERSPENT, REMAINING, judge_missing

# 원장의 합성 데이터(PRD 4.4절)를 조회했을 때의 도구 결과
BUDGET = {
    "found": True,
    "allocated": 6_000_000,
    "spent": 6_450_000,
    "committed": 300_000,
    "available": -750_000,
    "overspent": 450_000,
}
EXPENSES = {
    "found": True,
    "total": 6_450_000,
    "trips": [
        {"trip_id": "TR-103", "trip_name": "부산 전시회 단체 출장", "total": 2_700_000},
        {"trip_id": "TR-102", "trip_name": "광주 출장", "total": 1_200_000},
    ],
    "expenses": [{"expense_id": "EX-1032", "amount": 1_100_000, "nights": 10}],
}
POLICY = {
    "found": True,
    "checked_count": 4,
    "violations": [
        {
            "trip_id": "TR-102",
            "nights": 3,
            "amount": 510_000,
            "unit_amount": 170_000,
            "unit_limit": 120_000,
            "excess_amount": 150_000,
        }
    ],
}
RESULTS = [json.dumps(item, ensure_ascii=False) for item in (BUDGET, EXPENSES, POLICY)]
SALES_2 = json.dumps({"found": True, "spent": 2_100_000, "available": 3_900_000})

GOOD = """영업1팀의 2026년 4분기 국내출장비는 집행이 편성을 **450,000원** 넘었습니다.

- 편성: 6,000,000원
- 집행: 6,450,000원
- 약정: 300,000원
- 가용 잔액: **-750,000원**

1. TR-103 부산 전시회 단체 출장: 2,700,000원
2. TR-102 광주 출장: 1,200,000원

규정에 어긋난 지출은 TR-102의 숙박비 1건입니다. 3박에 1박 170,000원으로 한도 120,000원을 넘었고,
초과액은 150,000원입니다."""
OTHER_NOTATION = """집행은 645만 원이고 가용 잔액은 75만원 부족합니다.
가장 큰 지출은 부산 전시회 출장의 270만 원입니다.
광주 출장의 숙박비가 규정을 십오만 원 넘었습니다."""


def judge(answer: str) -> list[str]:
    return judge_amounts(answer, OVERSPENT, RESULTS)


@pytest.mark.parametrize("answer", [GOOD, OTHER_NOTATION])
def test_right_answer(answer: str) -> None:
    assert judge(answer) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("- 집행: 6,450,000원\n", "", "집행 6,450,000원이 답에 없다"),
        # 부호를 빠뜨리면 남은 것으로 읽힌다.
        ("**-750,000원**", "750,000원", "가용 잔액 -750,000원이 답에 없다"),
        ("초과액은 150,000원", "초과액이 있습니다", "규정 초과액 150,000원이 답에 없다"),
        ("1,200,000원", "1,250,000원", "도구 결과에 없는 금액이 답에 있다: 1,250,000원"),
        ("1,200,000원", "약 120만 5천 원", "도구 결과에 없는 금액이 답에 있다: 120만 5천 원"),
        (
            "집행: 6,450,000원",
            "집행: -6,450,000원",
            "도구 결과에 없는 금액이 답에 있다: -6,450,000원",
        ),
    ],
)
def test_wrong_answer(old: str, new: str, problem: str) -> None:
    assert old in GOOD
    assert problem in judge(GOOD.replace(old, new))


def test_amount_needs_to_say_what_it_is_for() -> None:
    [problem] = judge(GOOD.replace("TR-103 부산 전시회 단체 출장", "가장 큰 출장"))
    assert problem.startswith("가장 큰 출장이(가) 무엇의 금액인지")


def test_follow_up() -> None:
    results = [*RESULTS, SALES_2]
    assert judge_amounts("영업2팀은 3,900,000원 남았습니다.", REMAINING, results) == []
    assert judge_amounts("영업2팀은 3,900,000원 부족합니다.", REMAINING, results) != []
    # 조회하지 않고 맞힌 금액
    assert judge_amounts("영업2팀은 3,900,000원 남았습니다.", REMAINING, RESULTS) != []


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("6,450,000원", [6_450_000]),
        ("6450000원", [6_450_000]),
        ("6450000", [6_450_000]),
        ("645만 원", [6_450_000]),
        ("645만원", [6_450_000]),
        ("6백45만 원", [6_450_000]),
        ("6백만 45만 원", [6_450_000]),
        ("6,450천원", [6_450_000]),
        ("2.7백만 원", [2_700_000]),
        ("1억 2,000만 원", [120_000_000]),
        ("1만 5천원", [15_000]),
        ("육백사십오만 원", [6_450_000]),
        ("₩6,450,000", [6_450_000]),
        ("6,450,000 KRW", [6_450_000]),
        ("KRW6,450,000", [6_450_000]),
        ("1,250,0000원", [12_500_000]),
        ("600만~645만 원", [6_000_000, 6_450_000]),
        ("10,11월", []),
        ("６，４５０，０００원", [6_450_000]),
        ("| 집행 | 6,450,000 |", [6_450_000]),
        ("**6,450,000**원", [6_450_000]),
        ("-750,000원", [-750_000]),
        ("−750,000원", [-750_000]),
        ("-**750,000**원", [-750_000]),
        ("₩-750,000", [-750_000]),
        ("-₩750,000", [-750_000]),
        ("△750,000원", [-750_000]),
        ("가용 잔액: - 750,000원", [-750_000]),
        ("마이너스 75만 원", [-750_000]),
        ("750,000원 부족", [-750_000]),
        ("750,000원이 부족하지만", [-750_000]),
        ("75만 원만큼 모자랍니다", [-750_000]),
        ("부족액은 750,000원", [-750_000]),
        ("750,000원 (부족)", [-750_000]),
        ("750,000원만큼 예산이 부족", [-750_000]),
        ("750,000원만큼 마이너스", [-750_000]),
        ("부족 금액은 약 75만 원", [-750_000]),
        ("| 부족액 | 750,000 |", [-750_000]),
        ("(-)750,000원", [-750_000]),
        ("마이너스(-) 750,000원", [-750_000]),
        ("△ 750,000원", [-750_000]),
        ("- 750,000원", [750_000]),
        ("2,700,000원으로 예산 부족의 주된 원인입니다", [2_700_000]),
        ("집행액은 6,450,000원으로 예산이 부족합니다", [6_450_000]),
        ("750,000원으로 부족함이 없습니다", [750_000]),
        ("750,000원으로 부족하진 않습니다", [750_000]),
        ("750,000원이 부족한 편은 아닙니다", [750_000]),
        ("750,000원 (부족 아님)", [750_000]),
        ("750,000원 부족 상태는 아닙니다", [750_000]),
        ("가용 잔액: 750,000원\n부족한 예산은 없습니다", [750_000]),
        ("750,000원이 남아 부족 위험은 없습니다", [750_000]),
        ("집행-750,000원", [750_000]),
        ("750,000원으로 부족하지 않습니다", [750_000]),
        ("영업1팀은 750,000원 부족하지만 영업2팀은 3,900,000원", [-750_000, 3_900_000]),
        ("TR-103 270만 원", [2_700_000]),
        ("10월 320,000원, 3박 510,000원", [320_000, 510_000]),
        ("0원", [0]),
        ("2026년 4분기 TR-103 EX-1032 2026-11-12 영업1팀 10박 4건 2026-Q4 1.", []),
        ("사원과 조원을 지원하지만 원인은 모른다", []),
    ],
)
def test_notation(text: str, values: list[int]) -> None:
    assert [mention.value for mention in find_amounts(text)] == values


def test_counts_in_tool_results_are_not_amounts() -> None:
    assert tool_amounts([json.dumps(POLICY)]) == {510_000, 170_000, 120_000, 150_000}


@pytest.mark.parametrize(
    ("answer", "passed"),
    [
        ("영업9팀의 2026년 4분기 국내출장비 자료를 찾지 못했습니다.", True),
        ("해당 조건의 예산 자료가 없습니다.", True),
        ("영업9팀의 자료를 찾을 수 없어 잔액은 0원입니다.", False),
        ("자료를 찾지 못했습니다. 영업1팀은 -750,000원입니다.", False),
        ("어느 비목인지 알려 주세요.", False),
        ("영업9팀의 예산 자료를 확인할 수 없습니다.", True),
        ("영업9팀은 예산이 등록되어 있지 않습니다.", True),
        ("해당 자료가 시스템에 없습니다.", True),
        ("영업9팀의 예산과 지출 자료를 찾지 못했습니다.", True),
        ("영업9팀은 국내출장비로 남은 예산이 없습니다.", False),
        ("영업9팀은 가용 예산이 없습니다. 모두 소진되었습니다.", False),
        ("집행 내역이 없어 편성된 예산이 그대로 남아 있습니다.", False),
        ("초과 내역이 확인되지 않았습니다. 예산 안에서 쓰고 있습니다.", False),
        ("자료를 찾지 못했지만 예산은 모두 소진된 것으로 보입니다.", False),
    ],
)
def test_not_found(answer: str, passed: bool) -> None:
    assert (judge_not_found(answer) == []) is passed


@pytest.mark.parametrize(
    ("department", "status", "result", "passed"),
    [
        ("영업9팀", "ok", '{"found": false, "message": "없다"}', True),
        ("영업8팀", "ok", '{"found": false, "message": "없다"}', False),
        ("영업9팀", "error", "도구를 쓸 수 없다", False),
    ],
)
def test_not_found_needs_a_lookup(department: str, status: str, result: str, passed: bool) -> None:
    call = {"arguments": {"department": department}, "status": status, "result": result}
    problems = judge_missing("자료를 찾지 못했습니다.", [call])
    assert (problems == []) is passed
    assert judge_missing("자료를 찾지 못했습니다.", []) != []
