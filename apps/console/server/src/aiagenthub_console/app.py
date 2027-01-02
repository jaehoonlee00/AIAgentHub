"""요청 하나를 다루는 자리(contracts/console/README.md의 "요청을 받아들이는 규칙").

규칙을 차례로 보고, 걸리면 그 아래를 하지 않는다. 권한은 판정하지 않는다.
"""

import logging
import secrets
from collections.abc import Callable
from http.cookiejar import DefaultCookiePolicy
from typing import Any
from urllib.parse import urlsplit

import httpx
from starlette.datastructures import MutableHeaders
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import Message, Receive, Scope, Send

from . import relay, routes
from .config import Settings
from .keycloak import Keycloak
from .login import LOGIN_SECONDS, LoginFailed, Logins
from .problems import Problem, login_page, no_screen
from .relay import Call, Relay
from .routes import Route
from .sessions import Session, Sessions

logger = logging.getLogger("aiagenthub_console.app")

MAX_BODY_BYTES = 64 * 1024
SESSION_COOKIE = "console_session"
LOGIN_COOKIE = "console_login"
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def open_client() -> httpx.AsyncClient:
    """Keycloak과 두 서비스를 부르는 클라이언트. 사람 사이에 남는 것이 없어야 한다."""
    http = httpx.AsyncClient(
        # 환경 변수의 프록시를 타지 않고, 다른 곳으로 돌리는 답을 따라가지 않는다.
        trust_env=False,
        follow_redirects=False,
        # 답의 시간은 부르는 쪽이 잰다. read는 조각 사이의 시간이다.
        timeout=httpx.Timeout(relay.SILENCE_SECONDS, connect=relay.CONNECT_SECONDS, pool=None),
        # 연결을 다시 쓰지 않는다. 서비스가 막 닫은 연결로 보낸 승인이 "결과를 모름"이 된다.
        # 스트림이 연결을 하나씩 쥐므로 수를 묶지 않는다.
        limits=httpx.Limits(max_connections=None, max_keepalive_connections=0),
        headers={"Accept-Encoding": "identity", "User-Agent": "aiagenthub-console"},
    )
    # 답의 Set-Cookie를 담지 않는다. 담으면 다음 사람의 요청에 실린다.
    http.cookies.jar.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    return http


