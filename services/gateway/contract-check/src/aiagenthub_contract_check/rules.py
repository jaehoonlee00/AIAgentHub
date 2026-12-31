"""게이트웨이의 설정 파일에서 allow 규칙을 읽고, 신원의 다섯 값을 게이트웨이와 같은 형식으로 본다.

약속은 contracts/gateway/README.md의 "판정의 순서"와 "다섯 값의 형식"에 있다.
"""

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError

MAX_CONFIG_BYTES = 256 * 1024

# 게이트웨이의 require 규칙(기준 설정)과 글자까지 같아야 한다. 더 좁으면 게이트웨이는 받고
# 여기서는 넘긴 호출이 계약의 검사 없이 실행된다. 더 넓으면 게이트웨이가 거부할 호출에
# 판정을 답하게 된다.
# tests/test_rules.py가 기준 설정의 require에 이 글이 값마다 그대로 있는지 견준다.
IDENTIFIER_PATTERN = "^[a-z0-9][a-z0-9._-]{0,63}$"
UUID_PATTERN = "^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
IDENTITY_PATTERNS: Mapping[str, str] = {
    "user": IDENTIFIER_PATTERN,
    "agent": IDENTIFIER_PATTERN,
    "session_id": UUID_PATTERN,
    "run_id": UUID_PATTERN,
    "call_id": UUID_PATTERN,
}
# 접수 키(X-Tool-Step-Id). 게이트웨이의 require는 보지 않는다. 통제 선언에 든 도구에서만 본다.
STEP_ID = "step_id"
_IDENTITY = {key: re.compile(pattern) for key, pattern in IDENTITY_PATTERNS.items()}
_IDENTITY[STEP_ID] = re.compile(UUID_PATTERN)
# 도구 토큰의 선택 클레임 둘(contracts/gateway/README.md의 "역할과 부서를 싣는 길").
# 형식은 contracts/policy/input.schema.json의 subject.roles, subject.owns와 같다.
ROLES, OWNS = "roles", "owns"
MAX_ROLES, MAX_OWNS, MAX_DEPARTMENT_CHARS = 8, 32, 50
_ROLE = re.compile("[a-z][a-z0-9_]{0,39}")

# 허용 규칙은 이 모양만 받는다(contracts/gateway/README.md의 "허용"). 설정 검사
# (services/gateway/check_config.py)의 ALLOW와 같은 글이고, 시험이 같은지 본다.
ALLOW = re.compile(
    r'jwt\.act\.sub == "(?P<agent>[a-z0-9][a-z0-9._-]{0,63})"'
    r' && mcp\.tool\.name in \[(?P<tools>"[a-z0-9_]+"(?:, "[a-z0-9_]+")*)\]'
)
# agentgateway는 YAML을 읽기 전에 설정의 글에서 $X, ${X}를 환경 변수로 바꾼다. 여기서는 파일의 글을
# 그대로 보므로, 달러 기호가 있으면 둘이 다른 규칙을 읽게 된다. 정규식의 끝(`$"`)만 받는다.
SUBSTITUTION = re.compile(r"\$(?!\")")


# require 규칙의 글. 기준 설정(contracts/gateway/reference-config.yaml)의 것에서 공백을 접은 것이다.
# 정규식만이 아니라 식 전체를 견준다. 정규식이 같아도 끝에 `|| true`를 붙이거나 `&&`를 `||`로
# 바꾸거나 `!`로 뒤집으면 게이트웨이는 2번으로 넘긴 호출을 거부하지 않는다.
REQUIRE_EXPRESSION = " && ".join(
    [
        *(
            f'type({claim}) == string && {claim}.matches("{IDENTITY_PATTERNS[key]}")'
            for claim, key in (
                ("jwt.sub", "user"),
                ("jwt.act.sub", "agent"),
                ("jwt.sid", "session_id"),
                ("jwt.run_id", "run_id"),
            )
        ),
        f'request.headers["x-tool-call-id"].matches("{IDENTITY_PATTERNS["call_id"]}")',
    ]
)
# 눈에 보이지 않는 글자. PyYAML은 U+2028, U+2029, U+0085를 줄 바꿈으로 읽어, 주석에 숨긴 규칙이
# 규칙으로 읽힌다. 다른 해석기는 다르게 읽을 수 있다.
_INVISIBLE = ("Cc", "Cf", "Zl", "Zp", "Cs")


