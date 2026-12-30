"""통제 선언을 읽는다(contracts/policy/README.md의 "통제 선언").

선언에 든 도구의 호출은 넘기지 않는다. 허용 규칙, 정책, 계약을 모두 지나야 통과다.
형식은 contracts/policy/controls.schema.json이고, 시험이 이 코드와 스키마가 같은지 본다.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .rules import UniqueKeyLoader

MAX_CONTROLS_BYTES = 64 * 1024
_TOOL = re.compile("[a-z0-9_]{1,64}")
# 정책에 묻는 규칙. 검사 서비스가 묻는 것은 신청 하나다(승인과 목록은 승인 창구가 묻는다).
POLICY_RULES = frozenset({"request"})
_INVISIBLE = ("Cc", "Cf", "Zl", "Zp", "Cs")


class ControlsError(Exception):
    """통제 선언을 읽지 못했거나 패키지와 맞지 않는다. 이유는 로그에 넣지 않는다."""


@dataclass(frozen=True)
class Control:
    """선언된 도구 하나에 걸리는 것. 계약과 접수 키는 언제나 있어야 한다."""

    policy: str


def parse_controls(text: str) -> dict[str, Control]:
    """통제 선언의 글을 읽는다. 형식에 맞지 않으면 ControlsError다."""
    # PyYAML은 U+2028, U+0085 같은 글자를 줄 바꿈으로 읽는다.
    # 주석에 숨긴 줄이 선언으로 읽히지 않게 한다.
    if any(unicodedata.category(char) in _INVISIBLE for char in text if char not in "\n\t"):
        raise ControlsError("눈에 보이지 않는 글자가 있다")
    try:
        document = yaml.load(text, Loader=UniqueKeyLoader)  # noqa: S506 (SafeLoader를 이은 것)
    except (yaml.YAMLError, RecursionError):
        raise ControlsError("YAML을 읽을 수 없다") from None
    if not isinstance(document, dict) or set(document) != {"tools"}:
        raise ControlsError("tools 하나만 있어야 한다")
    tools = document["tools"]
    if not isinstance(tools, dict):
        raise ControlsError("tools가 객체가 아니다")
    controls: dict[str, Control] = {}
    for name, body in tools.items():
        if not isinstance(name, str) or _TOOL.fullmatch(name) is None:
            raise ControlsError("도구의 이름이 형식에 맞지 않는다")
        if not isinstance(body, dict) or set(body) != {"policy", "contract", "intake_key"}:
            raise ControlsError("도구에 걸리는 것이 셋이 아니다")
        policy = body["policy"]
        if not isinstance(policy, str) or policy not in POLICY_RULES:
            raise ControlsError("모르는 정책의 규칙이다")
        # 계약과 접수 키를 끄는 값은 없다. 글자 그대로 required만 받는다(true나 1을 받지 않는다).
        if not _is_required(body["contract"]) or not _is_required(body["intake_key"]):
            raise ControlsError("contract와 intake_key는 required여야 한다")
        controls[name] = Control(policy)
    return controls


def _is_required(value: Any) -> bool:
    return isinstance(value, str) and value == "required"


def load_controls(path: Path) -> dict[str, Control]:
    """통제 선언 파일을 읽는다. 파일을 읽지 못해도 ControlsError다."""
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_CONTROLS_BYTES + 1)
        if len(raw) > MAX_CONTROLS_BYTES:
            raise ControlsError("파일이 너무 크다")
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise ControlsError("파일을 읽을 수 없다") from None
    return parse_controls(text)


def check_against_contracts(controls: Mapping[str, Control], contract_tools: set[str]) -> None:
    """선언과 패키지의 계약이 서로 빠짐없이 맞는지 본다. 아니면 ControlsError다.

    선언된 도구에 계약이 없으면 그 도구는 계약의 검사 없이 지나간다.
    계약이 있는 도구가 선언에 없으면(선언이 비었거나 낡았다) 그 도구는 정책 없이 지나간다.
    어느 쪽이든 뜨지 않는다. 그러면 게이트웨이가 모든 도구 호출을 막는다.
    """
    if set(controls) - contract_tools:
        raise ControlsError("선언된 도구의 계약이 패키지에 없다")
    if contract_tools - set(controls):
        raise ControlsError("계약이 있는 도구가 선언에 없다")
