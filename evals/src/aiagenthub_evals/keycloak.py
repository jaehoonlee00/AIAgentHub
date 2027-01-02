"""단계 2의 로그인 서버(Keycloak)를 시험에서 다룬다. 로그인하고, 사용자의 역할과 부서를 바꾼다.

약속은 contracts/identity/README.md에 있다. 토큰과 비밀번호는 받은 자리에서 Secret으로 감싼다
(aiagenthub_evals.secret). 로그인은 브라우저 없이 로그인 화면의 폼을 채워 인가 코드로 한다. 그
사이의 쿠키, 코드, 확인값도 감싼다. 쿠키가 있으면 비밀번호 없이 토큰이 나온다. 실패하면
상태만 알린다. HTTP 클라이언트의 프레임은 꺼낸 값을 들고 있어서 예외를 잇지 않는다.
"""

import base64
import hashlib
import html
import json
import re
import secrets
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

import httpx

from aiagenthub_evals.secret import Secret, bearer, lines_of, reveal

REALM = "aiagenthub"
ROLES_CLIENT = "aiagenthub"  # 역할만 담는 클라이언트
Client = Literal["chat", "desk"]  # chat의 토큰은 진입 API만, desk의 토큰은 승인 창구만 받는다
REUSE_SECONDS = 60.0  # 토큰은 290초를 산다. 실행이 끝날 때까지 남도록 앞의 60초에만 다시 쓴다


@dataclass(frozen=True)
class Person:
    """로그인 토큰에 실리는 사람의 역할과 책임지는 부서."""

    roles: tuple[str, ...] = ()
    owns: tuple[str, ...] = ()


