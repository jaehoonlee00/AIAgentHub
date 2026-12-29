"""AC-M2-12: 정의를 바꾸기 앞뒤의 트레이스는 판이 다르고, 판마다 그때의 내용을 되찾는다."""

import json
from hashlib import sha256

from aiagenthub_evals.fake_otlp import span_context


def balance_means_execution(package: dict) -> None:
    package["terms"]["balance"]["metric"] = "execution_balance"


def versions_in_trace(stack, session_id: str) -> set[str]:
    spans = stack.otlp.spans(session_id)
    kinds = {span["attributes"]["gen_ai.operation.name"] for span in spans}
    assert kinds == {"invoke_agent", "chat", "execute_tool"}
    contexts = [span_context(span) for span in spans]
    assert all(context is not None for context in contexts)
    return {context.version for context in contexts}


def meaning_of_balance(stack, version: str) -> str:
    """db/의 되찾는 명령으로 그 판의 내용을 받아 "잔액"이 가리키는 지표의 이름을 읽는다."""
    content = stack.recall_package(version)
    assert sha256(content.encode()).hexdigest() == version  # 판이 곧 내용의 해시다
    package = json.loads(content)
    return package["metrics"][package["terms"]["balance"]["metric"]]["label"]


def test_ac_m2_12_each_trace_points_at_its_own_version(stack, ask) -> None:
    before = ask("Q1")
    [first] = versions_in_trace(stack, before.session_id)
    assert first == stack.package_version()

    second = stack.edit_package(balance_means_execution)
    after = ask("Q1")
    assert versions_in_trace(stack, after.session_id) == {second}
    assert first != second

    # 판마다 그 판의 내용을 되찾는다. "잔액"은 각각 가용 잔액과 집행 잔액이다.
    assert meaning_of_balance(stack, first) == "가용 잔액"
    assert meaning_of_balance(stack, second) == "집행 잔액"
    # 되찾은 내용이 그 세션의 도구가 실제로 쓴 뜻과 같다.
    assert before.results[0]["metric"]["label"] == "가용 잔액"
    assert after.results[0]["metric"]["label"] == "집행 잔액"
    assert (before.results[0]["value"], after.results[0]["value"]) == (19_150_000, 22_750_000)

    # 정의를 바꾼 뒤에도 앞 세션의 트레이스는 앞의 판을 가리킨다.
    assert versions_in_trace(stack, before.session_id) == {first}
    # 없는 판은 되찾아지지 않는다. 아무 판에나 답하는 명령이 아니다.
    missing = "0" * 64
    try:
        stack.recall_package(missing)
    except RuntimeError:
        pass
    else:
        raise AssertionError("없는 판을 되찾았다")
