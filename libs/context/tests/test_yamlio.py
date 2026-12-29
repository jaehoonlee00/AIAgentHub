"""package.yaml을 읽는 제한. contracts/context/README.md의 "파일"과 검사 규칙 1."""

import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import pytest
from aiagenthub_context.yamlio import (
    MAX_BYTES,
    PackageFileError,
    bad_characters,
    parse_text,
    read_package_file,
)

from .conftest import ROOT


def reasons(text: str) -> str:
    with pytest.raises(PackageFileError) as caught:
        parse_text(text)
    return " / ".join(f"{where}: {reason}" for where, reason in caught.value.problems)


def test_plain_values() -> None:
    text = 'a: 글\nb: 3\nc: true\nd: [1, "2"]\ne: {f: -1}\n'
    assert parse_text(text) == {"a": "글", "b": 3, "c": True, "d": [1, "2"], "e": {"f": -1}}


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("a: 1.5", "소수"),
        ("a: 1.0e+3", "소수"),
        ("a: .inf", "소수"),
        ("a: 2026-12-29", "날짜"),
        ("a: 2026-12-29T10:00:00Z", "날짜"),
        ("a: ~", "빈 값"),
        ("a:", "빈 값"),
        ("a: null", "빈 값"),
        ("base: &x {k: 1}\nother: *x", "앵커와 별칭"),
        ("a: &x 1", "앵커와 별칭"),
        ("base: {k: 1}\nother:\n  <<: {k: 2}", "병합 키"),
        ("a: 1\nb: 2\na: 3", "같은 키를 두 번"),
        ("m: {k: 1, k: 2}", "같은 키를 두 번"),
        ("a: !!python/object/apply:os.system ['id']", "받지 않는 형"),
        ("a: !!binary aGk=", "이진 값"),
        ("a: !!set {x}", "받지 않는 형"),
        ("a: !custom x", "받지 않는 형"),
        ("a: !!bool maybe", "참거짓으로 읽을 수 없다"),
        ('a: !!bool ""', "참거짓으로 읽을 수 없다"),
        ('a: !!int ""', "십진수"),
        ('a: !!int "_"', "십진수"),
        ('a: !!int "-"', "십진수"),
        ('a: !!int "١٢"', "십진수"),
        ("a: 0x10", "십진수"),
        ("a: 017", "십진수"),
        ("a: 1_000", "십진수"),
        ("a: 1:30", "십진수"),
        ("a: 0b11", "십진수"),
        ("a: +5", "+5는 안 된다"),
        ("a: 0x" + "f" * 6000, "십진수"),
        ("a: " + "9" * 19, "18자리"),
        ("a: -" + "9" * 19, "18자리"),
        ('a: "x\\ud800y"', "U+D800"),
        ("1: a", "키로"),
        ("? [a, b]\n: c", "키로"),
        ("true: a", "키로"),
        ("--- {a: 1}\n--- {a: 2}", "YAML로 읽을 수 없다"),
        ("a: [1, 2", "YAML로 읽을 수 없다"),
        ("", "비어 있다"),
        ("# 주석뿐", "비어 있다"),
    ],
)
def test_rejected_yaml(text: str, word: str) -> None:
    assert word in reasons(text)


def test_integers_are_decimal_only() -> None:
    assert parse_text("a: 0\nb: -12\nc: " + "9" * 18) == {"a": 0, "b": -12, "c": int("9" * 18)}
    assert parse_text('a: !!int "5"\nb: !!bool "no"\nc: !!str 5') == {"a": 5, "b": False, "c": "5"}


def test_duplicate_key_names_the_place() -> None:
    assert reasons("metrics:\n  spent: {a: 1}\n  spent: {a: 2}").startswith(
        "metrics.spent: 같은 키"
    )


def test_text_must_be_nfc() -> None:
    nfd = unicodedata.normalize("NFD", "영업1팀")
    assert nfd != "영업1팀"
    assert "NFC가 아니다" in reasons(f"a: {nfd}")
    assert "NFC가 아니다" in reasons(f"{nfd}: a")
    assert parse_text("a: 영업1팀") == {"a": "영업1팀"}


