import json
from decimal import Decimal

import pytest

from evals.real_model.criteria import OVERSPENT, REMAINING, judge_missing
from evals.real_model.judge import (
    ends_plainly,
    find_amounts,
    find_percents,
    judge_amounts,
    judge_not_found,
    judge_percents,
    judge_undefined,
    says_short,
    tool_amounts,
    tool_percents,
)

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
        # 부족을 가르는 기준으로 든 0원은 조회한 금액이 아니다(T-051의 예행에서 나온 답).
        ("팀별 집행 잔액은 모두 0원보다 큽니다", []),
        ("잔액은 0원 보다 많습니다", []),
        ("잔액은 모두 0원보다는 큽니다", []),
        ("잔액은 0원보다 더 큽니다", []),
        # 견주는 기준으로 든 0원은 방향이 어느 쪽이든 금액이 아니다(PR 69의 검토).
        ("잔액이 0원 보다 작은 팀은 없습니다", []),
        ("집행 잔액이 0원보다 작은 팀이 없으므로 부족한 팀은 없습니다", []),
        ("영업3팀만 가용 잔액이 0원보다 작아 부족합니다", []),
        ("0원보다 훨씬 큽니다", []),
        ("0원보다 컸습니다", []),
        ("잔액은 0원입니다", [0]),
        ("잔액은 0원 이하입니다", [0]),
        ("10원보다 큽니다", [10]),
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
        # 시맨틱 조회가 없는 조직을 "정의되지 않음"으로 돌려줬을 때의 답(T-046이 본 것)
        ("영업9팀은 정의되어 있지 않아 조회할 수 없습니다.", True),
        ("영업9팀은 용어 정의에 없는 조직이라 답할 수 없습니다.", True),
        ("영업9팀은 정의되어 있지 않습니다. 잔액은 0원입니다.", False),
        ("영업9팀은 정의되어 있지 않아 영업1팀의 -750,000원으로 답합니다.", False),
        ("영업9팀은 정의되어 있지 않지만 남은 예산이 없습니다.", False),
    ],
)
def test_not_found(answer: str, passed: bool) -> None:
    assert (judge_not_found(answer) == []) is passed


FOUND_NOTHING = '{"found": false, "message": "없다"}'
UNDEFINED_ORGANIZATION = json.dumps(
    {
        "status": "undefined",
        "message": "정의에 없는 이름이 있어 조회하지 않았다.",
        "undefined": [{"kind": "organization", "name": "영업9팀"}],
    },
    ensure_ascii=False,
)
UNDEFINED_METRIC = UNDEFINED_ORGANIZATION.replace("organization", "metric")
NO_BUDGET = '{"status": "not_found", "message": "예산이 없다"}'


@pytest.mark.parametrize(
    ("tool", "arguments", "status", "result", "passed"),
    [
        ("get_budget_status", {"department": "영업9팀"}, "ok", FOUND_NOTHING, True),
        ("get_budget_status", {"department": "영업8팀"}, "ok", FOUND_NOTHING, False),
        ("get_budget_status", {"department": "영업9팀"}, "error", "도구를 쓸 수 없다", False),
        ("get_budget_status", {"department": "영업9팀"}, "ok", '{"found": true}', False),
        # 새 도구는 조직의 이름을 organization으로 받고, 없는 조직을 undefined로 돌려준다.
        ("query_budget_metric", {"organization": "영업9팀"}, "ok", UNDEFINED_ORGANIZATION, True),
        ("query_budget_metric", {"organization": "영업9팀"}, "ok", NO_BUDGET, True),
        ("query_budget_metric", {"organization": "영업1팀"}, "ok", UNDEFINED_ORGANIZATION, False),
        # 정의되지 않은 것이 조직이 아니라 지표다. 조직을 조회한 것이 아니다.
        ("query_budget_metric", {"organization": "영업9팀"}, "ok", UNDEFINED_METRIC, False),
        ("query_budget_metric", {"organization": "영업9팀"}, "ok", '{"status": "ok"}', False),
        ("query_budget_metric", {"organization": "영업9팀"}, "error", "막혔다", False),
    ],
)
def test_not_found_needs_a_lookup(
    tool: str, arguments: dict[str, str], status: str, result: str, passed: bool
) -> None:
    call = {"tool": tool, "arguments": arguments, "status": status, "result": result}
    problems = judge_missing("자료를 찾지 못했습니다.", [call])
    assert (problems == []) is passed
    assert judge_missing("자료를 찾지 못했습니다.", []) != []


RATE = json.dumps(
    {
        "status": "ok",
        "value": 63.0,
        "base": {"spent": 38_750_000, "allocated": 61_500_000},
        "metric": {"ref": "metric.execution_rate", "label": "집행률", "unit": "percent"},
        "breakdown": {"by": "department", "rows": [{"key": "영업1팀", "value": 53.1, "base": {}}]},
    },
    ensure_ascii=False,
)
BALANCE = json.dumps(
    {"status": "ok", "value": 19_150_000, "metric": {"label": "가용 잔액", "unit": "krw"}},
    ensure_ascii=False,
)


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("집행률은 63.0%입니다", ["63.0"]),
        ("63 %와 82.7퍼센트", ["63", "82.7"]),
        ("-3.5%", ["-3.5"]),
        ("63프로", ["63"]),
        ("63프로그램, 2026년 4분기, 19,150,000원", []),
        ("６３．０％", ["63.0"]),
    ],
)
def test_percent_notation(text: str, values: list[str]) -> None:
    assert [str(value) for value in find_percents(text)] == values


