"""요청한 사람이 누구인지 얻는다(contracts/identity/README.md).

로그인 토큰은 여기서 확인하고 버린다. 밖으로 나가는 것은 이름, 역할, 부서, exp뿐이다.
"""

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt.algorithms import RSAAlgorithm
from starlette.datastructures import Headers

from aiagenthub_api.config import IDENTIFIER, Oidc
from aiagenthub_api.problems import Problem
from aiagenthub_api.tokens import Grants

logger = logging.getLogger("aiagenthub_api.identity")

# 계약의 상수다. 설정으로 두면 두 서비스에 같은 값을 넣는 실수가 대상을 가른 뜻을 지운다.
AUDIENCE = "aiagenthub-api"
CLIENT = "aiagenthub-chat"
OPERATOR = "session_operator"

ALGORITHM = "RS256"
MAX_LIFETIME_SECONDS = 300
MAX_AHEAD_SECONDS = 60  # 발급한 곳의 시계가 앞선 만큼. exp에는 여유를 두지 않는다
MAX_ROLES = 8
MAX_OWNS = 32
ROLE = r"[a-z][a-z0-9_]{0,39}"
OWNED = r"(?s:.{1,50})"
# 서명이 빈 글도 받는다. alg가 none인 토큰을 알고리즘에서 거부하려는 것이다.
JWT = r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*"

READ_SECONDS: float = 3
REREAD_SECONDS: float = 60  # 모르는 kid 때문에 다시 읽을 때
RETRY_SECONDS: float = 5  # 담아 둔 키가 하나도 없을 때


@dataclass(frozen=True)
class Login:
    """로그인 토큰에서 읽은 것."""

    grants: Grants
    expires_at: int


@dataclass(frozen=True)
class Caller:
    """요청한 사람. login이 None이면 header 방식이고 세션의 소유자를 가리지 않는다."""

    name: str
    login: Login | None = field(default=None, repr=False)

    @property
    def is_operator(self) -> bool:
        """운영자인가. header 방식은 역할을 모르므로 언제나 아니다."""
        return self.login is not None and OPERATOR in self.login.grants.roles

    def can_see(self, owner: str) -> bool:
        """조회, 이벤트, 재개를 할 수 있나."""
        return self.can_write(owner) or self.is_operator

    def can_write(self, owner: str) -> bool:
        """후속 질문을 보낼 수 있나."""
        return self.login is None or self.name == owner

    def grants_for(self, subject: str) -> Grants | None:
        """이 사람이 시작한 실행의 도구 토큰에 지금 실을 역할과 부서.

        남의 실행을 재개했거나(ADR-0017) 로그인 토큰의 exp가 지났으면 빈 목록이다.
        None(클레임이 없음)은 header 방식뿐이다.
        """
        if self.login is None:
            return None
        if self.name != subject or time.time() >= self.login.expires_at:
            return Grants()
        return self.login.grants


type Authenticate = Callable[[Headers], Awaitable[Caller]]


def authenticator(oidc: Oidc | None) -> Authenticate:
    if oidc is None:
        return header_caller
    return LoginTokens(oidc.issuer, KeySet(oidc.jwks_url)).caller


async def header_caller(headers: Headers) -> Caller:
    """시험용 신원. 인증이 아니다(docs/architecture/m1.md 4절)."""
    values = headers.getlist("X-User-Id")
    if len(values) != 1 or not re.fullmatch(IDENTIFIER, values[0]):
        raise Problem("missing_identity")
    return Caller(values[0])