# 검사 규칙 1의 "보이지 않는 글자". 줄마다 글자 하나씩이고, 줄의 순서는 계약의 표와 같다.
INVISIBLE = [
    # 범주 Cc, Cf, Zl, Zp
    "\u0009",
    "\u2028",
    "\u2029",
    "\u202e",
    "\u200b",
    "\u200d",
    "\u00ad",
    "\ufeff",
    "\u180e",
    "\U000e0041",
    # 범주 Co, Cn
    "\ue000",
    "\U000f0000",
    "\U0010fffd",
    "\u0378",
    "\ufdd0",
    "\U000e0080",
    # 범주 Zs 가운데 U+0020이 아닌 것
    "\u00a0",
    "\u1680",
    "\u2003",
    "\u202f",
    "\u205f",
    "\u3000",
    # 한글 채움 글자
    "\u115f",
    "\u1160",
    "\u3164",
    "\uffa0",
    # 변형 선택자
    "\ufe00",
    "\ufe0f",
    "\U000e0100",
    "\U000e01ef",
    "\u180b",
    "\u180c",
    "\u180d",
    "\u180f",
    # 그리지 않는 결합 글자
    "\u034f",
    "\u17b4",
    "\u17b5",
    # 빈 꼴로 그려지는 글자
    "\u2800",
    "\ufffc",
    "\U00016fe4",
    "\U0001d159",
    "\U00013441",
    "\U00013442",
]


@pytest.mark.parametrize("char", INVISIBLE, ids=lambda ch: f"U+{ord(ch):04X}")
def test_invisible_characters(char: str) -> None:
    name = f"U+{ord(char):04X}"
    assert bad_characters(f"영업1팀{char}") == [name]
    escaped = f"\\U{ord(char):08X}"
    found = reasons(f'a: "영업1팀{escaped}"')
    assert found.startswith("a: 글에 보이지 않는 글자가 있다") and found.endswith(name)
    # 키도 같다. 틀린 키의 글은 싣지 않고 줄만 알린다.
    found = reasons(f'b: 1\n"영업1팀{escaped}": 2')
    assert found.startswith("맨 위의 키 (2번째 줄): 키에 보이지 않는 글자가 있다")
    assert found.endswith(name) and "영업1팀" not in found


def test_invisible_character_written_raw_in_the_file() -> None:
    """이스케이프로 적지 않고 글자 그대로 둔 것. 리뷰어의 눈에 보이지 않는 쪽이다."""
    assert "U+3164" in reasons("values: [영업1팀, 영업1팀\u3164]")
    assert "U+3164" in reasons("영업1팀\u3164: 1")
    assert "U+00A0" in reasons("a: 영업\u00a01팀")
    assert "U+FE0F" in reasons("a: ✔\ufe0f")
    assert "U+E000" in reasons("a: x\ue000")


@pytest.mark.parametrize(
    "text",
    [
        "영업 1팀",
        "Dev팀 (2026)",
        "ㄱㄴㄷ ㅏㅑ",
        "가용 잔액 = 배정액 - 집행액 - 약정액",
        "café 100% ₩ → ①",
        "漢字 かな",
        "😀",
    ],
)
def test_visible_text_is_accepted(text: str) -> None:
    assert bad_characters(text) == []
    assert parse_text(f'a: "{text}"') == {"a": text}


def test_ordinary_space_is_the_only_space() -> None:
    """범주 Zs는 U+0020만 받는다. 범주 Co와 Cn은 모두 막는다."""
    for code in range(sys.maxunicode + 1):
        ch = chr(code)
        category = unicodedata.category(ch)
        if category == "Zs":
            assert bool(bad_characters(ch)) == (ch != " "), f"U+{code:04X}"
        elif category in {"Co", "Cn", "Cc", "Cf", "Zl", "Zp", "Cs"}:
            assert bad_characters(ch), f"U+{code:04X}"


def test_bad_characters_are_listed_once_in_code_point_order() -> None:
    assert bad_characters("\U00013441x\u3164y\u00a0\u3164") == ["U+00A0", "U+3164", "U+13441"]


def test_listed_code_points_are_the_ones_in_the_contract() -> None:
    """목록의 원본은 계약의 표다. 코드 포인트로 적은 네 줄이 코드의 목록과 같은지 본다."""
    from aiagenthub_context import yamlio

    readme = (ROOT / "contracts/context/README.md").read_text(encoding="utf-8")
    table = readme[readme.index("| 막는 것 | 까닭 |") :]
    table = table[: table.index("\n\n")]
    rows = [line.split("|")[1] for line in table.splitlines()[2:]]
    listed = [row for row in rows if "범주" not in row]
    assert len(rows) == 8 and len(listed) == 4, rows
    from_contract: set[int] = set()
    for row in listed:
        for first, last in re.findall(r"U\+([0-9A-F]{4,6})(?:~U\+([0-9A-F]{4,6}))?", row):
            from_contract.update(range(int(first, 16), int(last or first, 16) + 1))
    assert from_contract == yamlio._BAD_CODE_POINTS
    # 범주로 적은 네 줄
    categories = set(re.findall(r"\b(C[a-z]|Z[a-z])\b", " ".join(r for r in rows if "범주" in r)))
    assert categories == yamlio._BAD_CATEGORIES | {"Zs"}


def test_unicode_version_is_the_one_the_contract_names() -> None:
    """범주는 unicodedata의 판으로 가린다. 파이썬을 올려 판이 바뀌면 계약의 표를 다시 본다."""
    readme = (ROOT / "contracts/context/README.md").read_text(encoding="utf-8")
    assert f"유니코드 {unicodedata.unidata_version.rsplit('.', 1)[0]}" in readme


