"""가짜 Keycloak과 가짜 서비스. 시험과 같은 루프에서 진짜 HTTP로 답하고, 받은 것을 적는다."""

import asyncio
import base64
import hashlib
import json
import secrets
import socket
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

import uvicorn
from aiagenthub_console import server as server_module
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

AUDIENCES = {"aiagenthub-chat": "aiagenthub-api", "aiagenthub-desk": "aiagenthub-approvals"}


def listen() -> socket.socket:
    return server_module.listen("127.0.0.1", 0)


@asynccontextmanager
async def running(*servers: tuple[uvicorn.Server, socket.socket]) -> AsyncGenerator[None]:
    """시험의 루프에서 서버들을 띄우고, 함께 내린다(하나마다 0.1초를 쉰다)."""
    for server, listener in servers:
        server.config.load()
        server.lifespan = server.config.lifespan_class(server.config)
        await server.startup(sockets=[listener])
    try:
        yield
    finally:
        await asyncio.gather(*(server.shutdown([listener]) for server, listener in servers))


def address(listener: socket.socket) -> str:
    return f"http://127.0.0.1:{listener.getsockname()[1]}"


def quiet(app: Any) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        interface="asgi3",
        lifespan="off",
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=1,
    )
    return uvicorn.Server(config)


def encode(claims: dict[str, Any]) -> str:
    """서명이 가짜인 JWT. 콘솔은 서명을 보지 않는다."""

    def part(value: Any) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.{secrets.token_urlsafe(16)}"


@dataclass
class Grant:
    client: str
    challenge: str
    user: str
    sid: str


class FakeKeycloak:
    """인가 코드, PKCE, 갱신, 로그아웃. 코드는 한 번만 쓴다."""

    def __init__(self) -> None:
        self.user = "lead-park"  # 브라우저에서 로그인한 사람
        self.sid = secrets.token_hex(8)
        self.lifetime: dict[str, int] = {}  # 클라이언트마다 다음에 줄 접근 토큰의 수명
        self.claims: dict[str, dict[str, Any]] = {}  # 클라이언트마다 덮어쓸 클레임
        self.answers: dict[tuple[str, str], Callable[[], Response]] = {}  # (방식, 클라이언트)
        self.hold: asyncio.Event | None = None  # 있으면 갱신의 답을 이때까지 미룬다
        self.waiting = asyncio.Event()  # 미루고 있다
        self.codes: dict[str, Grant] = {}
        self.refreshable: dict[str, Grant] = {}
        self.ended: set[str] = set()  # 끝난 sid
        self.asked: list[tuple[str, str]] = []  # (방식, 클라이언트)
        self.logged_out: list[str] = []  # 로그아웃에 온 갱신 토큰
        self.secrets: set[str] = set()  # 내준 토큰과 코드

    def authorize(self, address: str) -> str:
        """브라우저가 로그인 화면을 지난 뒤 돌아갈 주소."""
        query = {key: value[0] for key, value in parse_qs(urlsplit(address).query).items()}
        assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
        back = f"{query['redirect_uri']}?state={query['state']}"
        if query.get("prompt") == "none" and self.sid in self.ended:
            return f"{back}&error=login_required"
        code = secrets.token_urlsafe(24)
        self.secrets |= {code, query["state"]}
        self.codes[code] = Grant(query["client_id"], query["code_challenge"], self.user, self.sid)
        return f"{back}&session_state=x&code={code}"

    def _issue(self, grant: Grant) -> Response:
        claims = {
            "azp": grant.client,
            "aud": [AUDIENCES[grant.client], "aiagenthub"],
            "preferred_username": grant.user,
            "sid": grant.sid,
            "exp": int(time.time()) + self.lifetime.get(grant.client, 290),
        }
        overrides = self.claims.get(grant.client, {})
        claims = {k: v for k, v in (claims | overrides).items() if v is not None}
        access, refresh = encode(claims), secrets.token_urlsafe(32)
        self.refreshable[refresh] = grant
        self.secrets |= {access, refresh}
        return JSONResponse({"access_token": access, "refresh_token": refresh})

    async def app(self, scope: Any, receive: Any, send: Any) -> None:
        request = Request(scope, receive)
        form = {key: value[0] for key, value in parse_qs((await request.body()).decode()).items()}
        await (await self._answer(request.url.path, form))(scope, receive, send)

    async def _answer(self, path: str, form: dict[str, str]) -> Response:
        client = form["client_id"]
        kind = "logout" if path.endswith("/logout") else form["grant_type"]
        self.asked.append((kind, client))
        if kind == "refresh_token" and self.hold is not None:
            self.waiting.set()
            await self.hold.wait()
        if (scripted := self.answers.get((kind, client))) is not None:
            return scripted()
        if kind == "logout":
            self.logged_out.append(form["refresh_token"])
            self.ended.add(self.refreshable[form["refresh_token"]].sid)
            return Response(status_code=204)
        if kind == "authorization_code":
            grant = self.codes.pop(form["code"], None)
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if grant is None or (grant.client, grant.challenge) != (client, challenge):
                return refused()
            return self._issue(grant)
        grant = self.refreshable.get(form["refresh_token"])
        if grant is None or grant.client != client or grant.sid in self.ended:
            return refused()
        return self._issue(grant)

    def refreshes(self) -> list[str]:
        return sorted(client for kind, client in self.asked if kind == "refresh_token")


def refused(error: str = "invalid_grant") -> Response:
    return JSONResponse({"error": error, "error_description": "Session not active"}, 400)


def broken() -> Response:
    return Response("bad gateway", 502)


@dataclass
class Received:
    method: str
    path: str
    query: str
    headers: list[tuple[str, str]]
    body: bytes

    def header(self, name: str) -> str | None:
        found = [value for key, value in self.headers if key == name]
        assert len(found) < 2
        return found[0] if found else None


class FakeService:
    """진입 API나 승인 창구. 받은 요청을 적고 정해 둔 답을 준다."""

    def __init__(self) -> None:
        self.received: list[Received] = []
        self.answer: Callable[[], Response] = lambda: JSONResponse({"ok": True})
        self.hold: asyncio.Event | None = None  # 있으면 답을 이때까지 미룬다
        self.arrived = asyncio.Event()
        self.finished: list[str] = []  # 끝까지 답한 경로
        self.dropped = asyncio.Event()  # 부른 쪽이 먼저 끊었다
        self.chunks: asyncio.Queue[bytes | None] = asyncio.Queue()  # 이벤트 스트림의 조각

    async def app(self, scope: Any, receive: Any, send: Any) -> None:
        request = Request(scope, receive)
        headers = [(k.decode(), v.decode("latin-1")) for k, v in request.headers.raw]
        path = scope["raw_path"].decode()
        query = scope["query_string"].decode()
        body = await request.body()
        self.received.append(Received(request.method, path, query, headers, body))
        self.arrived.set()
        if path.endswith("/events") and self.answer().status_code == 200:
            await StreamingResponse(self._events(), media_type="text/event-stream")(
                scope, receive, send
            )
            return
        if self.hold is not None:
            gone = asyncio.create_task(_disconnected(receive))
            held = asyncio.create_task(self.hold.wait())
            await asyncio.wait({gone, held}, return_when=asyncio.FIRST_COMPLETED)
            held.cancel()
            if gone.done():
                self.dropped.set()
                return
            gone.cancel()
        await self.answer()(scope, receive, send)
        self.finished.append(path)

    async def _events(self) -> AsyncIterator[bytes]:
        try:
            while (chunk := await self.chunks.get()) is not None:
                yield chunk
        finally:
            self.dropped.set()


async def _disconnected(receive: Any) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass
