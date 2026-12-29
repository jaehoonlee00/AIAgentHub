"""AC-M2-02: 패키지의 뜻풀이에 넣은 문구가 코드와 지침을 고치지 않고 모델에게 간다."""

import yaml
from aiagenthub_evals.prompts import PACKAGE_LINE, Injected, injected, system_text


def attached(request: dict) -> str:
    """하네스가 지침 뒤에 붙인 글. 계약이 정한 판의 줄부터 본다. 제목은 하네스가 정한다."""
    text = system_text(request)
    head = PACKAGE_LINE.search(text)
    assert head is not None, "정의가 붙지 않은 요청이다"
    return text[head.start() :]


def given(request: dict) -> Injected:
    found = injected(request)
    assert found is not None, "정의가 붙지 않은 요청이다"
    return found


MARK = "표식-ac-m2-02-4c1e"


def add_mark(package: dict) -> None:
    package["metrics"]["available_balance"]["description"] += f" {MARK}"


def test_ac_m2_02_marker_in_the_package_reaches_the_model(stack, ask, unchanged_code) -> None:
    before = ask("Q1")
    assert before.requests
    for request in before.requests:
        assert MARK not in str(request["body"])

    version = stack.edit_package(add_mark)
    unchanged_code(stack)
    after = ask("Q1")
    assert len(after.requests) == len(before.requests) == 2
    for request in after.requests:
        found = given(request)
        assert found.version == version
        assert MARK in found.texts["metric.available_balance"]
        # 문구는 붙인 정의에만 있다. 지침의 글과 대화의 메시지에는 없다.
        text = system_text(request)
        assert text.count(MARK) == 1 and MARK in attached(request)
        others = [m for m in request["body"]["messages"] if m["role"] != "system"]
        assert MARK not in str(others)


def test_ac_m2_02_instructions_hold_no_definitions(stack, ask) -> None:
    """지침 파일에는 예산 용어의 뜻풀이가 없고, 모델이 받은 지침은 그 파일 그대로다."""
    instructions = (stack.agent_def("expense-agent") / "AGENTS.md").read_text(encoding="utf-8")
    package = yaml.safe_load(stack.package_file().read_text(encoding="utf-8"))
    kinds = ("groups", "periods", "metrics", "terms", "concepts")
    described = [
        item["description"]
        for kind in kinds
        for item in package[kind].values()
        if "description" in item
    ]
    assert len(described) >= 12
    for description in described:
        assert description not in instructions
    formulas = [m["formula"] for m in package["metrics"].values() if "formula" in m]
    assert len(formulas) == 4
    for formula in formulas:
        assert formula not in instructions
    assert not PACKAGE_LINE.search(instructions)

    for request in ask("Q1").requests:
        text = system_text(request)
        assert text.startswith(instructions.rstrip("\n"))
        # 뜻풀이는 지침 뒤에 붙은 글에 있다.
        description = package["metrics"]["available_balance"]["description"]
        assert description in attached(request)
