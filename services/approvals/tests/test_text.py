import re
import sys
import unicodedata

import pytest
from aiagenthub_approvals.policy import Rule, read_result
from aiagenthub_approvals.text import escape_invisible, is_new_reason, is_stored_reason, is_visible

from .conftest import OPENAPI


def test_every_format_character_is_refused_in_a_new_reason() -> None:
    contract = re.compile(OPENAPI["components"]["schemas"]["RejectionReason"]["pattern"])
    for code in range(sys.maxunicode + 1):
        char = chr(code)
        category = unicodedata.category(char)
        text = f"가{char}나"
        hidden = category in ("Cc", "Cf", "Cs", "Zl", "Zp")
        assert is_new_reason(text) is not hidden, hex(code)
        assert is_visible(text) is not hidden, hex(code)
        if category != "Cs":
            # 저장된 사유의 규칙은 계약의 정규식과 같다. 새 사유의 규칙은 그보다 좁다.
            assert is_stored_reason(text) is bool(contract.fullmatch(text)), hex(code)
            assert not is_new_reason(text) or is_stored_reason(text)


def test_length_is_counted_in_code_points() -> None:
    assert is_new_reason("😀" * 200) and not is_new_reason("😀" * 201)
    assert is_stored_reason("가" * 200) and not is_stored_reason("가" * 201)
    assert not is_new_reason("") and not is_stored_reason("")


def test_invisible_characters_are_spelled_out_before_printing() -> None:
    assert escape_invisible("승인\u202e됨\n\x1b[2J") == "승인\\u202e됨\\u000a\\u001b[2J"
    assert escape_invisible("영업2팀 500,000원") == "영업2팀 500,000원"


@pytest.mark.parametrize("rule", ["decide", "list"])
def test_true_is_the_only_allow(rule: Rule) -> None:
    stamp = {"data_version": "ab" * 32, "identity_source": "policy_data"}
    extra = {"departments": ["영업2팀"]} if rule == "list" else {}
    allowed = read_result(rule, {"allow": True, **stamp} | extra)
    assert allowed is not None and allowed.outcome == "allow"
    for allow in (1, "true", "True", [True], None, 1.0):
        assert read_result(rule, {"allow": allow, **stamp} | extra) is None
