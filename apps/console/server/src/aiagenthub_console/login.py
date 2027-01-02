"""한 번의 로그인으로 두 클라이언트의 인가 코드 흐름을 잇는다(ADR-T128-01)."""

import asyncio
import logging
import secrets
from dataclasses import dataclass

from .keycloak import SIDES, Keycloak, NoAnswer, Refused, Side, Tokens, WrongToken
from .sessions import Session, Sessions

logger = logging.getLogger("aiagenthub_console.login")

MAX_LOGINS = 1000
LOGIN_SECONDS = 10 * 60
MAX_CODE = 2000


class LoginFailed(Exception):
    """세션을 만들지 않았다. status는 고정 화면의 상태, reason은 로그에만 남는다."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


@dataclass(eq=False, repr=False)
class _Started:
    browser: str  # console_login
    verifier: str
    target: str  # 로그인한 뒤 열 화면
    first: Tokens | None  # 둘째 클라이언트의 차례면 첫째의 토큰
    expiry: asyncio.TimerHandle  # 시간이 지나면 지운다. 첫째의 토큰도 함께 사라진다


class Logins:
    def __init__(self, keycloak: Keycloak, sessions: Sessions) -> None:
        self._keycloak = keycloak
        self._sessions = sessions
        self._started: dict[str, _Started] = {}  # state -> 시작한 것. 오래된 것이 앞이다

    def start(self, target: str) -> tuple[str, str]:
        """(보낼 주소, console_login)"""
        browser = secrets.token_urlsafe(32)
        return self._send("api", browser, target, None), browser

    async def finish(
        self, state: str, code: str, browsers: list[str], before: list[str]
    ) -> str | tuple[Session, str]:
        """돌아온 코드를 받는다. 더 보낼 주소나, 새 세션과 열 화면을 돌려준다.

        browsers와 before는 요청에 실려 온 console_login과 console_session의 값 모두다.
        """
        started = self._forget(state)
        if started is None:
            raise LoginFailed(400, "unknown_state")
        if len(browsers) != 1 or not _same(browsers[0], started.browser):
            # 둘째 차례여도 첫째 토큰을 로그아웃하지 않고 버린다. 다른 탭에서 새로 시작한
            # 로그인이 같은 Keycloak 로그인을 쓰고 있다.
            raise LoginFailed(400, "other_browser")
        received: dict[Side, Tokens] = {}
        if started.first is not None:
            received["api"] = started.first
        try:
            return await self._take(started, code, before, received)
        except LoginFailed:
            if received:
                await self._keycloak.logout(received)
            raise

    async def _take(
        self, started: _Started, code: str, before: list[str], received: dict[Side, Tokens]
    ) -> str | tuple[Session, str]:
        side: Side = "api" if started.first is None else "desk"
        if not code or len(code) > MAX_CODE:
            raise LoginFailed(401, "denied")
        # 새 사람이 비밀번호를 넣었다. 뒤가 실패해도 앞사람의 화면이 나오지 않게 먼저 끊는다.
        for key in before:
            if (session := self._sessions.find(key)) is not None:
                self._sessions.end(session, "login")
        try:
            tokens = received[side] = await self._keycloak.exchange(side, code, started.verifier)
        except Refused:
            raise LoginFailed(401, "code_refused") from None
        except NoAnswer:
            raise LoginFailed(503, "identity_unavailable") from None
        try:
            tokens.check(side)
        except WrongToken:
            raise LoginFailed(401, "wrong_token") from None
        first = started.first
        if first is None:
            return self._send("desk", started.browser, started.target, tokens)
        if (first.user, first.sid) != (tokens.user, tokens.sid):
            raise LoginFailed(401, "different_person")
        logger.info("login.completed")
        return self._sessions.open({"api": first, "desk": tokens}), started.target

    def _send(self, side: Side, browser: str, target: str, first: Tokens | None) -> str:
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        while len(self._started) >= MAX_LOGINS:
            self._forget(next(iter(self._started)))
        expiry = asyncio.get_running_loop().call_later(LOGIN_SECONDS, self._forget, state)
        self._started[state] = _Started(browser, verifier, target, first, expiry)
        return self._keycloak.authorize_url(side, state, verifier, silent=side == SIDES[1])

    def _forget(self, state: str) -> _Started | None:
        started = self._started.pop(state, None)
        if started is not None:
            started.expiry.cancel()
        return started


def _same(given: str, held: str) -> bool:
    return secrets.compare_digest(given.encode("utf-8", "replace"), held.encode())