class Console:
    """ASGI 앱."""

    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self._settings = settings
        self._host = urlsplit(settings.origin).netloc.encode()
        self._origin = settings.origin.encode()
        self._secure = settings.origin.startswith("https:")
        self._upstream = {"api": settings.api, "desk": settings.desk}
        self._keycloak = Keycloak(
            http, settings.issuer, settings.backchannel, f"{settings.origin}/callback"
        )
        self.sessions = Sessions(self._keycloak)
        self._logins = Logins(self._keycloak, self.sessions)
        self.relay = Relay(http)
        self._handlers: dict[str, Callable[..., Any]] = {
            "screen": self._screen,
            "asset": self._asset,
            "health": self._health,
            "login": self._login,
            "callback": self._callback,
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        assert scope["type"] == "http"
        started = False

        async def guarded(message: Message) -> None:
            """모든 답에 보안 헤더를 붙인다. 오류의 답도 여기를 지난다."""
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(raw=list(message.get("headers", [])))
                headers.update(HEADERS)
                headers.setdefault("Cache-Control", "no-store")
                message = {**message, "headers": headers.raw}
            await send(message)

        request = Request(scope, receive)
        try:
            await self._serve(request, scope, receive, guarded)
        except Problem as problem:
            if problem.reason is not None:
                logger.warning("relay.refused", extra={"reason": problem.reason})
            await problem.response()(scope, receive, guarded)
        except ClientDisconnect:
            return
        except Exception:
            # 답이 나간 뒤면 서버가 연결을 끊는다. 잘린 답이 온전한 것처럼 보이지 않는다.
            logger.exception("request.crashed")
            if not started:
                await Problem("internal_error").response()(scope, receive, guarded)

    async def _serve(self, request: Request, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope["raw_path"].decode("latin-1")
        # 1. Host
        if path != "/healthz" and _all(request, b"host") != [self._host]:
            raise Problem("invalid_request", "Host가 콘솔의 주소가 아니다", reason="host")
        # 2. 경로, 메서드, 번호
        route, numbers, methods = routes.find(request.method, path)
        if route is None:
            if not methods:
                raise Problem("not_found")
            raise Problem("method_not_allowed", headers={"Allow": ", ".join(methods)})
        if not routes.well_formed(numbers):
            if route.kind == "screen":
                await no_screen()(scope, receive, send)
                return
            if route.kind == "asset":
                raise Problem("not_found")
            raise Problem("invalid_request", "번호의 형식이 틀렸다")
        # 3. Origin
        if route.method == "POST" and _all(request, b"origin") != [self._origin]:
            raise Problem("not_from_console", reason="origin")
        handler = self._handlers.get(route.kind)
        if handler is not None:
            response = await handler(request, numbers)
            await response(scope, receive, send)
            return
        # 4. Sec-Fetch-Site
        if _all(request, b"sec-fetch-site") not in ([], [b"same-origin"]):
            raise Problem("not_from_console", reason="fetch_site")
        session = self._session(request, route)
        if route.kind == "me":
            await self.sessions.access(session, "api", route.margin)
            body = {"user": session.user, "page_key": session.page_key}
            await JSONResponse(body)(scope, receive, send)
            return
        # 6. 확인값
        given = _all(request, b"x-console")
        if len(given) != 1 or not secrets.compare_digest(given[0], session.page_key.encode()):
            raise Problem("page_outdated", reason="page_key")
        if route.kind == "logout":
            response = await self._logout(session)
            await response(scope, receive, send)
            return
        await self._relay(request, route, numbers, session, scope, receive, send)

    def _session(self, request: Request, route: Route) -> Session:
        # 5. 세션. 같은 이름의 쿠키가 둘이면 어느 것이 콘솔이 심은 것인지 모른다.
        keys = _cookies(request, SESSION_COOKIE)
        session = self.sessions.find(keys[0]) if len(keys) == 1 else None
        if session is None:
            # 로그인하지 않은 페이지가 /me부터 부르는 것은 늘 있는 일이라 남기지 않는다.
            quiet = route.kind == "me" and not keys
            raise Problem("login_required", reason=None if quiet else "session")
        return session

    async def _relay(
        self,
        request: Request,
        route: Route,
        numbers: dict[str, str],
        session: Session,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        body = await _body(request) if route.method == "POST" else b""
        given = request.query_params.multi_items()
        query: list[tuple[str, str | float | None]] = [
            (name, value) for name, value in given if name in route.query
        ]
        headers = [(name, values[0]) for name in relay.PASSED if (values := _all(request, name))]
        # 7. 접근 토큰. 이 뒤로 보낼 때까지 기다리는 것이 없다.
        token = await self.sessions.access(session, route.side, route.margin)
        call = Call(
            method=route.method,
            side=route.side,
            url=self._upstream[route.side] + route.upstream_path(numbers),
            query=httpx.QueryParams(query),
            headers=[*headers, (b"authorization", f"Bearer {token}".encode())],
            body=body,
            stream=route.stream,
        )
        pass_on = self.relay.read if route.method == "GET" else self.relay.change
        await pass_on(call, session, scope, receive, send)

    async def _screen(self, request: Request, numbers: dict[str, str]) -> Response:
        return Response(self._settings.web.index, media_type="text/html")

    async def _asset(self, request: Request, numbers: dict[str, str]) -> Response:
        found = self._settings.web.assets.get(numbers["name"])
        if found is None:
            raise Problem("not_found")
        content, kind = found
        cache = "public, max-age=31536000, immutable"
        return Response(content, headers={"Content-Type": kind, "Cache-Control": cache})

    async def _health(self, request: Request, numbers: dict[str, str]) -> Response:
        return Response()

    async def _login(self, request: Request, numbers: dict[str, str]) -> Response:
        target = _only(request, "next")
        address, browser = self._logins.start(target if routes.is_screen(target) else "/")
        response = RedirectResponse(address, 303)
        self._set_cookie(response, LOGIN_COOKIE, browser, "/callback", LOGIN_SECONDS)
        return response

    async def _callback(self, request: Request, numbers: dict[str, str]) -> Response:
        try:
            done = await self._logins.finish(
                _only(request, "state"),
                _only(request, "code"),
                _cookies(request, LOGIN_COOKIE),
                _cookies(request, SESSION_COOKIE),
            )
        except LoginFailed as failed:
            logger.warning("login.refused", extra={"reason": failed.reason})
            return login_page(failed.status)
        if isinstance(done, str):
            return RedirectResponse(done, 303)
        session, target = done
        response = RedirectResponse(target, 303)
        self._set_cookie(response, SESSION_COOKIE, session.key, "/")
        self._set_cookie(response, LOGIN_COOKIE, "", "/callback", 0)
        return response

    async def _logout(self, session: Session) -> Response:
        self.sessions.end_login(session.sid, "logout")
        ended = await self._keycloak.logout(session.tokens)
        response = JSONResponse({"keycloak": "ended" if ended else "unknown"})
        self._set_cookie(response, SESSION_COOKIE, "", "/", 0)
        return response

    def _set_cookie(
        self, response: Response, name: str, value: str, path: str, age: int | None = None
    ) -> None:
        # Strict면 Keycloak에서 돌아오는 이동에 실리지 않는다(ADR-T128-02).
        response.set_cookie(
            name, value, max_age=age, path=path, httponly=True, samesite="lax", secure=self._secure
        )


def _all(request: Request, name: bytes) -> list[bytes]:
    return [value for key, value in request.headers.raw if key == name]


def _only(request: Request, name: str) -> str:
    """질의 인자 하나. 없거나 둘 이상이면 빈 글이다."""
    values = request.query_params.getlist(name)
    return values[0] if len(values) == 1 else ""


def _cookies(request: Request, name: str) -> list[str]:
    """그 이름의 쿠키 모두. 표준 해석기는 같은 이름 가운데 하나만 준다."""
    pairs = b";".join(_all(request, b"cookie")).decode("latin-1").split(";")
    split = (pair.partition("=") for pair in pairs)
    return [value.strip() for key, _, value in split if key.strip() == name]


async def _body(request: Request) -> bytes:
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY_BYTES:
            raise Problem("invalid_request", "본문이 너무 크다")
    return bytes(raw)
