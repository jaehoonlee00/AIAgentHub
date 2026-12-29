"""AC-M2-05: 시맨틱 조회 한 번에 합계, 기초 값, 부서별 값, 풀린 범위, 쓰인 정의가 온다."""

import json

from aiagenthub_evals.audit import expected_received
from aiagenthub_evals.scenarios import QUERY

# 4.7절의 "범위나 계산이 틀리면 나오는 값". 본부, 비목군, 반기를 무시한 것과 4분기만.
WRONG_BALANCES = (25_100_000, 22_200_000, 21_550_000, 11_850_000)


def test_ac_m2_05_one_call_answers_the_whole_scope(stack, lookup) -> None:
    result = lookup("가용 잔액", group_by="department")

    assert (result["status"], result["value"]) == ("ok", 19_150_000)
    assert result["metric"] == {
        "ref": "metric.available_balance",
        "label": "가용 잔액",
        "unit": "krw",
    }
    assert result["base"] == {
        "allocated": 61_500_000,
        "spent": 38_750_000,
        "committed": 3_600_000,
    }
    rows = result["breakdown"]["rows"]
    assert result["breakdown"]["by"] == "department"
    assert [(row["key"], row["value"]) for row in rows] == [
        ("영업1팀", 11_700_000),
        ("영업2팀", 7_950_000),
        ("영업3팀", -500_000),
    ]
    # 부서별 값이 합계와 맞물린다.
    for name in ("allocated", "spent", "committed"):
        assert sum(row["base"][name] for row in rows) == result["base"][name]
    assert sum(row["value"] for row in rows) == result["value"]

    assert result["scope"] == {
        "departments": ["영업1팀", "영업2팀", "영업3팀"],
        "expense_items": ["국내출장비", "해외출장비"],
        "quarters": ["2026-Q3", "2026-Q4"],
        "missing": [],
    }
    assert result["context"] == {"package": "finance-budget", "version": stack.package_version()}
    used = [ref.partition("@")[0] for ref in result["definitions"]]
    assert used == [
        "metric.available_balance",
        "metric.allocated",
        "metric.spent",
        "metric.committed",
        "group.sales_division",
        "group.travel",
        "period.second_half",
    ]
    assert all(len(ref.partition("@")[2]) == 12 for ref in result["definitions"])

    # MCP 서버가 받은 호출은 1건이다.
    records = stack.audit(at_least=1)
    assert [(record.tool, record.outcome) for record in records] == [(QUERY, "success")]
    assert stack.tool_calls() == expected_received(records, []) == {QUERY: 1}

    # 4.7절의 틀린 값은 어디에도 없다.
    text = json.dumps(result)
    for wrong in WRONG_BALANCES:
        assert str(wrong) not in text
