"""파생 지표의 식. 문법은 contracts/context/README.md의 "식"에 있다.

    식   = 항 { ("+" | "-") 항 }
    항   = 인자 { ("*" | "/") 인자 }
    인자 = 이름 | 정수 | "(" 식 ")"

이 문법만 읽는 해석기다. eval이나 ast 같은 범용 실행기를 쓰지 않는다.
계산은 분수로 정확하게 한다.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

MAX_LENGTH = 200
MAX_INT_DIGITS = 12
MAX_DEPTH = 8

_NAME_START = "abcdefghijklmnopqrstuvwxyz"
_DIGITS = "0123456789"
_NAME_REST = _NAME_START + _DIGITS + "_"
_MAX_NAME = 40


class FormulaError(ValueError):
    """식이 문법 밖이다. 글은 사람이 읽는 이유다."""


@dataclass(frozen=True)
class Name:
    key: str


@dataclass(frozen=True)
class Int:
    value: int


@dataclass(frozen=True)
class BinOp:
    op: str
    left: "Node"
    right: "Node"


type Node = Name | Int | BinOp


@dataclass(frozen=True)
class Formula:
    """읽은 식. tokens는 모델에게 줄 글을 만들 때 쓴다."""

    root: Node
    tokens: tuple[str, ...]

    def names(self) -> tuple[str, ...]:
        """식에 나온 이름. 처음 나온 순서이고 겹치지 않는다."""
        seen: dict[str, None] = {}
        for token in self.tokens:
            if token[0] in _NAME_START:
                seen.setdefault(token)
        return tuple(seen)

    def evaluate(self, values: Mapping[str, int]) -> Fraction | None:
        """식의 값. 0으로 나누게 되면 None이다(값이 없다. 0이 아니다)."""
        try:
            return _evaluate(self.root, values)
        except ZeroDivisionError:
            return None

    def render(self, labels: Mapping[str, str]) -> str:
        """이름을 labels의 글로 바꿔 쓴 식. 예: 편성 - 집행 - 약정"""
        out: list[str] = []
        for token in self.tokens:
            if token in "+-*/":
                out.append(f" {token} ")
            elif token[0] in _NAME_START:
                out.append(labels[token])
            else:
                out.append(token)
        return "".join(out)


def _tokenize(text: str) -> tuple[str, ...]:
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == " ":
            i += 1
        elif ch in "+-*/()":
            tokens.append(ch)
            i += 1
        elif ch in _DIGITS:
            j = i
            while j < n and text[j] in _DIGITS:
                j += 1
            if j < n and text[j] in _NAME_REST:
                raise FormulaError(f"{i + 1}번째 글자: 수에 글자가 붙어 있다")
            if j - i > MAX_INT_DIGITS:
                raise FormulaError(f"{i + 1}번째 글자: 정수는 {MAX_INT_DIGITS}자리까지다")
            tokens.append(text[i:j])
            i = j
        elif ch in _NAME_START:
            j = i
            while j < n and text[j] in _NAME_REST:
                j += 1
            if j - i > _MAX_NAME:
                raise FormulaError(f"{i + 1}번째 글자: 이름이 너무 길다")
            tokens.append(text[i:j])
            i = j
        else:
            raise FormulaError(f"{i + 1}번째 글자: 쓸 수 없는 글자다")
    return tuple(tokens)


class _Parser:
    def __init__(self, tokens: tuple[str, ...]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.depth = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def expression(self) -> Node:
        node = self.term()
        while (op := self.peek()) in ("+", "-"):
            assert op is not None
            self.pos += 1
            node = BinOp(op, node, self.term())
        return node

    def term(self) -> Node:
        node = self.factor()
        while (op := self.peek()) in ("*", "/"):
            assert op is not None
            self.pos += 1
            node = BinOp(op, node, self.factor())
        return node

    def factor(self) -> Node:
        token = self.peek()
        if token is None:
            raise FormulaError("식이 중간에 끝났다")
        self.pos += 1
        if token == "(":
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise FormulaError(f"괄호는 {MAX_DEPTH}겹까지다")
            node = self.expression()
            if self.peek() != ")":
                raise FormulaError("닫는 괄호가 없다")
            self.pos += 1
            self.depth -= 1
            return node
        if token[0] in _DIGITS:
            return Int(int(token, 10))
        if token[0] in _NAME_START:
            return Name(token)
        if token in "+-":
            raise FormulaError(f"'{token}'의 자리가 아니다. 부호를 앞에 붙일 수 없다")
        raise FormulaError(f"'{token}'의 자리가 아니다")


def parse(text: str) -> Formula:
    """식을 읽는다. 문법 밖이면 FormulaError다. 이름이 기초 지표인지는 보지 않는다."""
    if not isinstance(text, str):
        raise FormulaError("식이 글이 아니다")
    if not text or len(text) > MAX_LENGTH:
        raise FormulaError(f"식은 1자 이상 {MAX_LENGTH}자 이하다")
    tokens = _tokenize(text)
    if not tokens:
        raise FormulaError("식이 비어 있다")
    parser = _Parser(tokens)
    root = parser.expression()
    rest = parser.peek()
    if rest is not None:
        if rest[0] in _NAME_REST or rest == "(":
            raise FormulaError(f"'{rest}'의 앞에 연산자가 없다. 함수 호출은 쓸 수 없다")
        raise FormulaError(f"'{rest}'의 자리가 아니다")
    return Formula(root=root, tokens=tokens)


def _evaluate(node: Node, values: Mapping[str, int]) -> Fraction:
    if isinstance(node, Int):
        return Fraction(node.value)
    if isinstance(node, Name):
        value = values[node.key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"기초 값이 정수가 아니다: {node.key}")
        return Fraction(value)
    left = _evaluate(node.left, values)
    right = _evaluate(node.right, values)
    if node.op == "+":
        return left + right
    if node.op == "-":
        return left - right
    if node.op == "*":
        return left * right
    return left / right


def round_half_away(value: Fraction, decimals: int) -> int:
    """value를 소수 decimals 자리까지 반올림해 10^decimals를 곱한 정수. 5는 0에서 먼 쪽으로."""
    scaled = value * (10**decimals)
    magnitude = (abs(scaled) + Fraction(1, 2)).__floor__()
    return -magnitude if scaled < 0 else magnitude
