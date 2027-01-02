"""넘겨받은 도구 토큰을 스스로 다시 검증하고 두 헤더를 읽는다.

약속은 contracts/tools/README.md의 "신원을 읽는 방법"에 있다(ADR-T083-02).
사용자, 에이전트, 세션, 실행은 토큰에서만 읽는다. 토큰과 클레임의 값은 어디에도 남기지 않는다.
"""

import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

ISSUER = "aiagenthub-api"
AUDIENCE = "mcp-gateway"
ALGORITHM = "ES256"  # 토큰 헤더의 alg를 따라가지 않는다
CALL_ID = "x-tool-call-id"
STEP_ID = "x-tool-step-id"

_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_CLAIMS = {"iss", "aud", "sub", "act", "sid", "run_id", "iat", "exp"}
# 단계 2에서 실린다. 둘 다 있거나 둘 다 없다. 꼴만 보고 값은 읽지 않는다(ADR-T104-03).
_OPTIONAL = {"roles", "owns"}
_ROLE = re.compile(r"[a-z][a-z0-9_]{0,39}")
MAX_ROLES, MAX_OWNS, MAX_DEPARTMENT = 8, 32, 50
MAX_LIFETIME_SECONDS = 300
MAX_AHEAD_SECONDS = 60  # 발급한 곳의 시계가 앞선 만큼. exp에는 여유를 두지 않는다
_SCHEME = "Bearer "


class Headers(Protocol):
    def getlist(self, key: str) -> list[str]: ...


class KeyFileError(Exception):
    """공개 키 파일을 읽지 못했거나 쓸 키가 없다. 파일의 내용은 담지 않는다."""


class RejectedError(Exception):
    """신원을 읽지 못했다. reason은 로그에 남기는 사유의 이름이고 받은 값이 아니다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Identity:
    user: str
    agent: str
    session_id: str
    run_id: str


def load_keys(path: str) -> dict[str, ec.EllipticCurvePublicKey]:
    """jwks.json의 kid마다 P-256 공개 키. 게이트웨이가 읽는 것과 같은 파일이다."""
    try:
        with open(path, encoding="utf-8") as file:
            document = json.load(file)
        keys = {}
        for item in document["keys"]:
            key = jwt.PyJWK.from_dict(item, algorithm=ALGORITHM).key
            if (
                isinstance(item.get("kid"), str)
                and isinstance(key, ec.EllipticCurvePublicKey)
                and isinstance(key.curve, ec.SECP256R1)
            ):
                keys[item["kid"]] = key
    except (OSError, ValueError, KeyError, TypeError, AttributeError, jwt.PyJWTError):
        raise KeyFileError from None
    if not keys:
        raise KeyFileError
    return keys


def one_uuid(headers: Headers, name: str) -> str:
    """그 헤더가 하나이고 UUID의 꼴이면 그 값. 없거나 둘 이상이거나 꼴이 틀리면 거부한다."""
    values = headers.getlist(name)
    if len(values) != 1 or _UUID.fullmatch(values[0]) is None:
        raise RejectedError("call_id" if name == CALL_ID else "step_id")
    return values[0]


class Verifier:
    def __init__(self, keys: Mapping[str, ec.EllipticCurvePublicKey]) -> None:
        self._keys = dict(keys)

    def identity(self, authorization: Sequence[str]) -> Identity:
        """Authorization 헤더의 값들에서 신원을 읽는다. 여유 시간을 두지 않는다."""
        if not authorization:
            raise RejectedError("token_missing")
        if len(authorization) != 1 or not authorization[0].startswith(_SCHEME):
            raise RejectedError("token_malformed")
        token = authorization[0][len(_SCHEME) :]
        try:
            key = self._keys.get(jwt.get_unverified_header(token).get("kid"))
        except (jwt.PyJWTError, TypeError):
            raise RejectedError("token_malformed") from None
        if key is None:
            raise RejectedError("token_key")
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                audience=AUDIENCE,
                leeway=0,
                options={"require": ["exp", "iss", "aud"], "verify_iat": False},
            )
        except jwt.ExpiredSignatureError:
            raise RejectedError("token_expired") from None
        except jwt.PyJWTError:
            raise RejectedError("token_invalid") from None
        if not _fits(claims):
            raise RejectedError("token_claims")
        if (
            claims["exp"] - claims["iat"] > MAX_LIFETIME_SECONDS
            # 빼지 않고 견준다. 아주 큰 정수를 실수로 바꾸면 넘친다.
            or claims["iat"] > time.time() + MAX_AHEAD_SECONDS
        ):
            raise RejectedError("token_lifetime")
        return Identity(claims["sub"], claims["act"]["sub"], claims["sid"], claims["run_id"])


def _fits(claims: Mapping[str, Any]) -> bool:
    """contracts/gateway/token.schema.json의 꼴. 서명이 맞아도 꼴이 다르면 받지 않는다."""
    act = claims.get("act")
    return (
        claims.keys() in (_CLAIMS, _CLAIMS | _OPTIONAL)
        and claims["aud"] == AUDIENCE
        and _identifier(claims["sub"])
        and isinstance(act, dict)
        and act.keys() == {"sub"}
        and _identifier(act["sub"])
        and all(
            isinstance(claims[name], str) and _UUID.fullmatch(claims[name])
            for name in ("sid", "run_id")
        )
        and all(type(claims[name]) is int for name in ("iat", "exp"))
        and (
            "roles" not in claims or (_role_names(claims["roles"]) and _departments(claims["owns"]))
        )
    )


def _role_names(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= MAX_ROLES
        and all(isinstance(name, str) and _ROLE.fullmatch(name) for name in value)
    )


def _departments(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= MAX_OWNS
        and all(isinstance(name, str) and 1 <= len(name) <= MAX_DEPARTMENT for name in value)
    )


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and _IDENTIFIER.fullmatch(value) is not None
