"""AC-M2-07: "잔액"이 가리키는 지표를 바꾸면 같은 입력의 조회 값과 모델이 받는 뜻이 바뀐다."""

from aiagenthub_evals.prompts import Injected, injected


def given(request: dict) -> Injected:
    found = injected(request)
    assert found is not None, "정의가 붙지 않은 요청이다"
    return found


def balance_means_execution(package: dict) -> None:
    package["terms"]["balance"]["metric"] = "execution_balance"


def meaning_of_balance(asked) -> set[str]:
    """Q1에서 모델이 받은 요청마다의 "잔액"의 뜻풀이"""
    assert len(asked.requests) == 2
    return {given(request).texts["term.balance"] for request in asked.requests}


def test_ac_m2_07_balance_follows_the_term(stack, ask, lookup, unchanged_code) -> None:
    first = stack.package_version()
    before = lookup("잔액")
    assert (before["status"], before["value"]) == ("ok", 19_150_000)
    assert before["metric"] == {
        "ref": "metric.available_balance",
        "label": "가용 잔액",
        "unit": "krw",
        "via": "term.balance",
    }
    [told_before] = meaning_of_balance(ask("Q1"))
    assert "가리키는 지표: 가용 잔액" in told_before

    second = stack.edit_package(balance_means_execution)
    assert second != first
    unchanged_code(stack)

    after = lookup("잔액")
    assert (after["status"], after["value"]) == ("ok", 22_750_000)
    assert after["metric"] == {
        "ref": "metric.execution_balance",
        "label": "집행 잔액",
        "unit": "krw",
        "via": "term.balance",
    }
    assert after["context"]["version"] == second != before["context"]["version"]
    # 범위와 기초 값은 그대로다. 바뀐 것은 식이다.
    assert after["scope"] == before["scope"]
    assert (after["base"]["allocated"], after["base"]["spent"]) == (61_500_000, 38_750_000)
    assert before["value"] - after["value"] == -before["base"]["committed"] == -3_600_000

    asked = ask("Q1")
    [told_after] = meaning_of_balance(asked)
    assert "가리키는 지표: 집행 잔액" in told_after and "가용 잔액" not in told_after
    for request in asked.requests:
        found = given(request)
        assert found.version == second
        # 말이 기대는 지표도 따라 바뀌어 간다.
        assert "metric.execution_balance" in found.ids
    # 같은 질문, 같은 대본의 조회가 새 뜻으로 풀린다.
    [result] = asked.results
    assert (result["value"], result["metric"]["ref"]) == (22_750_000, "metric.execution_balance")
