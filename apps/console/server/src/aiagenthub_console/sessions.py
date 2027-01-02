"""콘솔의 세션과 토큰의 갱신(contracts/console/README.md의 "갱신"과 "로그아웃").

모두 메모리에만 있다. 프로세스가 끝나면 사라진다.
"""

import asyncio
import logging
import secrets
import time

from .keycloak import SIDES, Keycloak, NoAnswer, Refused, Side, Tokens, WrongToken
from .problems import Problem

logger = logging.getLogger("aiagenthub_console.sessions")

MAX_SESSIONS = 500
SESSION_SECONDS = 10 * 60 * 60
MARGIN_SECONDS = 30  # 이만큼 남지 않았으면 넘기기 전에 갱신한다
RUN_MARGIN_SECONDS = 240  # 실행을 시작하는 요청
USABLE_SECONDS = 5  # 갱신의 답이 없을 때, 이만큼은 남은 토큰만 쓴다
RETRY_SECONDS = 30  # 답을 받지 못한 쪽을 다시 갱신해 보는 사이


class Session:
    """로그인 하나. 값이 repr에 나오지 않게 dataclass로 두지 않는다."""

    def __init__(self, tokens: dict[Side, Tokens]) -> None:
        self.key = secrets.token_urlsafe(32)  # console_session
        self.page_key = secrets.token_urlsafe(32)  # X-Console
        self.tokens = tokens
        self.user = tokens["api"].user
        self.sid = tokens["api"].sid
        self.ended = asyncio.Event()
        self.reason = ""  # 끊은 까닭
        self.expiry: asyncio.TimerHandle | None = None
        self.renewing: asyncio.Task[None] | None = None
        self.behind = False  # 지난 갱신에서 답을 받지 못한 쪽이 있다
        self.tried = 0.0  # 지난 갱신이 끝난 때


class Sessions:
    def __init__(self, keycloak: Keycloak) -> None:
        self._keycloak = keycloak
        self._held: dict[str, Session] = {}  # 오래된 것이 앞이다
        self._tasks: set[asyncio.Task[None]] = set()

    def find(self, key: str) -> Session | None:
        return self._held.get(key)

    def open(self, tokens: dict[Side, Tokens]) -> Session:
        session = Session(tokens)
        self.end_login(session.sid, "login")
        while len(self._held) >= MAX_SESSIONS:
            self.end(next(iter(self._held.values())), "too_many")
        self._held[session.key] = session
        loop = asyncio.get_running_loop()
        session.expiry = loop.call_later(SESSION_SECONDS, self.end, session, "expired")
        return session

    def end(self, session: Session, reason: str) -> None:
        """끊는다. 이 세션의 스트림과 조회는 ended를 보고 스스로 닫는다."""
        if session.ended.is_set():
            return
        self._held.pop(session.key, None)
        if session.expiry is not None:
            session.expiry.cancel()
        session.reason = reason
        session.ended.set()
        logger.info("session.ended", extra={"reason": reason})

    def end_login(self, sid: str, reason: str) -> None:
        """같은 Keycloak 로그인에서 나온 세션을 모두 끊는다."""
        for session in [held for held in self._held.values() if held.sid == sid]:
            self.end(session, reason)

    async def access(self, session: Session, side: Side, margin: float) -> str:
        """넘길 때 쓸 접근 토큰. 돌려준 뒤 기다리지 않고 바로 써야 한다."""
        overdue = session.behind and time.monotonic() - session.tried >= RETRY_SECONDS
        if overdue or session.tokens[side].left() < margin:
            await self._renew(session)
        if session.ended.is_set():
            raise Problem("login_required", reason="login_ended")
        tokens = session.tokens[side]
        if tokens.left() < USABLE_SECONDS:
            raise Problem("identity_unavailable", reason="identity_unavailable")
        return tokens.access

    async def _renew(self, session: Session) -> None:
        """세션마다 한 번에 하나만 갱신한다. 함께 온 요청은 도는 것을 기다린다."""
        task = session.renewing
        if task is None:
            task = session.renewing = asyncio.create_task(self._renew_both(session))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        over = asyncio.create_task(session.ended.wait())
        try:
            await asyncio.wait({task, over}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            over.cancel()
        if task.done():
            task.result()

    async def _renew_both(self, session: Session) -> None:
        """한쪽만 갱신하면 쓰지 않은 쪽의 갱신 토큰이 먼저 늙는다. 그래서 늘 함께 한다."""
        try:
            answers = await asyncio.gather(
                *(self._keycloak.refresh(side, session.tokens[side]) for side in SIDES),
                return_exceptions=True,
            )
            renewed: dict[Side, Tokens] = {}
            refused = False
            for side, answer in zip(SIDES, answers, strict=True):
                if isinstance(answer, Tokens):
                    renewed[side] = answer
                elif isinstance(answer, Refused):
                    # 다른 까닭의 거절은 설정이 틀린 것이라 로그인이 끝났다고 하지 않는다.
                    refused = refused or answer.error == "invalid_grant"
                    if answer.error != "invalid_grant":
                        logger.warning("keycloak.failed", extra={"step": "refresh"})
                elif not isinstance(answer, NoAnswer):
                    raise answer
            if session.ended.is_set():
                # 새 로그인 때문에 끊긴 것이면 로그아웃하지 않는다. 같은 로그인의 새 세션이 죽는다.
                if session.reason == "logout" and renewed:
                    await self._keycloak.logout(renewed)
                return
            if refused:
                self.end(session, "login_ended")
                return
            try:
                for side, tokens in renewed.items():
                    tokens.check(side)
                    if (tokens.user, tokens.sid) != (session.user, session.sid):
                        raise WrongToken
            except WrongToken:
                self.end(session, "different_person")
                return
            session.tokens |= renewed
            session.behind = len(renewed) < len(SIDES)
            session.tried = time.monotonic()
        finally:
            session.renewing = None

    async def settle(self) -> None:
        """도는 갱신을 마친다. 프로세스를 끝낼 때 부른다."""
        if self._tasks:
            await asyncio.wait(self._tasks)