def is_reference_require(expression: object) -> bool:
    """require 규칙의 글이 공백의 수만 빼고 기준 설정의 것과 글자까지 같은가."""
    # 기준 글의 공백은 낱말 사이에만 있다. 정규식 안에 공백을 넣은 글은 접어도 같아지지 않는다.
    return isinstance(expression, str) and " ".join(expression.split()) == REQUIRE_EXPRESSION


@dataclass(frozen=True)
class Claims:
    """로그인 토큰에서 온 역할과 책임지는 부서. 둘은 언제나 함께 있다. 비었어도 있는 것이다."""

    roles: tuple[str, ...]
    owns: tuple[str, ...]


class ClaimsError(ValueError):
    """두 클레임 가운데 하나만 왔거나 형식이 틀렸다. 맞는 것만 골라 쓰지 않는다."""


def read_claims(fields: Mapping[str, Any]) -> Claims | None:
    """metadata_context의 roles와 owns를 읽는다. 두 키가 모두 없으면(단계 1의 토큰) None이다.

    값이 아니라 키의 유무로 가른다. 빈 목록은 로그인 신원의 토큰이라는 표시다(ADR-T120-01).
    None으로 바꾸면 역할을 뺀 사람과 운영자의 재개가 자료의 방식을 견주지 않고 지나간다.
    """
    if ROLES not in fields and OWNS not in fields:
        return None
    if ROLES not in fields or OWNS not in fields:
        raise ClaimsError
    roles = _strings(fields[ROLES], MAX_ROLES)
    owns = _strings(fields[OWNS], MAX_OWNS)
    if not all(_ROLE.fullmatch(role) for role in roles):
        raise ClaimsError
    if not all(1 <= len(name) <= MAX_DEPARTMENT_CHARS for name in owns):
        raise ClaimsError
    return Claims(roles, owns)


def _strings(value: Any, limit: int) -> tuple[str, ...]:
    """protobuf의 Value에서 글자열의 목록을 읽는다."""
    if not value.HasField("list_value"):
        raise ClaimsError
    items = value.list_value.values
    if len(items) > limit or not all(item.HasField("string_value") for item in items):
        raise ClaimsError
    return tuple(item.string_value for item in items)


class GatewayConfigError(Exception):
    """설정 파일에서 allow 규칙을 읽지 못했다. 이유는 로그에 넣지 않는다(파일에서 온 글이다)."""


