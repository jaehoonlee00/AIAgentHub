"""표준 꼴, 판, 정의의 해시.

규칙은 contracts/context/README.md의 "판"과 "정의의 id와 해시"에 있다.
"""

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """표준 꼴. 키를 코드 포인트 순으로 정렬하고 공백 없이, ASCII 밖의 글자를 그대로 둔다."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def package_version(doc: Any) -> str:
    """판. package.yaml을 읽은 값의 표준 꼴의 SHA-256, 16진수 소문자 64자."""
    return _sha256(doc)


def definition_hash(ref: str, body: Any) -> str:
    """정의의 해시. {"ref": id, "body": 내용}의 표준 꼴의 SHA-256에서 앞 12자."""
    return _sha256({"ref": ref, "body": body})[:12]
