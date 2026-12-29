"""저장소의 계약 스키마를 읽는다. 저장소가 있는 자리에서만 되므로 가짜 서버는 부르지 않는다."""

import json
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

ROOT = Path(__file__).resolve().parents[3]


@cache
def validator(name: str) -> Validator:
    """contracts/ 아래의 스키마 하나. 예: gateway/audit-record.schema.json"""
    schema = json.loads((ROOT / "contracts" / name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
