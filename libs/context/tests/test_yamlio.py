"""package.yaml을 읽는 제한. contracts/context/README.md의 "파일"과 검사 규칙 1."""

import time
import unicodedata
from pathlib import Path

import pytest
from aiagenthub_context.yamlio import MAX_BYTES, PackageFileError, parse_text, read_package_file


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
        ("a: +5", "십진수"),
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


@pytest.mark.parametrize("char", ["\u2028", "\u202e", "\u200b", "\u200d", "\u00ad"])
def test_invisible_characters(char: str) -> None:
    assert f"U+{ord(char):04X}" in reasons(f'a: "x{char}y"')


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
    import os

    fifo = tmp_path / "package.yaml"
    os.mkfifo(fifo)
    with pytest.raises(PackageFileError) as caught:
        read_package_file(fifo)
    assert "보통 파일이 아니다" in caught.value.problems[0][1]
    directory = tmp_path / "dir.yaml"
    directory.mkdir()
    with pytest.raises(PackageFileError):
        read_package_file(directory)
