"""식의 해석기. 문법은 contracts/context/README.md의 "식"에 있다."""

from fractions import Fraction

import pytest
from aiagenthub_context import FormulaError, parse_formula
from aiagenthub_context.formula import round_half_away


def test_precedence_and_parentheses() -> None:
    values = {"a": 10, "b": 4, "c": 2}
    assert parse_formula("a - b - c").evaluate(values) == 4
    assert parse_formula("a - b * c").evaluate(values) == 2
    assert parse_formula("(a - b) * c").evaluate(values) == 12
    assert parse_formula("a / b / c").evaluate(values) == Fraction(5, 4)
    assert parse_formula("a/(b/c)").evaluate(values) == 5
    assert parse_formula("2 * a + 007").evaluate(values) == 27


def test_exact_fractions_not_floats() -> None:
    value = parse_formula("a / b").evaluate({"a": 1, "b": 3})
    assert value == Fraction(1, 3)
    assert value is not None and value * 3 == 1


def test_division_by_zero_has_no_value() -> None:
    assert parse_formula("a / b").evaluate({"a": 5, "b": 0}) is None
    assert parse_formula("a / (b - b)").evaluate({"a": 0, "b": 7}) is None


def test_names_and_render() -> None:
    parsed = parse_formula("(spent+committed) / allocated - spent")
    assert parsed.names() == ("spent", "committed", "allocated")
    labels = {"spent": "집행", "committed": "약정", "allocated": "편성"}
    assert parsed.render(labels) == "(집행 + 약정) / 편성 - 집행"


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "-a",  # 부호를 앞에 붙이는 것
        "a - -b",
        "+a",
        "max(a, b)",  # 함수
        "abs(a)",
        "a(b)",
        "a b",
        "2a",
        "a > b",  # 비교
        "a == b",
        "a ** b",
        "a // b",
        "a %  b",
        "a +",
        "(a",
        "a)",
        "()",
        "a.b",
        "A + b",  # 이름은 소문자
        "_a",
        "1.5 * a",  # 소수
        "1e3",
        "0x10",
        "a\t+ b",
        "a\n+ b",
        "a + 편성",
        "__import__('os').system('id')",
        "a; b",
        "select allocated from ledger.budgets",  # SQL처럼 보이는 글
        "a if b else c",
        "lambda: a",
        "1234567890123",  # 13자리
        "a" * 41,
        "a + " * 60 + "a",  # 200자를 넘는다
        "(" * 9 + "a" + ")" * 9,  # 괄호 9겹
    ],
)
def test_outside_the_grammar_is_rejected(text: str) -> None:
    with pytest.raises(FormulaError):
        parse_formula(text)


def test_limits_are_inclusive() -> None:
    assert parse_formula("123456789012").evaluate({}) == 123456789012
    assert parse_formula("(" * 8 + "a" + ")" * 8).evaluate({"a": 3}) == 3
    assert parse_formula("((a)) + ((a)) + ((a))").evaluate({"a": 1}) == 3  # 깊이는 겹친 수다


def test_base_values_must_be_integers() -> None:
    with pytest.raises(TypeError):
        parse_formula("a + 1").evaluate({"a": 1.5})  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError):
        parse_formula("a + 1").evaluate({"a": True})
    with pytest.raises(KeyError):
        parse_formula("a + 1").evaluate({})


@pytest.mark.parametrize(
    ("value", "decimals", "expected"),
    [
        (Fraction(5, 2), 0, 3),  # 5는 올린다
        (Fraction(-5, 2), 0, -3),  # 음수는 0에서 먼 쪽으로
        (Fraction(1, 2), 0, 1),
        (Fraction(-1, 2), 0, -1),
        (Fraction(49, 100), 0, 0),
        (Fraction(6305, 100), 1, 631),
        (Fraction(-6305, 100), 1, -631),
        (Fraction(6304999, 100000), 1, 630),
        (Fraction(1, 3), 2, 33),
        (Fraction(2, 3), 2, 67),
    ],
)
def test_rounding(value: Fraction, decimals: int, expected: int) -> None:
    assert round_half_away(value, decimals) == expected


def test_no_general_evaluator_in_the_library() -> None:
    """식에 eval, exec, compile, ast를 쓰지 않는다."""
    import ast
    from pathlib import Path

    import aiagenthub_context

    for path in Path(aiagenthub_context.__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in {"eval", "exec", "compile", "__import__"}, path
            if isinstance(node, ast.Import):
                assert all(alias.name != "ast" for alias in node.names), path
            if isinstance(node, ast.ImportFrom):
                assert node.module != "ast", path
