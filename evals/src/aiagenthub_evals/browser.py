"""진짜 브라우저(Chromium)로 콘솔을 쓰는 사람. 브라우저 시험의 도구다(docs/prd/prd-m4.md 5절).

사람마다 창(Window)을 따로 연다. 창끼리는 쿠키가 섞이지 않고, 한 창의 탭끼리는 나눠 쓴다.
playwright는 저장소의 개발용 의존성이라 가짜 서버를 띄우는 이미지에는 없다. 거기서 쓰는 모듈은
이 파일을 불러오지 않는다.

비밀이 새는 자리가 셋 있다.
- playwright의 오류 글에는 연 주소가 질의(로그인하는 동안의 코드와 state)까지, 채운 값이 그대로
  적힌다.
  로그인은 여기서만 하고 오류를 잇지 않는다. 그 밖의 실패는 Browsers.scrub이 출력에서 지운다.
- 주소를 찍을 때는 page.url이 아니라 Window.address를 쓴다. 질의가 없다.
- 실패한 화면의 그림은 글에 아는 비밀이 없을 때만 남긴다(Browsers.keep_pictures).

브라우저의 일은 브라우저를 연 스레드에서만 부른다. time.sleep으로 기다리는 동안에는 아래의 목록
(sent, messages)에 새것이 쌓이지 않는다. 읽을 때 밀린 것을 받는다.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from playwright.sync_api import Browser, BrowserContext, ConsoleMessage, Error, Page, Request

from aiagenthub_evals.keycloak import Keycloak
from aiagenthub_evals.logs import MIN_SECRET_LENGTH
from aiagenthub_evals.secret import HIDDEN, Secret, reveal

TIMEOUT_MS = 15_000
PERSON = "header .person bdi"  # 로그인한 사람의 이름이 보이는 자리
# 글 안의 질의 인자. 주소 전체가 아니어도(/callback?code=…) 잡는다.
QUERY = re.compile(r"\?[\w.%~+-]+=[^\s\"'<>`]*")
# 로그인하는 동안 주소의 질의에 실리는 것 가운데 비밀인 것
SECRET_QUERY = {"code", "state", "session_code", "session_state", "code_challenge"}
# 화면에 보이는 글. 적는 칸의 값도 보인다. 비밀번호 칸은 점으로 그려진다.
SHOWN_TEXT = """() => [
  document.documentElement?.innerText ?? "",
  ...[...document.querySelectorAll("input:not([type=password]), textarea")].map((e) => e.value),
].join("\\n")"""


def without_queries(text: str) -> str:
    """글 안의 주소에서 질의 인자를 지운다."""
    return QUERY.sub("?…", text)


def hide(text: str, secrets: Iterable[Secret]) -> str:
    """글에서 비밀을 가린다. 잘려서 일부만 찍힌 것도 MIN_SECRET_LENGTH 글자가 이어지면 가린다."""
    size = MIN_SECRET_LENGTH
    values = [secret.reveal() for secret in secrets]
    pieces = {value[at : at + size] for value in values for at in range(len(value) - size + 1)}
    shown, at, end = [], 0, 0  # end는 지금까지 본 비밀 조각이 끝나는 자리
    while at < len(text):
        if text[at : at + size] in pieces:
            if at >= end:
                shown.append(HIDDEN)
            end = at + size
        if at >= end:
            shown.append(text[at])
        at += 1
    return "".join(shown)


@dataclass
class Sent:
    """브라우저가 보낸 요청 하나. 질의 인자는 이름만 있다."""

    method: str
    origin: str
    path: str
    query: tuple[str, ...]
    status: int | None = None  # 답을 받지 못했거나 아직이면 None
    failure: str | None = None  # 보내지 못했거나 끊긴 까닭


@dataclass(frozen=True)
class Reply:
    """화면을 거치지 않고 콘솔을 부른 답."""

    status: int
    body: Any = field(repr=False)

    @property
    def code(self) -> str | None:
        return self.body.get("code") if isinstance(self.body, dict) else None


class Window:
    """쿠키를 따로 쓰는 창 하나. page가 첫 탭이다."""

    def __init__(self, context: BrowserContext, origin: str, keycloak: Keycloak) -> None:
        self.context, self.origin = context, origin
        self._keycloak = keycloak
        self._sent: dict[Request, Sent] = {}
        self._messages: list[str] = []
        self._secrets: dict[str, set[str]] = {}
        self._page_key: str | None = None
        self._closed = False
        context.set_default_timeout(TIMEOUT_MS)
        context.on("request", self._on_request)
        context.on("response", lambda answer: self._finish(answer.request, status=answer.status))
        context.on("requestfailed", lambda r: self._finish(r, failure=r.failure or "끊김"))
        context.on("console", self._on_console)
        context.on("weberror", lambda e: self._messages.append(without_queries(f"{e.error}")))
        self.page = context.new_page()

    # --- 여는 것

    def go(self, path: str = "/", page: Page | None = None) -> None:
        """콘솔의 주소를 연다."""
        (page or self.page).goto(self.origin + path)

    def tab(self, path: str = "/") -> Page:
        """같은 창의 새 탭. 로그인을 나눠 쓴다."""
        page = self.context.new_page()
        self.go(path, page)
        return page

    def log_in(self, user: str, path: str = "/", page: Page | None = None) -> None:
        """콘솔의 path를 열고, 나온 로그인 화면에서 로그인한다."""
        self.go(path, page)
        self.sign_in(user, page)

    def sign_in(self, user: str, page: Page | None = None) -> None:
        """Keycloak의 로그인 화면을 채우고, 콘솔에 그 이름이 보일 때까지 기다린다."""
        page = page or self.page
        password = self._keycloak.password(user)
        problem = ""
        try:
            page.locator("#username").fill(user)
            page.locator("#password").fill(password.reveal())
            page.locator("#kc-login").click()
            page.locator(PERSON).get_by_text(user, exact=True).wait_for()
        except Error as error:
            problem = type(error).__name__  # 오류의 글에는 비밀번호와 코드가 있을 수 있다
        self.secrets()  # 로그인하며 받은 쿠키를 적어 둔다
        if problem:
            raise RuntimeError(
                f"{user}(으)로 로그인하지 못했다: {problem}, {self.address_of(page)}"
            )

    # --- 읽는 것

    def text(self, page: Page | None = None) -> str:
        """화면에 보이는 글."""
        return (page or self.page).locator("body").inner_text()

    def person(self, page: Page | None = None) -> str:
        """화면에 로그인했다고 나온 사람."""
        return (page or self.page).locator(PERSON).inner_text()

    @property
    def address(self) -> str:
        """지금의 주소. 질의 인자는 뺐다."""
        return self.address_of(self.page)

    @staticmethod
    def address_of(page: Page) -> str:
        return page.url.partition("?")[0]

    @property
    def sent(self) -> list[Sent]:
        """이 창이 보낸 요청 전부. 다른 출처로 간 것과 보내지 못한 것도 있다."""
        self._catch_up()
        return list(self._sent.values())

    def sent_to(self, method: str, path: str) -> list[Sent]:
        """콘솔의 이 경로로 보낸 것."""
        return [s for s in self.sent if (s.origin, s.method, s.path) == (self.origin, method, path)]

    @property
    def messages(self) -> list[str]:
        """브라우저의 콘솔에 남은 것과 잡히지 않은 오류. 스크립트와 CSP의 오류가 여기에 있다."""
        self._catch_up()
        return list(self._messages)

    def cookies(self) -> dict[str, Secret]:
        """지금 이 창이 가진 쿠키. 콘솔의 것과 Keycloak의 것이 함께 있다."""
        return {c.get("name", ""): Secret(c.get("value", "")) for c in self.context.cookies()}

    def secrets(self) -> dict[str, list[Secret]]:
        """이 창을 지나간 비밀. 쿠키, 인가 코드, state, 확인값이다. 바뀌기 전의 값도 있다."""
        if not self._closed:
            try:
                self._catch_up()
                for name, value in self.cookies().items():
                    self._keep(f"쿠키 {name}", value.reveal())
            except Error:
                pass  # 브라우저가 죽었다. 그때까지 본 것을 준다
        return {name: [Secret(v) for v in sorted(vs)] for name, vs in self._secrets.items()}

    def close(self) -> None:
        """창을 닫는다. 지나간 비밀은 닫은 뒤에도 secrets()가 준다."""
        self.secrets()
        self._closed = True
        self.context.close()

    # --- 화면을 거치지 않는 것

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        headers: Mapping[str, str | Secret | None] | None = None,
    ) -> Reply:
        """이 창의 쿠키로 콘솔을 바로 부른다. 화면이 싣는 Origin과 확인값(X-Console)을 함께 싣는다.

        headers는 그 위에 덮는다. None이면 그 헤더를 뺀다. 확인값은 화면이 마지막으로 보낸 것이다.
        """
        self._catch_up()
        given: dict[str, str | Secret | None] = {"Origin": self.origin}
        if self._page_key is not None:
            given["X-Console"] = Secret(self._page_key)
        given |= headers or {}
        problem = ""
        try:
            answer = self.context.request.fetch(
                self.origin + path,
                method=method,
                headers={n: reveal(v) for n, v in given.items() if v is not None},
                data=body,
                max_redirects=0,
            )
            status, text = answer.status, answer.text()
        except Error as error:
            problem = type(error).__name__  # 오류의 글에는 보낸 헤더와 쿠키가 모두 있다
        if problem:
            raise RuntimeError(
                f"콘솔이 {method} {path.partition('?')[0]}에 답하지 않았다: {problem}"
            )
        try:
            return Reply(status, json.loads(text))
        except ValueError:
            return Reply(status, text)

    # --- 적어 두는 것

    def _on_request(self, request: Request) -> None:
        address = urlsplit(request.url)
        query = parse_qsl(address.query, keep_blank_values=True)
        origin = f"{address.scheme}://{address.netloc}"
        names = tuple(name for name, _ in query)
        self._sent[request] = Sent(request.method, origin, address.path, names)
        for name, value in query:
            if name in SECRET_QUERY:
                self._keep(name, value)
        key = request.headers.get("x-console")
        if key and origin == self.origin:
            self._page_key = key
            self._keep("확인값", key)

    def _finish(
        self, request: Request, status: int | None = None, failure: str | None = None
    ) -> None:
        if kept := self._sent.get(request):
            kept.status = kept.status if status is None else status
            kept.failure = failure

    def _on_console(self, message: ConsoleMessage) -> None:
        self._messages.append(without_queries(f"{message.type}: {message.text}"))

    def _keep(self, name: str, value: str) -> None:
        if len(value) >= MIN_SECRET_LENGTH:
            self._secrets.setdefault(name, set()).add(value)

    def _catch_up(self) -> None:
        """밀린 사건을 받는다."""
        if not self._closed and self.context.pages:
            self.context.pages[0].wait_for_timeout(1)


class Browsers:
    """한 시험이 여는 창들."""

    def __init__(self, browser: Browser, origin: str, keycloak: Keycloak) -> None:
        self._browser, self._origin, self._keycloak = browser, origin, keycloak
        self._opened: list[tuple[str, Window]] = []

    def open(self, user: str | None = None, path: str = "/") -> Window:
        """새 창을 연다. user를 주면 콘솔의 path를 열어 로그인하고, 주지 않으면 빈 탭이다."""
        context = self._browser.new_context(locale="ko-KR", timezone_id="Asia/Seoul")
        window = Window(context, self._origin, self._keycloak)
        self._opened.append((user or "no-login", window))
        if user is not None:
            window.log_in(user, path)
        return window

    def close(self) -> None:
        for _, window in self._opened:
            window.close()

    def secrets(self) -> list[Secret]:
        """시험의 출력과 그림에 있으면 안 되는 값. 창을 지나간 것과 모든 사람의 비밀번호다."""
        passed = [v for _, window in self._opened for vs in window.secrets().values() for v in vs]
        return [*passed, *self._keycloak.passwords()]

    def scrub(self, text: str) -> str:
        """글에서 아는 비밀과 주소의 질의 인자를 지운다."""
        return without_queries(hide(text, self.secrets()))

    def keep_pictures(self, directory: Path, name: str) -> list[str]:
        """열린 탭마다 지금의 화면을 그림으로 남기고, 남긴 것과 남기지 않은 까닭을 알려 준다."""
        directory.mkdir(parents=True, exist_ok=True)
        secrets, told = self.secrets(), []
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
        for number, (user, window) in enumerate(self._opened, 1):
            for tab, page in enumerate(window.context.pages, 1):
                file = directory / f"{safe}-{number}-{user}-{tab}.png"
                try:
                    shown = "\n".join(frame.evaluate(SHOWN_TEXT) for frame in page.frames)
                    if hide(shown, secrets) != shown:
                        told.append(f"{file.name}: 화면에 비밀이 있어 남기지 않았다")
                        continue
                    page.screenshot(path=file, mask=[page.locator("input[type=password]")])
                    told.append(file.name)
                except Error as error:
                    told.append(f"{file.name}: 그리지 못했다({type(error).__name__})")
        return told
