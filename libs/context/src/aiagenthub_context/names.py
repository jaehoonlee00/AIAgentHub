"""이름을 맞추는 꼴. 규칙은 contracts/context/README.md의 "이름 풀기"에 있다."""

import unicodedata

_ASCII_LOWER = {code: code + 32 for code in range(ord("A"), ord("Z") + 1)}
QUARTER_NAMES = ("q1", "q2", "q3", "q4")


def normalize(text: str) -> str:
    """맞추는 꼴. NFC, 앞뒤 공백 떼기, 이어진 공백은 하나로, ASCII 대문자는 소문자로."""
    return " ".join(unicodedata.normalize("NFC", text).split()).translate(_ASCII_LOWER)