class Keycloak:
    """console_port는 로그인한 뒤 돌아올 주소의 포트다. 영역을 띄울 때의 CONSOLE_PORT와 같아야 한다.

    그 주소를 열지 않고 답의 Location에서 코드를 읽는다. 콘솔이 떠 있지 않아도 된다.
    """

    def __init__(
        self, url: str, admin: Secret, passwords: Mapping[str, Secret], console_port: int
    ) -> None:
        self._http = httpx.Client(base_url=url, trust_env=False, timeout=30)
        self._callback = f"http://localhost:{console_port}/callback"
        self._admin, self._passwords = admin, dict(passwords)
        self._kept: dict[tuple[Client, str], tuple[float, Secret]] = {}
        self._before: dict[str, Person] = {}
        self._lifespan_before: int | None = None
        self._reuse = REUSE_SECONDS
        self.issued: list[Secret] = []  # login()이 받은 토큰 전부. 남은 기록에서 찾을 때 쓴다

    # --- 로그인

    def password(self, user: str) -> Secret:
        """로그인 화면에 넣을 비밀번호. 브라우저로 로그인할 때 쓴다."""
        return self._passwords[user]

    def passwords(self) -> list[Secret]:
        """합성 사용자 전부의 비밀번호. 남은 기록에서 찾을 때 쓴다."""
        return list(self._passwords.values())

    def login(self, user: str, client: Client = "chat") -> Secret:
        """새로 로그인해 받은 접근 토큰."""
        verifier = Secret(secrets.token_urlsafe(48))
        code = self._code(f"aiagenthub-{client}", user, self._passwords[user], verifier)
        form = {"grant_type": "authorization_code", "client_id": f"aiagenthub-{client}"}
        form |= {"redirect_uri": self._callback}
        token = self._token(REALM, form | {"code": code, "code_verifier": verifier})
        self.issued.append(token)
        return token

    def token(self, user: str, client: Client = "chat") -> Secret:
        """방금 받은 것이 있으면 그것을, 없으면 새로 로그인한 것을 준다."""
        at, token = self._kept.get((client, user), (float("-inf"), Secret("")))
        if time.monotonic() - at > self._reuse:
            at, token = time.monotonic(), self.login(user, client)
            self._kept[client, user] = at, token
        return token

    def claims(self, user: str) -> dict[str, list[str]]:
        """진입 API가 도구 토큰에 옮겨 싣는 두 클레임. 로그인 토큰에서 읽고, 없으면 빈 목록이다."""
        claims = read_claims(self.token(user))
        return {name: claims.get(f"aiagenthub_{name}", []) for name in ("roles", "owns")}

    def expired_token(self, user: str, client: Client = "chat") -> Secret:
        """이 영역의 키로 서명됐고 수명만 지난 토큰. 영역의 수명을 잠깐 1초로 줄여 받는다."""
        before = self._manage("GET", "")["accessTokenLifespan"]
        try:
            self._manage("PUT", "", {"accessTokenLifespan": 1})
            token = self.login(user, client)
        finally:
            self._manage("PUT", "", {"accessTokenLifespan": before})
        time.sleep(2)
        return token

    def foreign_token(self) -> Secret:
        """같은 Keycloak의 다른 영역(master)이 낸 토큰. 발급자와 서명 키가 우리 것이 아니다.

        관리자의 진짜 토큰이다(수명 1분). 띄워 둔 시험 구성 밖으로 보내지 않는다.
        """
        form = {"grant_type": "password", "client_id": "admin-cli", "username": "admin"}
        return self._token("master", form | {"password": self._admin})

    def client_secrets(self) -> dict[str, Secret]:
        """이 영역에서 비밀이 있는 클라이언트와 그 비밀. 공개 클라이언트에는 없다."""
        clients = self._manage("GET", "/clients")
        return {c["clientId"]: Secret(c["secret"]) for c in clients if c.get("secret")}

    # --- 사용자 자료

    def person(self, user: str) -> Person:
        """Keycloak의 사용자 자료에 적힌 역할과 부서."""
        found = self._user(user)
        roles = self._manage("GET", self._roles_path(found["id"]))
        owns = (found.get("attributes") or {}).get("owns", [])
        return Person(tuple(sorted(role["name"] for role in roles)), tuple(owns))

    def change(
        self,
        user: str,
        *,
        roles: tuple[str, ...] | None = None,
        owns: tuple[str, ...] | None = None,
    ) -> None:
        """역할이나 부서를 준 것으로 갈음한다. 그 뒤의 token()은 새로 로그인한다."""
        now = self.person(user)
        self._before.setdefault(user, now)
        wanted = Person(
            now.roles if roles is None else tuple(sorted(roles)),
            now.owns if owns is None else tuple(owns),
        )
        found = self._user(user)
        path = self._roles_path(found["id"])
        every = {role["name"]: role for role in self._manage("GET", self._roles_path())}
        for method, names in (
            ("DELETE", set(now.roles) - set(wanted.roles)),
            ("POST", set(wanted.roles) - set(now.roles)),
        ):
            if names:
                self._manage(method, path, [every[name] for name in sorted(names)])
        if wanted.owns != now.owns:
            attributes = (found.get("attributes") or {}) | {"owns": list(wanted.owns)}
            self._manage("PUT", f"/users/{found['id']}", found | {"attributes": attributes})
        assert self.person(user) == wanted, f"{user}의 자료가 바뀌지 않았다"
        self._kept = {key: kept for key, kept in self._kept.items() if key[1] != user}

    def shorten_tokens(self, seconds: int) -> None:
        """이 뒤에 나오는 접근 토큰의 수명을 바꾼다. 갱신으로 받는 것도 든다. 시험 뒤에 되돌아간다.

        이미 나간 토큰은 그대로다. 이 시험이 쓰는 토큰(token)도 짧아지므로 그만큼 자주 새로 받는다.
        콘솔은 30초가 남지 않은 토큰을 넘기기 전에 갱신하고, 새로 받은 것이 5초도 남지 않으면
        쓰지 않는다. 그래서 10초보다 짧게 줄이지 않는다.
        """
        assert seconds >= 10, "콘솔이 쓰지 못하는 수명이다"
        before = self._manage("GET", "")["accessTokenLifespan"]
        if self._lifespan_before is None:
            self._lifespan_before = before
        self._manage("PUT", "", {"accessTokenLifespan": seconds})
        self._reuse = min(REUSE_SECONDS, seconds / 2)
        self._kept.clear()

    def end_logins(self, user: str) -> None:
        """이 사람의 로그인을 Keycloak에서 모두 끊는다. 이미 나간 접근 토큰은 수명까지 통한다."""
        self._manage("POST", f"/users/{self._user(user)['id']}/logout")
        self._kept = {key: kept for key, kept in self._kept.items() if key[1] != user}

    def restore(self) -> None:
        """change()로 바꾼 사람과 shorten_tokens()로 바꾼 수명을 처음으로 되돌린다."""
        if self._lifespan_before is not None:
            self._manage("PUT", "", {"accessTokenLifespan": self._lifespan_before})
            self._lifespan_before, self._reuse = None, REUSE_SECONDS
            self._kept.clear()
        for user, person in list(self._before.items()):
            self.change(user, roles=person.roles, owns=person.owns)
            del self._before[user]

    # --- 보내는 것

    def _user(self, user: str) -> dict[str, Any]:
        [found] = self._manage("GET", f"/users?username={user}&exact=true")
        return found

    def _roles_path(self, user_id: str | None = None) -> str:
        """역할을 담은 클라이언트의 역할 전부, 또는 그 가운데 사용자의 것."""
        [client] = self._manage("GET", f"/clients?clientId={ROLES_CLIENT}")
        if user_id is None:
            return f"/clients/{client['id']}/roles"
        return f"/users/{user_id}/role-mappings/clients/{client['id']}"

    def _manage(self, method: str, path: str, body: Any = None) -> Any:
        """관리 API. 관리자의 토큰은 1분만 살아 부를 때마다 받는다."""
        token = self.foreign_token()
        return self._send(method, f"/admin/realms/{REALM}{path}", token=token, body=body)

    def _code(self, client_id: str, user: str, password: Secret, verifier: Secret) -> Secret:
        """로그인 화면에 비밀번호를 넣어 받은 인가 코드."""
        digest = hashlib.sha256(verifier.reveal().encode()).digest()
        state, cookies = secrets.token_urlsafe(24), dict[str, Secret]()
        query = {"client_id": client_id, "redirect_uri": self._callback, "state": state}
        query |= {"response_type": "code", "scope": "openid", "code_challenge_method": "S256"}
        query |= {"code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode()}
        start = f"/realms/{REALM}/protocol/openid-connect/auth?{httpx.QueryParams(query)}"
        page, _ = self._browse("GET", Secret(start), cookies, 200)
        found = re.search(r'<form id="kc-form-login"[^>]*action="([^"]+)"', page.reveal())
        if not found:
            raise RuntimeError("Keycloak의 답에 로그인 화면의 폼이 없다")
        # 비밀번호는 화면이 적은 곳이 아니라 처음 부른 서버로만 보낸다.
        action = urlsplit(html.unescape(found[1]))
        form = {"username": user, "password": password}
        # 틀린 비밀번호와 잠긴 계정에는 로그인 화면이 200으로 다시 온다.
        address = Secret(f"{action.path}?{action.query}")
        _, location = self._browse("POST", address, cookies, 302, form)
        given = parse_qs(urlsplit(location.reveal()).query)
        back = location.reveal().startswith(f"{self._callback}?")
        if not back or given.get("state") != [state] or len(given.get("code", [])) != 1:
            raise RuntimeError("로그인한 뒤 돌아올 주소에 코드가 오지 않았다")
        return Secret(given["code"][0])

    def _browse(
        self,
        method: str,
        address: Secret,
        cookies: dict[str, Secret],
        expected: int,
        form: Mapping[str, str | Secret] | None = None,
    ) -> tuple[Secret, Secret]:
        """로그인 화면의 요청 하나. 답의 본문과 Location을 주고, 받은 쿠키를 cookies에 더한다.

        Keycloak의 쿠키에는 Secure와 Version=1이 붙는다. 브라우저는 평문 HTTP의 127.0.0.1에도 싣지만
        httpx의 쿠키 상자로는 400이 난다. 이름과 값만 손으로 잇는다.
        """
        sent = "; ".join(f"{name}={value.reveal()}" for name, value in cookies.items())
        headers = {"Cookie": sent} if sent else {}
        data = None if form is None else {name: reveal(value) for name, value in form.items()}
        problem = ""
        try:
            response = self._http.request(method, address.reveal(), headers=headers, data=data)
            for line in response.headers.get_list("set-cookie"):
                name, _, value = line.split(";")[0].partition("=")
                cookies[name] = Secret(value)
            if response.status_code == expected:
                return Secret(response.text), Secret(response.headers.get("location", ""))
            problem = f"HTTP {response.status_code}"
        except (httpx.HTTPError, ValueError) as error:
            problem = type(error).__name__
        # Keycloak의 답, 보낸 폼, 쿠키를 옮기지 않는다.
        raise RuntimeError(
            f"Keycloak의 로그인 화면이 {method}에 {expected}로 답하지 않았다: {problem}"
        )

    def _token(self, realm: str, form: Mapping[str, str | Secret]) -> Secret:
        answer = self._send("POST", f"/realms/{realm}/protocol/openid-connect/token", form=form)
        # 이 답은 토큰이 든 보통 값이다. 다른 함수에 넘기지 않고 바로 감싼다.
        return Secret(answer["access_token"])

    def _send(
        self,
        method: str,
        path: str,
        *,
        token: Secret | None = None,
        body: Any = None,
        form: Mapping[str, str | Secret] | None = None,
    ) -> Any:
        headers = {} if token is None else {"Authorization": bearer(token).reveal()}
        data = None if form is None else {name: reveal(value) for name, value in form.items()}
        problem = ""
        try:
            response = self._http.request(method, path, headers=headers, json=body, data=data)
            if response.is_success:
                return response.json() if response.content else None
            problem = f"HTTP {response.status_code}"
        except (httpx.HTTPError, ValueError) as error:
            problem = type(error).__name__
        # Keycloak의 답과 보낸 폼을 옮기지 않는다.
        raise RuntimeError(
            f"Keycloak이 {method} {path.partition('?')[0]}에 답하지 않았다: {problem}"
        )


def read_claims(token: Secret) -> dict[str, Any]:
    """토큰에 든 클레임. 서명은 보지 않는다. 받은 토큰이 무엇을 싣고 있는지 시험이 볼 때만 쓴다."""
    try:
        payload = token.reveal().split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        pass
    raise ValueError("JWT가 아니다")


def pieces_of(tokens: Iterable[Secret]) -> Secret:
    """토큰마다의 머리, 내용, 서명을 한 줄에 하나씩 적은 글. find_secrets는 줄마다 찾는다.

    토큰을 통째로 찾으면 서명을 떼거나 가운데를 자르고 남긴 기록을 놓친다.
    """
    return lines_of(Secret(piece) for token in tokens for piece in token.reveal().split("."))


def with_claims_changed(token: Secret, **changes: Any) -> Secret:
    """서명은 그대로 두고 클레임만 바꾼 토큰. 서명이 맞지 않게 된다."""
    claims = json.dumps(read_claims(token) | changes).encode()
    head, _, signature = token.reveal().split(".")
    return Secret(
        ".".join([head, base64.urlsafe_b64encode(claims).rstrip(b"=").decode(), signature])
    )