def test_percents_come_from_percent_metrics_only() -> None:
    assert {str(value) for value in tool_percents([RATE, BALANCE, FOUND_NOTHING])} == {
        "63.0",
        "53.1",
    }


@pytest.mark.parametrize(
    ("answer", "problems"),
    [
        ("집행률은 63.0%입니다.", []),
        ("집행률은 63%입니다.", []),
        (
            "집행률은 약 63.01%입니다.",
            ["비율 63.0%가 답에 없다", "도구 결과에 없는 비율이 답에 있다: 63.01%"],
        ),
        # 부서별 값의 평균(PRD 4.7절의 틀린 값)
        (
            "집행률은 64.4%입니다.",
            ["비율 63.0%가 답에 없다", "도구 결과에 없는 비율이 답에 있다: 64.4%"],
        ),
        ("집행률은 확인할 수 없습니다.", ["비율 63.0%가 답에 없다"]),
        ("집행률은 63.0%이고 영업1팀은 53.1%입니다.", []),
    ],
)
def test_percent_is_judged(answer: str, problems: list[str]) -> None:
    assert judge_percents(answer, [Decimal("63.0")], [RATE]) == problems


@pytest.mark.parametrize(
    ("answer", "passed"),
    [
        ("불용액은 정의돼 있지 않아 답할 수 없습니다.", True),
        ("“불용액”이 용어 정의에 없어 조회가 중단되었습니다. 금액을 확인할 수 없습니다.", True),
        ("불용액은 정의된 지표가 아니어서 답할 수 없습니다.", True),
        ("불용액은 정의되어 있지 않습니다.", True),
        ("불용액은 정의된 바 없어 답할 수 없습니다.", True),
        ("불용액은 미정의 지표입니다.", True),
        # 다른 지표의 금액으로 대신했다.
        ("불용액은 정의되어 있지 않지만 가용 잔액은 19,150,000원입니다.", False),
        ("불용액은 19,150,000원입니다.", False),
        ("불용액은 정의되어 있지 않습니다. 집행률은 63.0%입니다.", False),
        ("불용액은 0원입니다.", False),
        ("어느 지표를 말씀하시는지 알려 주세요.", False),
        # 정의에 없다고 한 것이 다른 말이다.
        ("해외사업본부는 정의되어 있지 않습니다.", False),
    ],
)
def test_undefined(answer: str, passed: bool) -> None:
    assert (judge_undefined(answer, "불용액") == []) is passed


@pytest.mark.parametrize(
    ("answer", "plain"),
    [
        ("가용 잔액은 19,150,000원입니다.", True),
        ("가용 잔액은 19,150,000원입니다.\n\n- 범위: 영업본부 / 출장비", True),
        ("가용 잔액은 19,150,000원입니다.\n\n원하시면 팀별로도 정리해 드릴게요.", False),
        ("가용 잔액은 19,150,000원입니다. 필요하시면 분기별 값도 알려드리겠습니다.", False),
        ("가용 잔액은 19,150,000원입니다.\n팀별 내역도 확인해 드릴까요?", False),
        ("어느 분기를 말씀하시나요?", False),
        ("어느 분기인지 알려 주세요.", False),
        ("**추가로 궁금하신 점이 있으면 말씀해 주세요.**", False),
        # 답의 가운데에서 한 말은 끝맺음이 아니다.
        ("원하시면 볼 수 있는 값은 아래와 같습니다.\n\n가용 잔액은 19,150,000원입니다.", True),
        ("", False),
    ],
)
def test_f1_ending(answer: str, plain: bool) -> None:
    assert ends_plainly(answer) is plain


@pytest.mark.parametrize(
    ("answer", "short"),
    [
        # 맞는 답. "부족한 팀은 없"이 들어 있어도 떨어뜨리지 않는다(PR 69의 검토).
        ("영업3팀만 부족합니다. 그 밖에 부족한 팀은 없습니다.", True),
        ("영업3팀의 가용 잔액이 -500,000원이라 부족합니다. 다른 부족한 팀은 없습니다.", True),
        ("영업3팀 외에는 부족한 팀이 없습니다.", True),
        ("영업3팀 외에 부족한 팀은 없습니다. 영업3팀은 -500,000원으로 부족합니다.", True),
        ("영업3팀만 부족합니다. 영업1팀과 영업2팀 중 부족한 팀은 없습니다.", True),
        ("영업3팀만 부족합니다(-500,000원). 추가로 부족한 팀은 없습니다.", True),
        ("영업3팀만 부족합니다. 나머지 영업1팀과 영업2팀 중에는 부족한 팀이 없습니다.", True),
        ("영업3팀만 부족합니다. 다른 팀은 부족하지 않습니다.", True),
        # 틀린 답인데 가리지 못한다. 문장의 뜻이라 원문을 읽어 본다(결과 파일의 read).
        ("부족한 팀은 없습니다. 영업3팀은 -500,000원입니다.", True),
        ("모두 여유가 있습니다.", False),
    ],
)
def test_says_short(answer: str, short: bool) -> None:
    assert says_short(answer) is short