class UniqueKeyLoader(yaml.SafeLoader):
    """같은 키가 두 번 나오면 거부한다. 어느 쪽을 쓰는지는 해석기마다 다를 수 있다."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode) or key.tag == "tag:yaml.org,2002:merge":
                raise ConstructorError(problem="쓰지 않는 꼴의 키다")
            if key.value in seen:
                raise ConstructorError(problem="같은 키가 두 번 나온다")
            seen.add(key.value)
        return super().construct_mapping(node, deep)


def valid_identity(key: str, value: object) -> bool:
    """값이 글자열이고 그 키의 정규식에 끝까지 맞는가. 글자열이 아닌 값을 글로 바꿔 보지 않는다."""
    # re.match나 re.search의 $는 끝의 줄 바꿈 앞에서도 맞는다. fullmatch로 본다.
    return isinstance(value, str) and _IDENTITY[key].fullmatch(value) is not None


def parse_allow_rules(text: str) -> dict[str, frozenset[str]]:
    """설정의 글에서 에이전트마다 허용된 도구를 읽는다. 읽지 못하면 GatewayConfigError다."""
    if SUBSTITUTION.search(text):
        raise GatewayConfigError("달러 기호가 있다")
    if any(unicodedata.category(char) in _INVISIBLE for char in text if char not in "\n\t"):
        raise GatewayConfigError("눈에 보이지 않는 글자가 있다")
    try:
        config = yaml.load(text, Loader=UniqueKeyLoader)  # noqa: S506 (SafeLoader를 이은 것)
    except (yaml.YAMLError, RecursionError):
        raise GatewayConfigError("YAML을 읽을 수 없다") from None
    # 대상에 policies가 있으면 그 대상의 호출은 여기서 읽는 규칙과 다른 규칙으로 판정될 수 있다.
    # 설정 검사(make check)도 같은 것을 본다. 붙여 준 파일이 그 검사를 거쳤다고 믿지 않는다.
    if isinstance(config, dict) and isinstance(config.get("mcp"), dict):
        targets = config["mcp"].get("targets")
        if targets is not None and not isinstance(targets, list):
            raise GatewayConfigError("대상의 목록을 읽을 수 없다")
        for target in targets or []:
            if not isinstance(target, dict) or "policies" in target:
                raise GatewayConfigError("대상에 policies가 있다")
    node: Any = config
    for key in ("mcp", "policies", "mcpAuthorization", "rules"):
        node = node.get(key) if isinstance(node, dict) else None
    if not isinstance(node, list):
        raise GatewayConfigError("규칙의 목록이 없다")
    allowed: dict[str, frozenset[str]] = {}
    requires = 0
    for rule in node:
        # require와 allow만 받는다. deny나 그 밖의 모양이 있으면
        # 게이트웨이의 판정을 따라 할 수 없다.
        if not isinstance(rule, dict) or len(rule) != 1:
            raise GatewayConfigError("규칙의 모양이 다르다")
        ((kind, expression),) = rule.items()
        if kind == "require":
            # 2번이 통과로 답해도 되는 까닭은 게이트웨이의 require가 같은 호출을 거부하기 때문이다.
            # 붙여 준 파일의 require가 식 전체로 기준 설정의 것과 같은지 본다.
            if not is_reference_require(expression):
                raise GatewayConfigError("require 규칙이 기준 설정과 다르다")
            requires += 1
            continue
        match = (
            ALLOW.fullmatch(expression) if kind == "allow" and isinstance(expression, str) else None
        )
        if match is None:
            raise GatewayConfigError("allow 규칙의 모양이 다르다")
        if match["agent"] in allowed:
            raise GatewayConfigError("한 에이전트의 allow 규칙이 둘 이상이다")
        allowed[match["agent"]] = frozenset(json.loads(f"[{match['tools']}]"))
    if requires != 1:
        raise GatewayConfigError("require 규칙이 하나가 아니다")
    if not allowed:
        # allow가 하나도 없으면 게이트웨이는 모든 도구를 연다.
        # 여기서는 모두 넘기게 되어 검사가 사라진다.
        raise GatewayConfigError("allow 규칙이 없다")
    return allowed


def _read(path: Path) -> bytes:
    with path.open("rb") as handle:
        raw = handle.read(MAX_CONFIG_BYTES + 1)
    if len(raw) > MAX_CONFIG_BYTES:
        raise GatewayConfigError("파일이 너무 크다")
    return raw


class GatewayConfig:
    """시작할 때 읽은 설정 파일. allow 규칙과, 그때의 파일 내용을 든다.

    agentgateway는 도는 동안 설정 파일이 바뀌면 다시 띄우지 않아도 새 규칙을 쓴다(1.8.1에서
    1초 안). 검사 서비스는 시작할 때 읽은 규칙으로 돌므로, 그 사이에 새로 허용된 에이전트의
    호출을 "게이트웨이가 거부할 호출"로 보고 넘기면 계약의 검사 없이 실행된다. 그래서 물음마다
    파일이 읽은 그대로인지 보고, 달라졌으면 답하지 않는다(unchanged).
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        try:
            self._raw = _read(path)
            text = self._raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            raise GatewayConfigError("파일을 읽을 수 없다") from None
        self.allowed = parse_allow_rules(text)

    def unchanged(self) -> bool:
        """파일의 내용이 시작할 때 읽은 것과 바이트까지 같은가. 읽지 못해도 달라진 것이다."""
        try:
            return _read(self._path) == self._raw
        except (OSError, GatewayConfigError):
            return False


def load_allow_rules(path: Path) -> dict[str, frozenset[str]]:
    """설정 파일을 읽는다. 파일을 읽지 못해도 GatewayConfigError다."""
    return GatewayConfig(path).allowed
