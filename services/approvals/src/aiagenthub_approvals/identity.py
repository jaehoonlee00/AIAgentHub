"""요청한 사람이 누구인지 얻는 단 하나의 자리.

방식은 IDENTITY_MODE가 고르고 한 프로세스는 하나만 받는다(contracts/identity/README.md).
header(단계 1)는 X-User-Id에 적힌 이름이다. 시험용 신원이고 인증이 아니다. oidc(단계 2)는
Keycloak이 낸 로그인 토큰이다(ADR-T104-01). 다른 모듈은 요청의 헤더에서 사람을 읽지 않는다.

토큰, 클레임의 값, 사람의 이름은 로그와 오류의 글에 넣지 않는다.
"""

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

import jwt
from fastapi import Request

from .jwks import KeysUnavailable, SigningKeys
from .problems import Problem

logger = logging.getLogger("aiagenthub_approvals.identity")

# 값 전체를 견준다(fullmatch). 끝에 줄바꿈이 붙은 이름은 다른 이름이다.
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")

# 승인 창구가 받는 토큰(contracts/identity/README.md의 "토큰을 확인하는 방법"). 설정이 아니다.
# 진입 API에 낸 토큰(aiagenthub-api, aiagenthub-chat)은 받지 않는다.
AUDIENCE = "aiagenthub-approvals"
CLIENT = "aiagenthub-desk"
ALGORITHM = "RS256"
TYPE = "Bearer"
MAX_LIFETIME_SECONDS = 300
MAX_AHEAD_SECONDS = 60  # 발급한 곳의 시계가 앞선 만큼. exp에는 여유를 두지 않는다
_ROLE = re.compile(r"[a-z][a-z0-9_]{0,39}")
MAX_ROLES, MAX_OWNS, MAX_DEPARTMENT_CHARS = 8, 32, 50
# 어느 확인에서 걸렸는지는 로그에만 남긴다.
REFUSED = "로그인 토큰이 없거나 받을 수 없는 토큰이다"


@dataclass(frozen=True)
class Claims:
    """로그인 토큰에서 온 역할과 책임지는 부서. 둘은 언제나 함께 있다. 비었어도 있는 것이다."""

    roles: tuple[str, ...]
    owns: tuple[str, ...]


@dataclass(frozen=True)
class Person:
    """인증에서 얻은 사람."""

    id: str
    # 로그인 토큰에서 얻었을 때만 있다. 그때는 정책의 답이 같은 방식의 자료로 낸 것인지도 견준다.
    claims: Claims | None = None

    def subject(self) -> dict[str, Any]:
        """정책의 물음의 subject. 로그인 신원이면 두 값을 비었어도 넣는다."""
        if self.claims is None:
            return {"id": self.id}
        return {"id": self.id, "roles": self.claims.roles, "owns": self.claims.owns}


class Identity(Protocol):
    """요청에서 사람을 얻는다. 얻지 못하면 Problem이다."""

    async def __call__(self, request: Request) -> Person: ...


async def from_header(request: Request) -> Person:
    """단계 1. X-User-Id의 이름이다."""
    # 승인 창구는 도구 토큰을 받지 않는다(AC-M3-06). 이 방식에는 받는 토큰이 아예 없으므로
    # Authorization을 실은 요청은 X-User-Id가 함께 있어도 신원이 없는 것으로 본다.
    if "authorization" in request.headers:
        raise Problem("missing_identity")
    values = request.headers.getlist("X-User-Id")
    if len(values) != 1 or not IDENTIFIER.fullmatch(values[0]):
        raise Problem("missing_identity")
    return Person(values[0])


