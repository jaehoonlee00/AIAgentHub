"""package.yaml을 읽는다. 제한은 contracts/context/README.md의 "파일"과 검사 규칙 1에 있다.

값은 글, 정수, 참거짓, 목록, 객체만 받는다. 날짜, 소수, 빈 값, 앵커와 별칭과 병합 키,
같은 키를 두 번 쓰는 것, 꼬리표를 붙여 다른 형을 만드는 것은 받지 않는다.
yaml.safe_load와 같은 안전한 로더(SafeLoader)로 마디까지만 만들고, 값은 여기서 짓는다.
PyYAML의 값 짓는 코드를 빌리지 않는다. 정수는 십진수만 받는다. 16진수, 8진수(017), 60진수(1:30),
밑줄(1_000)은 리뷰어가 본 글과 읽힌 값이 다르게 보이는 꼴이라 받지 않는다.
"""

import os
import re
import stat
import unicodedata
from pathlib import Path
from typing import Any

import yaml

MAX_BYTES = 256 * 1024
MAX_FLOW_DEPTH = 64

_STR = "tag:yaml.org,2002:str"
_INT = "tag:yaml.org,2002:int"
_BOOL = "tag:yaml.org,2002:bool"
_MAP = "tag:yaml.org,2002:map"
_SEQ = "tag:yaml.org,2002:seq"
_KINDS = {
    "tag:yaml.org,2002:float": "소수",
    "tag:yaml.org,2002:timestamp": "날짜",
    "tag:yaml.org,2002:null": "빈 값",
    "tag:yaml.org,2002:merge": "병합 키(<<)",
    "tag:yaml.org,2002:binary": "이진 값",
}
# 규칙 1의 "보이지 않는 글자". 목록의 원본은 contracts/context/README.md의 표이고, 줄의 순서도 같다.
# 범주는 이 파이썬의 unicodedata가 아는 유니코드 판으로 가린다.
_BAD_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"})
_SPACE = "\u0020"  # 범주 Zs 가운데 이것만 받는다
_BAD_RANGES = (
    # 한글 채움 글자
    (0x115F, 0x1160),
    (0x3164, 0x3164),
    (0xFFA0, 0xFFA0),
    # 변형 선택자
    (0xFE00, 0xFE0F),
    (0xE0100, 0xE01EF),
    (0x180B, 0x180D),
    (0x180F, 0x180F),
    # 그리지 않는 결합 글자
    (0x034F, 0x034F),
    (0x17B4, 0x17B5),
    # 빈 꼴로 그려지는 글자
    (0x2800, 0x2800),
    (0xFFFC, 0xFFFC),
    (0x16FE4, 0x16FE4),
    (0x1D159, 0x1D159),
    (0x13441, 0x13442),
)
_BAD_CODE_POINTS = frozenset(code for first, last in _BAD_RANGES for code in range(first, last + 1))
BAD_CHARACTERS_NOTE = "contracts/context/README.md의 검사 규칙 1"
_BOOLS = yaml.SafeLoader.bool_values
MAX_INT_DIGITS = 18
_DECIMAL = re.compile(r"-?(0|[1-9][0-9]*)", re.ASCII)


class PackageFileError(Exception):
    """파일을 값으로 읽지 못했다. problems는 (자리, 이유)의 목록이다."""

    def __init__(self, problems: list[tuple[str, str]]) -> None:
        super().__init__(f"{len(problems)}곳이 틀렸다")
        self.problems = problems


def _is_bad(ch: str) -> bool:
    if ch == _SPACE:
        return False
    category = unicodedata.category(ch)
    return category in _BAD_CATEGORIES or category == "Zs" or ord(ch) in _BAD_CODE_POINTS


def bad_characters(text: str) -> list[str]:
    """글에 든 "보이지 않는 글자"(검사 규칙 1의 표)의 이름(U+XXXX). 없으면 빈 목록."""
    return [f"U+{code:04X}" for code in sorted({ord(ch) for ch in text if _is_bad(ch)})]


def _join(where: str, key: str) -> str:
    return f"{where}.{key}" if where else key


def _line(node: yaml.Node) -> str:
    return f"{node.start_mark.line + 1}번째 줄"


class _Builder:
    def __init__(self) -> None:
        self.problems: list[tuple[str, str]] = []

    def text(self, where: str, value: str, what: str) -> None:
        bad = bad_characters(value)
        if bad:
            self.problems.append(
                (
                    where,
                    f"{what}에 보이지 않는 글자가 있다({BAD_CHARACTERS_NOTE}): {', '.join(bad)}",
                )
            )
        if not unicodedata.is_normalized("NFC", value):
            self.problems.append((where, f"{what}이 유니코드 NFC가 아니다"))

    def build(self, node: yaml.Node, where: str) -> Any:
        at = where or "맨 위"
        if isinstance(node, yaml.ScalarNode):
            if node.tag == _STR:
                self.text(at, node.value, "글")
                return node.value
            if node.tag == _INT:
                if not _DECIMAL.fullmatch(node.value):
                    reason = "정수는 십진수로만 적는다. 0x, 017, 1_000, 1:30, +5는 안 된다"
                    self.problems.append((at, f"{reason} ({_line(node)})"))
                    return None
                if len(node.value.lstrip("-")) > MAX_INT_DIGITS:
                    self.problems.append((at, f"정수는 {MAX_INT_DIGITS}자리까지다 ({_line(node)})"))
                    return None
                return int(node.value, 10)
            if node.tag == _BOOL:
                value = _BOOLS.get(node.value.lower())
                if value is None:
                    self.problems.append((at, f"참거짓으로 읽을 수 없다 ({_line(node)})"))
                return value
            kind = _KINDS.get(node.tag, "받지 않는 형")
            self.problems.append(
                (
                    at,
                    f"{kind}은(는) 쓸 수 없다. 글, 정수, 참거짓, 목록, 객체만 쓴다 ({_line(node)})",
                )
            )
            return None
        if isinstance(node, yaml.SequenceNode):
            if node.tag != _SEQ:
                self.problems.append((at, f"받지 않는 형의 목록이다 ({_line(node)})"))
                return None
            return [self.build(item, f"{where}[{i}]") for i, item in enumerate(node.value)]
        if isinstance(node, yaml.MappingNode):
            if node.tag != _MAP:
                self.problems.append((at, f"받지 않는 형의 객체다 ({_line(node)})"))
                return None
            result: dict[str, Any] = {}
            for key_node, value_node in node.value:
                if not isinstance(key_node, yaml.ScalarNode) or key_node.tag != _STR:
                    kind = _KINDS.get(key_node.tag, "글이 아닌 것")
                    self.problems.append((at, f"키로 {kind}을(를) 쓸 수 없다 ({_line(key_node)})"))
                    continue
                key = key_node.value
                # 키는 자리의 이름으로 쓰지 않는다. 틀린 키의 글을 출력에 싣지 않고 줄만 알린다.
                found = len(self.problems)
                self.text(f"{at}의 키 ({_line(key_node)})", key, "키")
                if len(self.problems) > found:
                    continue
                child = _join(where, key)
                if key in result:
                    self.problems.append((child, f"같은 키를 두 번 썼다 ({_line(key_node)})"))
                    continue
                result[key] = self.build(value_node, child)
            return result
        self.problems.append((at, "읽을 수 없는 마디다"))
        return None


def _too_deep(text: str) -> bool:
    """여는 괄호가 닫히지 않은 채 MAX_FLOW_DEPTH보다 깊이 쌓이는지 본다.

    PyYAML은 깊게 겹친 흐름 꼴([[[[...)을 읽는 데 깊이의 제곱만큼 걸린다. 256KB 안에서도
    몇 분이 걸려 검사와 서비스의 시작을 멈출 수 있어서, 읽기 전에 글자만 세어 막는다.
    글자만 세므로 따옴표와 주석 안의 닫지 않은 괄호도 센다. 그런 글이 MAX_FLOW_DEPTH겹을
    넘으면 맞는 파일도 거부된다(contracts/context/README.md의 "파일").
    """
    depth = 0
    for ch in text:
        if ch in "[{":
            depth += 1
            if depth > MAX_FLOW_DEPTH:
                return True
        elif ch in "]}" and depth:
            depth -= 1
    return False


def parse_text(text: str) -> Any:
    """YAML 글을 값으로 읽는다. 틀린 곳이 있으면 PackageFileError다."""
    if _too_deep(text):
        raise PackageFileError([("맨 위", f"괄호([, {{)가 {MAX_FLOW_DEPTH}겹보다 깊게 열려 있다")])
    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
                line = event.start_mark.line + 1
                raise PackageFileError(
                    [("맨 위", f"앵커와 별칭(&, *)은 쓸 수 없다 ({line}번째 줄)")]
                )
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" ({mark.line + 1}번째 줄)" if mark is not None else ""
        problem = getattr(exc, "problem", None) or "문법이 틀렸다"
        raise PackageFileError([("맨 위", f"YAML로 읽을 수 없다: {problem}{where}")]) from None
    except RecursionError:
        raise PackageFileError([("맨 위", "YAML이 너무 깊게 겹쳐 있다")]) from None
    if node is None:
        raise PackageFileError([("맨 위", "파일이 비어 있다")])
    builder = _Builder()
    try:
        value = builder.build(node, "")
    except RecursionError:
        raise PackageFileError([("맨 위", "YAML이 너무 깊게 겹쳐 있다")]) from None
    if builder.problems:
        raise PackageFileError(builder.problems)
    return value


def read_package_file(path: Path) -> Any:
    """package.yaml을 읽는다. 없으면 FileNotFoundError, 그 밖에 못 읽으면 PackageFileError다."""
    try:
        # 보통 파일만 읽는다. FIFO나 장치를 package.yaml로 두면 읽기가 끝나지 않는다.
        # 먼저 열고, 연 것을 본다. 보고 나서 열면 그 사이에 파일이 FIFO로 바뀔 수 있다.
        # O_NONBLOCK이 없으면 FIFO는 여는 데서 멈춘다. O_NOCTTY는 터미널 장치를 가리키는 링크를
        # 열 때 제어 터미널이 붙지 않게 한다. 심볼릭 링크는 따라간다.
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0)
        descriptor = os.open(path, flags)
        try:
            regular = stat.S_ISREG(os.fstat(descriptor).st_mode)
        except BaseException:
            os.close(descriptor)
            raise
        if not regular:
            os.close(descriptor)
            raise PackageFileError([("맨 위", "보통 파일이 아니다")])
        with os.fdopen(descriptor, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise PackageFileError(
            [("맨 위", f"읽을 수 없다: {exc.strerror or type(exc).__name__}")]
        ) from None
    if len(raw) > MAX_BYTES:
        raise PackageFileError([("맨 위", "파일이 256KB보다 크다")])
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise PackageFileError([("맨 위", "UTF-8이 아니다")]) from None
    return parse_text(text)