class Rejected(Exception):
    """받지 않는 토큰. 로그에 남길 사유만 담는다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class KeysUnavailable(Exception):
    """담아 둔 키가 없고 읽지도 못했다."""


class KeySet:
    """Keycloak의 공개 키. 처음 필요할 때 읽어 담아 둔다."""

    def __init__(self, url: str, clock: Callable[[], float] = time.monotonic) -> None:
        self._url = url
        self._clock = clock
        self._keys: dict[str, RSAPublicKey] = {}
        # 읽기 시작한 때. 담아 둔 키가 없어서 한 읽기와 모르는 kid 때문에 다시 읽기를 따로 센다.
        self._read_at: float | None = None
        self._reread_at: float | None = None
        self._reading = asyncio.Lock()

    async def find(self, key_id: str) -> RSAPublicKey | None:
        if key_id not in self._keys:
            async with self._reading:  # 함께 온 요청은 한 번 읽은 것을 나눠 쓴다
                if key_id not in self._keys and self._start_reading():
                    # 읽지 못했으면 담아 둔 것을 그대로 쓴다.
                    self._keys = await _read_keys(self._url) or self._keys
        if not self._keys:
            raise KeysUnavailable
        return self._keys.get(key_id)

    def _start_reading(self) -> bool:
        """지금 읽어도 되나. 되면 읽기 시작한 때를 적는다. 읽지 못한 읽기도 센다."""
        now = self._clock()
        if self._keys:
            if self._reread_at is not None and now - self._reread_at < REREAD_SECONDS:
                return False
            self._reread_at = now
        else:
            if self._read_at is not None and now - self._read_at < RETRY_SECONDS:
                return False
            self._read_at = now
        return True


async def _read_keys(url: str) -> dict[str, RSAPublicKey]:
    """서명을 확인할 키를 kid로 찾게 읽는다. 읽지 못하면 비어 있다."""
    try:
        # 클라이언트의 timeout은 읽기마다 걸린다. 조금씩 보내는 답은 바깥의 제한이 끊는다.
        async with asyncio.timeout(READ_SECONDS):
            async with httpx2.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=READ_SECONDS
            ) as http:
                response = await http.get(url)
        found = response.json()["keys"] if response.status_code == 200 else []
        return {
            key["kid"]: public
            for key in found
            if key.get("use") == "sig" and (public := _public_key(key)) is not None
        }
    except (
        TimeoutError,
        httpx2.HTTPError,
        httpx2.InvalidURL,
        # 200이지만 JWKS가 아닌 답
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ):
        return {}


def _public_key(key: dict[str, Any]) -> RSAPublicKey | None:
    """RSA 공개 키가 아니거나 읽을 수 없는 것은 None이다. 하나가 틀려도 나머지는 쓴다."""
    if key.get("kty") != "RSA" or not isinstance(key.get("kid"), str):
        return None
    try:
        public = RSAAlgorithm.from_jwk({name: key[name] for name in ("kty", "n", "e")})
    except (jwt.InvalidKeyError, ValueError, TypeError, KeyError):
        return None
    return public if isinstance(public, RSAPublicKey) else None


class LoginTokens:
    """로그인 토큰을 계약의 "토큰을 확인하는 방법"의 순서대로 확인한다."""

    def __init__(self, issuer: str, keys: KeySet) -> None:
        self._issuer = issuer
        self._keys = keys

    async def caller(self, headers: Headers) -> Caller:
        try:
            return self._read(await self._verified(headers.getlist("Authorization")))
        except Rejected as rejected:
            logger.warning("identity.rejected", extra={"reason": rejected.reason})
        except KeysUnavailable:
            logger.error("identity.unavailable")
            raise Problem("identity_unavailable") from None
        raise Problem("invalid_token", "Authorization 헤더에 맞는 로그인 토큰이 필요하다")

    async def _verified(self, values: list[str]) -> dict[str, Any]:
        """1~3번. 서명이 맞는 토큰의 클레임."""
        if not values:
            raise Rejected("missing")
        if len(values) != 1 or not re.fullmatch(f"Bearer {JWT}", values[0]):
            raise Rejected("malformed")
        token = values[0].removeprefix("Bearer ")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError:
            raise Rejected("malformed") from None
        if header.get("alg") != ALGORITHM:
            raise Rejected("algorithm")
        key = await self._keys.find(header["kid"]) if "kid" in header else None
        if key is None:
            raise Rejected("signature")
        try:
            # 서명만 맡긴다. 클레임은 _read가 계약의 순서대로 본다.
            return jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                options={
                    "verify_signature": True,
                    "verify_exp": False,
                    "verify_nbf": False,
                    "verify_iat": False,
                    "verify_aud": False,
                    "verify_iss": False,
                    "verify_sub": False,
                    "verify_jti": False,
                },
            )
        except jwt.InvalidSignatureError:
            raise Rejected("signature") from None
        except jwt.InvalidTokenError:
            raise Rejected("malformed") from None

    def _read(self, claims: dict[str, Any]) -> Caller:
        """4~10번."""
        if claims.get("iss") != self._issuer:
            raise Rejected("issuer")
        issued_at, expires_at = claims.get("iat"), claims.get("exp")
        if type(issued_at) is not int or type(expires_at) is not int:  # bool도 아니다
            raise Rejected("claims")
        if time.time() >= expires_at:
            raise Rejected("expired")
        if (
            expires_at - issued_at > MAX_LIFETIME_SECONDS
            # 빼지 않고 견준다. 아주 큰 정수를 실수로 바꾸면 넘친다.
            or issued_at > time.time() + MAX_AHEAD_SECONDS
            or claims.get("typ") != "Bearer"
        ):
            raise Rejected("claims")
        audience = claims.get("aud")
        audiences = [audience] if isinstance(audience, str) else audience
        if not isinstance(audiences, list) or not _all_match(audiences, r"(?s:.+)"):
            raise Rejected("audience")
        if AUDIENCE not in audiences:
            raise Rejected("audience")
        if claims.get("azp") != CLIENT:
            raise Rejected("client")
        name = claims.get("preferred_username")
        if not isinstance(name, str) or not re.fullmatch(IDENTIFIER, name):
            raise Rejected("username")
        # Keycloak은 빈 것을 싣지 않는다. 없는 것만 빈 목록이고 null은 틀린 형식이다.
        roles, owns = claims.get("aiagenthub_roles", []), claims.get("aiagenthub_owns", [])
        if not _all_match(roles, ROLE, MAX_ROLES) or not _all_match(owns, OWNED, MAX_OWNS):
            raise Rejected("attributes")
        return Caller(name, Login(Grants(tuple(roles), tuple(owns)), expires_at))


def _all_match(values: Any, pattern: str, limit: int | None = None) -> bool:
    """글자열의 목록이고 하나하나가 값 전체로 형식에 맞나."""
    return (
        isinstance(values, list)
        and (limit is None or len(values) <= limit)
        and all(isinstance(value, str) and re.fullmatch(pattern, value) for value in values)
    )
