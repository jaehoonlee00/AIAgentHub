import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from http.cookiejar import DefaultCookiePolicy
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from aiagenthub_console.app import Console, open_client
from aiagenthub_console.config import Settings
from aiagenthub_console.logs import JsonFormatter
from aiagenthub_console.server import Server
from aiagenthub_console.web import Web
from jsonschema import Draft202012Validator

from .fakes import FakeKeycloak, FakeService, address, listen, quiet, running

ROOT = Path(__file__).resolve().parents[4]
OPENAPI = yaml.safe_load((ROOT / "contracts/console/openapi.yaml").read_text("utf-8"))
INDEX = b"<!doctype html><script src=/assets/a-12345678.js></script>"
SESSION_ID = "0b0e3a52-3a0f-4c56-9f0e-2f6f5f1f9a11"
REQUEST_ID = "TRQ-7K2M9QXA"


@dataclass
class Browser:
    """쿠키 상자 하나. 리다이렉트를 따라가지 않고, 브라우저가 스스로 붙이는 헤더를 붙인다."""

    client: httpx.AsyncClient
    origin: str
    keycloak: FakeKeycloak
    page_key: str = ""
    cookies: dict[str, str] = field(default_factory=dict)
    answers: list[httpx.Response] = field(default_factory=list)

    async def send(self, method: str, path: str, **options: Any) -> httpx.Response:
        """options의 headers에서 None인 것은 뺀다."""
        answer = await self.client.send(self.request(method, path, **options))
        self._keep(answer)
        return answer

    def request(self, method: str, path: str, **options: Any) -> httpx.Request:
        headers = {
            "Host": self.origin.removeprefix("http://"),
            "Cookie": "; ".join(f"{name}={value}" for name, value in self.cookies.items()),
            "Sec-Fetch-Site": "same-origin",
            "X-Console": self.page_key,
        }
        if method != "GET":
            headers["Origin"] = self.origin
        headers |= options.pop("headers", {})
        kept = {name: value for name, value in headers.items() if value}
        return self.client.build_request(method, path, headers=kept, **options)

    def _keep(self, answer: httpx.Response) -> None:
        self.answers.append(answer)
        for line in answer.headers.get_list("set-cookie"):
            name, _, value = line.split(";")[0].partition("=")
            assert "HttpOnly" in line and "SameSite=lax" in line and "Domain" not in line
            if "Max-Age=0" in line:
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = value
                self.keycloak.secrets.add(value)

    async def through_keycloak(self, answer: httpx.Response) -> httpx.Response:
        """Keycloak으로 가라는 답을 따라가 콘솔로 돌아온다."""
        assert answer.status_code == 303
        back = self.keycloak.authorize(answer.headers["location"])
        assert back.startswith(f"{self.origin}/callback?")
        return await self.send("GET", back.removeprefix(self.origin))

    async def log_in(self, user: str = "lead-park", target: str | None = None) -> httpx.Response:
        """사람이 비밀번호를 넣고 로그인을 마친다. 마지막 답을 준다."""
        self.keycloak.user, self.keycloak.sid = user, secrets.token_hex(8)
        params = {} if target is None else {"next": target}
        first = await self.through_keycloak(await self.send("GET", "/login", params=params))
        return await self.through_keycloak(first)

    async def open_page(self) -> None:
        answer = await self.send("GET", "/me")
        assert answer.status_code == 200, answer.text
        self.page_key = answer.json()["page_key"]
        self.keycloak.secrets.add(self.page_key)


class Logs(logging.Handler):
    """프로세스의 표준 출력에 나갈 줄을 모은다."""

    def __init__(self) -> None:
        super().__init__(logging.NOTSET)
        self.setFormatter(JsonFormatter("console"))
        self.lines: list[str] = []
        self.events: list[tuple[str, str | None]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))
        self.events.append((record.getMessage(), getattr(record, "reason", None)))

    def reasons(self, event: str) -> list[str | None]:
        return [reason for name, reason in self.events if name == event]


@dataclass
class World:
    """한 루프에서 도는 콘솔의 서버, 가짜 Keycloak, 가짜 서비스 둘."""

    console: Console
    origin: str
    keycloak: FakeKeycloak
    api: FakeService
    desk: FakeService
    logs: Logs
    browsers: list[Browser] = field(default_factory=list)
    closing: AsyncExitStack[Any] = field(default_factory=AsyncExitStack)

    async def browser(self) -> Browser:
        client = httpx.AsyncClient(base_url=self.origin, timeout=20, trust_env=False)
        # 쿠키는 Browser가 직접 다룬다.
        client.cookies.jar.set_policy(DefaultCookiePolicy(allowed_domains=[]))
        opened = Browser(await self.closing.enter_async_context(client), self.origin, self.keycloak)
        self.browsers.append(opened)
        return opened

    async def logged_in(self, user: str = "lead-park") -> Browser:
        browser = await self.browser()
        answer = await browser.log_in(user)
        assert (answer.status_code, answer.headers["location"]) == (303, "/")
        await browser.open_page()
        return browser

    def relayed(self) -> int:
        return len(self.api.received) + len(self.desk.received)


def check_problem(answer: httpx.Response, status: int, code: str) -> None:
    assert (answer.status_code, answer.json().get("code")) == (status, code), answer.text
    assert answer.headers["content-type"] == "application/problem+json"
    schema = {"$ref": "#/components/schemas/Problem", "components": OPENAPI["components"]}
    Draft202012Validator(schema).validate(answer.json())
    assert answer.json()["status"] == status


@pytest.fixture
async def world() -> AsyncIterator[World]:
    keycloak, api, desk = FakeKeycloak(), FakeService(), FakeService()
    logs = Logs()
    root = logging.getLogger()
    own = logging.getLogger("aiagenthub_console")
    before = own.level
    root.addHandler(logs)
    own.setLevel(logging.INFO)
    web = Web(INDEX, {"a-12345678.js": (b"1", "text/javascript; charset=utf-8")})
    sockets = [listen() for _ in range(4)]
    backchannel, api_url, desk_url, _ = (address(listener) for listener in sockets)
    origin = f"http://localhost:{sockets[3].getsockname()[1]}"
    issuer = "http://127.0.0.1:18080/realms/aiagenthub"
    realm = f"{backchannel}/realms/aiagenthub"
    async with open_client() as http:
        console = Console(Settings(origin, issuer, realm, api_url, desk_url, web), http)
        servers = [*(quiet(fake.app) for fake in (keycloak, api, desk)), Server(console)]
        async with running(*zip(servers, sockets, strict=True)):
            opened = World(console, origin, keycloak, api, desk, logs)
            async with opened.closing:
                yield opened
    root.removeHandler(logs)
    own.setLevel(before)
    # 어느 시험에서든 비밀과 사람의 이름이 로그에 없고, 토큰과 코드가 답에 없다.
    written = "\n".join(logs.lines)
    for hidden in keycloak.secrets | {"lead-park", "fin-kim", "lead-choi"}:
        assert hidden not in written
    tokens = set(keycloak.refreshable) | {s for s in keycloak.secrets if s.count(".") == 2}
    for browser in opened.browsers:
        for answer in browser.answers:
            shown = f"{answer.headers}{getattr(answer, '_content', b'')}"
            assert not [token for token in tokens if token in shown]
