"""package.yaml을 읽는다. 제한은 contracts/context/README.md의 "파일"과 검사 규칙 1에 있다.

값은 글, 정수, 참거짓, 목록, 객체만 받는다. 날짜, 소수, 빈 값, 앵커와 별칭과 병합 키,
같은 키를 두 번 쓰는 것, 꼬리표를 붙여 다른 형을 만드는 것은 받지 않는다.
yaml.safe_load와 같은 안전한 로더(SafeLoader)로 마디까지만 만들고, 값은 여기서 짓는다.
PyYAML의 값 짓는 코드를 빌리지 않는다. 정수는 십진수만 받는다. 16진수, 8진수(017), 60진수(1:30),
밑줄(1_000)은 리뷰어가 본 글과 읽힌 값이 다르게 보이는 꼴이라 받지 않는다.
"""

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
# 규칙 1의 네 범주에, UTF-8로 쓸 수 없어 표준 꼴을 만들지 못하는 홀로 선 대리 문자(Cs)를 더한다.
_BAD_CATEGORIES = {"Cc", "Cf", "Zl", "Zp", "Cs"}
_BOOLS = yaml.SafeLoader.bool_values
MAX_INT_DIGITS = 18
_DECIMAL = re.compile(r"-?(0|[1-9][0-9]*)", re.ASCII)


class PackageFileError(Exception):
    """파일을 값으로 읽지 못했다. problems는 (자리, 이유)의 목록이다."""

    def __init__(self, problems: list[tuple[str, str]]) -> None:
        super().__init__(f"{len(problems)}곳이 틀렸다")
        self.problems = problems


def bad_characters(text: str) -> list[str]:
    """글에 든 제어·서식·줄 나눔 글자와 대리 문자의 이름(U+XXXX). 없으면 빈 목록."""
    return sorted(
        {f"U+{ord(ch):04X}" for ch in text if unicodedata.category(ch) in _BAD_CATEGORIES}
    )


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
                    f"{what}에 쓸 수 없는 글자가 있다(제어, 서식, 줄 나눔, 대리): {', '.join(bad)}",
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
                    self.problems.append(
                        (
                            at,
                            f"정수는 십진수로만 적는다(0x, 017, 1_000, 1:30은 안 된다. {_line(node)})",
                        )
                    )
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
                if bad_characters(key) or not unicodedata.is_normalized("NFC", key):
                    self.problems.append(
                        (at, f"키에 보이지 않는 글자가 있거나 NFC가 아니다 ({_line(key_node)})")
                    )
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
    따옴표 안인지는 가리지 않는다. 뜻풀이에 닫지 않은 괄호를 이만큼 쓸 일은 없다.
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
        if not stat.S_ISREG(path.stat().st_mode):
            raise PackageFileError([("맨 위", "보통 파일이 아니다")])
        with path.open("rb") as handle:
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