class _Rejected(Exception):
    """토큰을 받지 않는다. reason은 계약에 적힌 이름이다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LoginIdentity:
    """단계 2. 로그인 토큰을 계약의 표의 순서로 확인한다. X-User-Id는 읽지 않는다."""

    def __init__(self, issuer: str, keys: SigningKeys) -> None:
        self._issuer = issuer
        self._keys = keys

    async def __call__(self, request: Request) -> Person:
        try:
            return await self._person(request.headers.getlist("Authorization"))
        except _Rejected as rejected:
            logger.warning("identity.rejected", extra={"reason": rejected.reason})
            raise Problem("invalid_token", REFUSED) from None
        except KeysUnavailable:
            # 토큰이 틀린 것이 아니라 확인하지 못한 것이다.
            logger.error("identity.unavailable")
            raise Problem("identity_unavailable") from None

    async def _person(self, headers: list[str]) -> Person:
        # 1. 헤더가 정확히 하나이고 Bearer 뒤에 글이 있다
        if not headers:
            raise _Rejected("missing")
        scheme, _, token = headers[0].partition(" ")
        if len(headers) != 1 or scheme != "Bearer" or not token:
            raise _Rejected("malformed")
        # 2. 토큰이 고른 알고리즘을 따라가지 않는다. 여기를 지난 토큰만 공개 키를 읽게 한다.
        try:
            header = jwt.get_unverified_header(token)
        except (jwt.InvalidTokenError, ValueError, RecursionError):
            raise _Rejected("malformed") from None
        if header.get("alg") != ALGORITHM:
            raise _Rejected("algorithm")
        # 3. 서명
        kid = header.get("kid")
        key = await self._keys.find(kid) if isinstance(kid, str) else None
        if key is None:
            raise _Rejected("signature")
        try:
            payload = jwt.PyJWS().decode(token, key, algorithms=[ALGORITHM])
        except (jwt.InvalidTokenError, ValueError):
            raise _Rejected("signature") from None
        try:
            claims = json.loads(payload)
        except (ValueError, RecursionError):
            raise _Rejected("malformed") from None
        if not isinstance(claims, dict):
            raise _Rejected("malformed")
        return self._read(claims)

    def _read(self, claims: dict[str, Any]) -> Person:
        """4~10. 서명이 맞은 토큰의 클레임."""
        if not _same(claims.get("iss"), self._issuer):
            raise _Rejected("issuer")
        expires, issued = claims.get("exp"), claims.get("iat")
        # 참거짓은 파이썬에서 정수다. 형까지 본다.
        if type(expires) is not int or type(issued) is not int:
            raise _Rejected("claims")
        if time.time() >= expires:  # 여유 시간을 두지 않는다
            raise _Rejected("expired")
        if (
            expires - issued > MAX_LIFETIME_SECONDS
            or issued - time.time() > MAX_AHEAD_SECONDS
            or not _same(claims.get("typ"), TYPE)
        ):
            raise _Rejected("claims")
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        if not all(isinstance(name, str) for name in audiences) or AUDIENCE not in audiences:
            raise _Rejected("audience")
        if not _same(claims.get("azp"), CLIENT):
            raise _Rejected("client")
        name = claims.get("preferred_username")
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name):
            raise _Rejected("username")
        roles = _strings(claims, "aiagenthub_roles", MAX_ROLES)
        owns = _strings(claims, "aiagenthub_owns", MAX_OWNS)
        if not all(_ROLE.fullmatch(role) for role in roles):
            raise _Rejected("attributes")
        if not all(1 <= len(department) <= MAX_DEPARTMENT_CHARS for department in owns):
            raise _Rejected("attributes")
        return Person(name, Claims(roles, owns))


def _same(value: Any, expected: str) -> bool:
    return isinstance(value, str) and value == expected


def _strings(claims: dict[str, Any], key: str, limit: int) -> tuple[str, ...]:
    """글자열의 목록. 클레임이 없으면 빈 목록이고, 있는데 형식이 틀리면 골라 쓰지 않는다."""
    if key not in claims:
        return ()
    value = claims[key]
    if not isinstance(value, list) or len(value) > limit:
        raise _Rejected("attributes")
    if not all(isinstance(item, str) for item in value):
        raise _Rejected("attributes")
    return tuple(value)
