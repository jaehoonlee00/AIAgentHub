# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""context.yaml을 읽어 지침 조각과 SQL을 만든다. 버릴 코드다."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).parent
# formula에 쓸 수 있는 것: 이름, 정수, 사칙연산, 괄호, 쉼표.
TOKEN = re.compile(r"\s*([a-z_]+|[0-9]+|[-+*/(),])")
FUNCTIONS = {"greatest", "least"}


def load(path: Path = HERE / "context.yaml") -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def ref(package: dict[str, Any], term_id: str) -> str:
    """용어 하나의 정의를 가리키는 값. 내용이 바뀌면 뒤의 해시가 바뀐다."""
    body = json.dumps(package["terms"][term_id], ensure_ascii=False, sort_keys=True)
    return f"{term_id}@{hashlib.sha256(body.encode()).hexdigest()[:8]}"


def select(package: dict[str, Any], text: str) -> list[str]:
    """글에 이름이나 별칭이 나온 용어와 그 용어가 기대는 용어. 패키지에 적힌 순서로 준다."""
    terms = package["terms"]
    hit = {
        term_id
        for term_id, term in terms.items()
        if any(word in text for word in [term["name"], *term["aliases"]])
    }
    needed = hit | {used for term_id in hit for used in terms[term_id].get("uses", [])}
    return [term_id for term_id in terms if term_id in needed]


def render(package: dict[str, Any], term_ids: list[str]) -> str:
    """지침 뒤에 붙일 조각."""
    lines = [
        f"- **{package['terms'][t]['name']}**: {package['terms'][t]['definition']}"
        for t in term_ids
    ]
    return "## 이 질문에 쓰는 용어\n\n" + "\n".join(lines)


def check_formula(package: dict[str, Any], formula: str) -> None:
    position = 0
    while position < len(formula):
        match = TOKEN.match(formula, position)
        if match is None:
            raise ValueError(f"formula에 쓸 수 없는 글자: {formula[position:]!r}")
        word = match.group(1)
        if word.isalpha() or "_" in word:
            if word not in package["measures"] and word not in FUNCTIONS:
                raise ValueError(f"formula에 모르는 이름: {word}")
        position = match.end()


def query_sql(package: dict[str, Any], query: str) -> str:
    """정의된 조회 하나를 SQL 한 문장으로 만든다. 조회 조건은 %(이름)s로 남는다."""
    term_ids = package["queries"][query]["terms"]
    for term_id in term_ids:
        check_formula(package, package["terms"][term_id]["formula"])
    measures = ", ".join(f"({sql}) AS {name}" for name, sql in package["measures"].items())
    columns = ", ".join(f"{package['terms'][t]['formula']} AS {t}" for t in term_ids)
    return f"WITH m AS (SELECT {measures}) SELECT {columns} FROM m"
