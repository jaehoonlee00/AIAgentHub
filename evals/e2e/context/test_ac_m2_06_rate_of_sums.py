"""AC-M2-06: 집행률은 범위의 합에서 계산한 값이고 부서별 값의 평균이 아니다."""

import json

# 4.7절의 틀린 집행률. 범위를 잘못 잡은 넷과 부서별 값의 평균이다.
WRONG_RATES = (61.7, 62.8, 69.0, 52.3, 64.4)


def rate_of_sums(result: dict) -> float:
    return round(result["base"]["spent"] / result["base"]["allocated"] * 100, 1)


def test_ac_m2_06_rate_is_computed_from_the_sums(lookup) -> None:
    sales = lookup("집행률", group_by="department")
    assert (sales["status"], sales["value"], sales["metric"]["unit"]) == ("ok", 63.0, "percent")
    assert (sales["base"]["spent"], sales["base"]["allocated"]) == (38_750_000, 61_500_000)
    assert sales["value"] == rate_of_sums(sales)

    # 부서별 값의 평균은 64.4다. 이 자료에서 두 계산이 실제로 갈린다.
    rows = [row["value"] for row in sales["breakdown"]["rows"]]
    assert len(rows) == 3
    assert round(sum(rows) / len(rows), 1) == 64.4 != sales["value"]
    assert [row["value"] for row in sales["breakdown"]["rows"]] == [
        round(row["base"]["spent"] / row["base"]["allocated"] * 100, 1)
        for row in sales["breakdown"]["rows"]
    ]

    # 나눠 보지 않아도 같은 값이다.
    whole = lookup("집행률")
    assert whole["value"] == 63.0 and "breakdown" not in whole
    for wrong in WRONG_RATES:
        assert wrong != whole["value"] and str(wrong) not in json.dumps(whole)

    tech = lookup("집행률", "기술본부", "교육훈련비", "Q4")
    assert (tech["status"], tech["value"]) == ("ok", 82.7)
    assert (tech["base"]["spent"], tech["base"]["allocated"]) == (9_100_000, 11_000_000)
    assert tech["value"] == rate_of_sums(tech)
    assert tech["scope"]["departments"] == ["개발1팀", "개발2팀"]
    assert tech["scope"]["quarters"] == ["2026-Q4"]