def test_control_characters_written_as_escapes() -> None:
    assert "U+0007" in reasons('a: "x\\ay"')
    assert "U+001B" in reasons('a: "x\\ey"')
    assert "YAML로 읽을 수 없다" in reasons("a: x\x07y")  # 날것의 제어 글자는 YAML이 받지 않는다


def test_multiline_text_is_rejected() -> None:
    assert "U+000A" in reasons("a: |\n  한 줄\n  두 줄\n")
    assert "U+000A" in reasons('a: "끝의 줄 바꿈\\n"')


def test_deeply_nested_input_ends_quickly() -> None:
    """깊게 겹친 흐름 꼴은 PyYAML이 제곱 시간으로 읽는다. 읽기 전에 막는다."""
    started = time.monotonic()
    for text in ("[" * 100_000, "{a: " * 50_000, "a: " + "[" * 65 + "]" * 65):
        assert "깊게" in reasons(text)
    assert "깊게" in reasons("a:\n" + "".join(" " * i + "b:\n" for i in range(1, 700)))
    assert time.monotonic() - started < 5
    nested = parse_text("a: " + "[" * 64 + "]" * 64)
    assert isinstance(nested["a"], list)


def test_file_limits(tmp_path: Path) -> None:
    path = tmp_path / "package.yaml"
    path.write_bytes(b"a: '" + b"x" * (MAX_BYTES - 5) + b"'")
    assert len(read_package_file(path)["a"]) == MAX_BYTES - 5
    path.write_bytes(b"a: '" + b"x" * (MAX_BYTES - 4) + b"'")
    with pytest.raises(PackageFileError) as caught:
        read_package_file(path)
    assert "256KB" in caught.value.problems[0][1]
    path.write_bytes("a: 글".encode("cp949"))
    with pytest.raises(PackageFileError) as caught:
        read_package_file(path)
    assert "UTF-8" in caught.value.problems[0][1]
    with pytest.raises(FileNotFoundError):
        read_package_file(tmp_path / "none.yaml")


def test_only_regular_files_are_read(tmp_path: Path) -> None:
    """FIFO를 package.yaml로 두면 읽기가 끝나지 않는다. 보통 파일만 읽는다."""
    fifo = tmp_path / "package.yaml"
    os.mkfifo(fifo)
    with pytest.raises(PackageFileError) as caught:
        read_package_file(fifo)
    assert "보통 파일이 아니다" in caught.value.problems[0][1]
    directory = tmp_path / "dir.yaml"
    directory.mkdir()
    opened = len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else None
    for _ in range(20):
        with pytest.raises(PackageFileError) as caught:
            read_package_file(directory)
        assert "보통 파일이 아니다" in caught.value.problems[0][1]
    if opened is not None:  # 열어 본 것을 닫는다
        assert len(os.listdir("/proc/self/fd")) == opened


def test_the_opened_file_is_the_one_that_is_checked(tmp_path: Path, monkeypatch) -> None:
    """연 뒤에 연 것을 본다. 경로를 보고 나서 열면 그 사이에 FIFO로 바꿀 수 있다."""
    path = tmp_path / "package.yaml"
    os.mkfifo(path)

    def stat_says_regular_file(self: Path, **kwargs: object) -> os.stat_result:
        return os.stat(__file__)

    monkeypatch.setattr(Path, "stat", stat_says_regular_file)
    started = time.monotonic()
    with pytest.raises(PackageFileError) as caught:
        read_package_file(path)
    assert "보통 파일이 아니다" in caught.value.problems[0][1]
    assert time.monotonic() - started < 2


def test_symbolic_links_are_followed(tmp_path: Path) -> None:
    """쿠버네티스의 ConfigMap은 파일을 링크로 붙인다. 링크가 가리키는 것이 보통 파일이어야 한다."""
    target = tmp_path / "..data"
    target.write_text("a: 1", encoding="utf-8")
    link = tmp_path / "package.yaml"
    link.symlink_to(target)
    assert read_package_file(link) == {"a": 1}
    link.unlink()
    os.mkfifo(tmp_path / "fifo")
    link.symlink_to(tmp_path / "fifo")
    with pytest.raises(PackageFileError) as caught:
        read_package_file(link)
    assert "보통 파일이 아니다" in caught.value.problems[0][1]
    link.unlink()
    link.symlink_to(tmp_path / "none")
    with pytest.raises(FileNotFoundError):
        read_package_file(link)
    link.unlink()
    link.symlink_to(link)
    with pytest.raises(PackageFileError) as caught:
        read_package_file(link)
    assert caught.value.problems[0][1].startswith("읽을 수 없다")
