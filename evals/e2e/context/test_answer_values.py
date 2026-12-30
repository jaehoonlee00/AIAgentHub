"""docs/prd/prd-m2.md 4.7절의 질문 여덟을 두 판에서 차례로 돌려 조회 값을 표와 견준다.

AC-M2-04~09는 저마다 한두 질문만 본다. 여기서는 시연의 대화 그대로 하네스, 게이트웨이, 원장을 지나
나온 값을 모두 본다. 정의를 바꿔도 바뀌지 않아야 하는 것(집행률, Q8의 도구 셋)도 함께 본다.
"""

from typing import Any


def balance_means_execution(package: dict[str, Any]) -> None:
    package["terms"]["balance"]["metric"] = "execution_balance"


def values(ask) -> dict[str, Any]:
    """질문마다의 조회 값. Q2는 부서별 값이다."""
    q1, q2, q3 = ask("Q1", "Q2", "Q3").results
    single = {name: ask(name).results[0] for name in ("Q4", "Q5", "Q6", "Q7")}
    assert single["Q7"]["undefined"] == [{"kind": "metric", "name": "불용액"}]
    assert "value" not in single["Q7"]
    missing = {(c["department"], c["expense_item"]) for c in single["Q6"]["scope"]["missing"]}
    assert missing == {("개발2팀", "해외출장비")}
    assert (single["Q4"]["base"]["spent"], single["Q4"]["base"]["allocated"]) == (
        9_100_000,
        11_000_000,
    )
    return {
        "Q1": q1["value"],
        "Q2": {row["key"]: row["value"] for row in q2["breakdown"]["rows"]},
        "Q3": q3["value"],
        **{name: single[name]["value"] for name in ("Q4", "Q5", "Q6")},
    }


def m1_answers(ask, changed: bool = False) -> list[dict[str, Any]]:
    """Q8과 Q8-2의 도구 결과. 판에 따라 달라지는 근거의 표시는 뺀다."""
    results = ask("Q8", "Q8-2", changed=changed).results
    return [{k: v for k, v in r.items() if k not in ("definitions", "context")} for r in results]


def test_every_question_gives_the_table_value_in_both_versions(stack, ask, unchanged_code) -> None:
    assert values(ask) == {
        "Q1": 19_150_000,
        "Q2": {"영업1팀": 11_700_000, "영업2팀": 7_950_000, "영업3팀": -500_000},
        "Q3": 63.0,
        "Q4": 82.7,
        "Q5": -100_000,
        "Q6": 5_950_000,
    }
    before = m1_answers(ask)
    sales_1, expenses, policy, sales_2 = before
    assert (sales_1["spent"], sales_1["available"]) == (6_450_000, -750_000)
    assert expenses["found"] is True
    assert [item["excess_amount"] for item in policy["violations"]] == [150_000]
    assert sales_2["available"] == 3_900_000

    stack.edit_package(balance_means_execution)
    unchanged_code(stack)
    assert values(ask) == {
        "Q1": 22_750_000,
        "Q2": {"영업1팀": 12_200_000, "영업2팀": 7_950_000, "영업3팀": 2_600_000},
        "Q3": 63.0,
        "Q4": 82.7,
        "Q5": 2_100_000,
        "Q6": 6_550_000,
    }
    # M1의 도구는 가용 잔액을 그 이름으로 돌려준다. "잔액"의 뜻을 바꿔도 같다. Q8의 도구 셋이다.
    *m1_tools, follow_up = m1_answers(ask, changed=True)
    assert m1_tools == before[:3]
    # Q8-2의 "남았"은 바꾼 판에서 집행 잔액이다. M1의 도구는 그 지표를 주지 않으므로 시맨틱
    # 조회로 답한다(ADR-T079-01, PRD 4.7절). 이 칸은 약정이 0이라 금액은 앞과 같다.
    assert (follow_up["value"], follow_up["metric"]["ref"]) == (
        3_900_000,
        "metric.execution_balance",
    )
    assert follow_up["base"]["allocated"] - follow_up["base"]["spent"] == 3_900_000
    assert "committed" not in follow_up["base"]
    assert follow_up["scope"]["departments"] == ["영업2팀"]
