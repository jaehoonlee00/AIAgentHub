"""Keycloak을 부르는 자리. 인가 주소를 만들고, 토큰을 받고, 갱신하고, 로그아웃한다.

토큰의 서명은 보지 않는다. 토큰 주소에서 직접 받은 것이고, 권한은 두 서비스가 확인한다.
여기서 보는 것은 잘못 이은 로그인을 찾으려는 것이다(contracts/console/README.md의 "로그인").
"""

import asyncio
import base64
import hashlib
import json
import logging
import re
import time
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

logger = logging.getLogger("aiagenthub_console.keycloak")

type Side = Literal["api", "desk"]
SIDES: tuple[Side, Side] = ("api", "desk")
# 쪽마다의 클라이언트(azp)와 대상(aud). contracts/identity/README.md의 표다.
CLIENTS: dict[Side, tuple[str, str]] = {
    "api": ("aiagenthub-chat", "aiagenthub-api"),
    "desk": ("aiagenthub-desk", "aiagenthub-approvals"),
}
ANSWER_SECONDS = 5.0
_USER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}", re.ASCII)


class Refused(Exception):
    """Keycloak이 거절했다. error는 OAuth의 오류 이름이다."""

    def __init__(self, error: object) -> None:
        super().__init__()
        self.error = error


class NoAnswer(Exception):
    """쓸 수 있는 답을 받지 못했다. 거절된 것이 아니다."""


class WrongToken(Exception):
    """받은 토큰의 클레임이 그 쪽의 것이 아니다."""


class Tokens:
    """한 클라이언트의 접근 토큰과 갱신 토큰. repr에 값이 나오지 않는다."""

    def __init__(self, access: str, refresh: str) -> None:
        self.access = access
        self.refresh = refresh
        self.user = ""
        self.sid = ""
        self.expires = 0

    def check(self, side: Side) -> None:
        """클레임을 읽어 채운다. 다르거나 없으면 WrongToken이다."""
        client, audience = CLIENTS[side]
        claims = _claims(self.access)
        named = claims.get("aud")
        audiences = named if isinstance(named, list) else [named]
        user, sid, expires = (claims.get(key) for key in ("preferred_username", "sid", "exp"))
        if claims.get("azp") != client or audience not in audiences:
            raise WrongToken
        if not isinstance(user, str) or not _USER.fullmatch(user):
            raise WrongToken
        if not isinstance(sid, str) or not sid or type(expires) is not int:
            raise WrongToken
        self.user, self.sid, self.expires = user, sid, expires

    def left(self) -> float:
        return self.expires - time.time()


def _claims(token: str) -> dict[str, Any]:
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError, RecursionError):
        raise WrongToken from None
    if not isinstance(claims, dict):
        raise WrongToken
    return claims


class Keycloak:
    def __init__(
        self, http: httpx.AsyncClient, issuer: str, backchannel: str, callback: str
    ) -> None:
        self._http = http
        self._issuer = issuer
        self._backchannel = backchannel
        self._callback = callback

    def authorize_url(self, side: Side, state: str, verifier: str, *, silent: bool) -> str:
        """silent면 이미 있는 로그인으로만 받는다. 사람에게 묻지 않는다."""
        digest = hashlib.sha256(verifier.encode()).digest()
        query = {
            "response_type": "code",
            "client_id": CLIENTS[side][0],
            "redirect_uri": self._callback,
            "scope": "openid",
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        }
        if silent:
            query["prompt"] = "none"
        return f"{self._issuer}/protocol/openid-connect/auth?{urlencode(query)}"

    async def exchange(self, side: Side, code: str, verifier: str) -> Tokens:
        form = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier}
        return await self._tokens("code", side, form | {"redirect_uri": self._callback})

    async def refresh(self, side: Side, tokens: Tokens) -> Tokens:
        form = {"grant_type": "refresh_token", "refresh_token": tokens.refresh}
        return await self._tokens("refresh", side, form)

    async def logout(self, held: dict[Side, Tokens]) -> bool:
        """Keycloak의 로그인을 끝낸다. 두 클라이언트의 로그인은 하나라 한쪽만 되어도 끝난다."""

        async def one(side: Side, tokens: Tokens) -> bool:
            try:
                answer = await self._post("logout", side, {"refresh_token": tokens.refresh})
            except NoAnswer:
                return False
            if answer.is_success:
                return True
            logger.warning("keycloak.failed", extra={"step": "logout"})
            return False

        return any(await asyncio.gather(*(one(side, tokens) for side, tokens in held.items())))

    async def _tokens(self, step: str, side: Side, form: dict[str, str]) -> Tokens:
        answer = await self._post(step, side, form)
        try:
            body = answer.json()
        except (ValueError, RecursionError):
            body = None
        if isinstance(body, dict):
            if answer.is_client_error:
                raise Refused(body.get("error"))
            access, refresh = body.get("access_token"), body.get("refresh_token")
            if answer.status_code == 200 and isinstance(access, str) and isinstance(refresh, str):
                return Tokens(access, refresh)
        logger.warning("keycloak.failed", extra={"step": step})
        raise NoAnswer

    async def _post(self, step: str, side: Side, form: dict[str, str]) -> httpx.Response:
        path = "logout" if step == "logout" else "token"
        url = f"{self._backchannel}/protocol/openid-connect/{path}"
        try:
            async with asyncio.timeout(ANSWER_SECONDS):
                return await self._http.post(url, data={"client_id": CLIENTS[side][0]} | form)
        except (httpx.HTTPError, TimeoutError) as error:
            extra = {"step": step, "error_type": type(error).__name__}
            logger.warning("keycloak.failed", extra=extra)
            raise NoAnswer from None
