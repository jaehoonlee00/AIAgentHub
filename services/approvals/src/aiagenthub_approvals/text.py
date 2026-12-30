"""사람이 쓴 글과 사람에게 보여 줄 글의 규칙(contracts/approvals/README.md의 "거절 사유")."""

import unicodedata

REASON_MAX = 200
# Cc: 제어 문자. Zl, Zp: 줄 구분 문자(U+2028, U+2029). 여기까지가 승인 창구, 실행 서비스, DB
# 세 곳의 규칙이다. Cf: 방향 제어 글자(U+202E 등)와 폭 없는 글자. Cs: 짝 없는 서러게이트(UTF-8로
# 보내지 못한다). Cf와 Cs는 승인 창구만 거른다.
_STORED = {"Cc", "Zl", "Zp"}
_INVISIBLE = _STORED | {"Cf", "Cs"}


def is_visible(text: str) -> bool:
    """제어 문자, 줄 구분 문자, 방향 제어 글자, 폭 없는 글자가 없다."""
    return not any(unicodedata.category(char) in _INVISIBLE for char in text)


def is_stored_reason(text: str) -> bool:
    """세 곳이 같이 보는 규칙. 저장된 사유는 이것만 채우면 된다."""
    return 1 <= len(text) <= REASON_MAX and not any(
        unicodedata.category(char) in _STORED for char in text
    )


def is_new_reason(text: str) -> bool:
    """승인 창구가 새로 받는 사유. 길이는 글자(코드 포인트)로 센다."""
    return 1 <= len(text) <= REASON_MAX and is_visible(text)


def escape_invisible(text: str) -> str:
    """보이지 않는 글자를 \\uXXXX로 바꾼다. 화면에 찍기 전에 쓴다."""
    return "".join(
        f"\\u{ord(char):04x}" if unicodedata.category(char) in _INVISIBLE else char for char in text
    )
