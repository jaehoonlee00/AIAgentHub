"""단계 2의 합성 사용자로 로그인해 토큰을 파일에 적는다. 브라우저 없이 로그인 화면의 폼을 채운다.

    python3 infra/tools/login.py chat fin-kim infra/.local/stage2/fin-kim.token
    python3 infra/tools/login.py desk lead-park infra/.local/stage2/lead-park.token

chat의 토큰은 진입 API만, desk의 토큰은 승인 창구만 받는다. 5분 동안 산다. 비밀번호는
make up-stage2가 만든 파일(infra/.local/stage2/keycloak/user-passwords.json)에서 읽는다.
토큰을 화면에 내지 않는다.

인가 코드와 PKCE로 받는다(contracts/identity/README.md의 "화면의 로그인"). 돌아올 주소는 콘솔의
/callback이지만 열지 않고 답의 Location에서 코드를 읽으므로 콘솔이 떠 있지 않아도 된다.
"""

import argparse
import base64
import hashlib
import html
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / ".local/stage2"
CLIENTS = {"chat": "aiagenthub-chat", "desk": "aiagenthub-desk"}


class Stay(urllib.request.HTTPRedirectHandler):
    """리다이렉트를 따라가지 않는다. 코드는 그 답의 Location에 있다."""

    def redirect_request(self, *_: object, **__: object) -> None:
        return None


class Browserless:
    """쿠키를 이름과 값만 잇는다.

    Keycloak의 쿠키에는 Secure가 붙는다. 브라우저는 평문 HTTP의 127.0.0.1에도 싣지만 파이썬의 쿠키
    상자는 싣지 않아 "Restart login cookie not found"(400)가 난다.
    """

    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}
        # 셸의 프록시 설정으로 비밀번호가 나가지 않게 한다.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay)

    def send(self, url: str, form: dict[str, str] | None = None) -> tuple[int, str, str]:
        """상태, 본문, Location."""
        body = None if form is None else urllib.parse.urlencode(form).encode()
        cookie = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        request = urllib.request.Request(url, body, {"Cookie": cookie} if cookie else {})
        try:
            response = self.opener.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            for line in response.headers.get_all("Set-Cookie", []):
                name, _, value = line.split(";")[0].partition("=")
                self.cookies[name] = value
            location = response.headers.get("Location", "")
            return response.status or 0, response.read().decode(), location


def login(url: str, client: str, user: str, password: str, callback: str) -> str:
    """접근 토큰. 받지 못하면 상태만 알린다. Keycloak의 답은 옮기지 않는다."""
    try:
        return by_code(url.rstrip("/"), CLIENTS[client], user, password, callback)
    except (OSError, ValueError, KeyError):
        raise SystemExit("Keycloak의 답을 받지 못했다. make up-stage2로 띄웠는지 본다") from None


def by_code(url: str, client: str, user: str, password: str, callback: str) -> str:
    browser, state = Browserless(), secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    shared = {"client_id": client, "redirect_uri": callback}
    query = {"response_type": "code", "scope": "openid", "state": state}
    query |= {"code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode()}
    query |= {"code_challenge_method": "S256"}
    address = f"{url}/realms/aiagenthub/protocol/openid-connect"

    status, page, _ = browser.send(f"{address}/auth?{urllib.parse.urlencode(shared | query)}")
    found = re.search(r'<form id="kc-form-login"[^>]*action="([^"]+)"', page)
    if status != 200 or not found:
        # 돌아올 주소의 포트가 띄울 때와 다르면 여기서 400이다.
        raise SystemExit(
            f"로그인 화면을 받지 못했다(HTTP {status}). 띄울 때와 같은 CONSOLE_PORT를 주었는지 본다"
        )
    # 비밀번호는 화면이 적은 곳이 아니라 처음 부른 서버로만 보낸다.
    action = urllib.parse.urlsplit(html.unescape(found[1]))
    form = {"username": user, "password": password}
    status, _, location = browser.send(f"{url}{action.path}?{action.query}", form)
    given = urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)
    if status != 302 or not location.startswith(f"{callback}?") or given.get("state") != [state]:
        # 틀린 비밀번호와 잠긴 계정에는 로그인 화면이 200으로 다시 온다.
        raise SystemExit(f"로그인하지 못했다(HTTP {status})")
    form = {"grant_type": "authorization_code", "code": given["code"][0], "code_verifier": verifier}
    status, answer, _ = browser.send(f"{address}/token", shared | form)
    if status != 200:
        raise SystemExit(f"토큰을 받지 못했다(HTTP {status})")
    return json.loads(answer)["access_token"]


def write_token(path: Path, token: str) -> None:
    """만든 사람만 읽는 파일로 적는다. 있던 파일은 갈음한다."""
    path.unlink(missing_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="ascii") as file:
        file.write(token + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="단계 2의 합성 사용자로 로그인한다")
    parser.add_argument("client", choices=sorted(CLIENTS), help="chat은 질문, desk는 승인")
    parser.add_argument("user", help="합성 사용자. 예: fin-kim, lead-park")
    parser.add_argument("file", type=Path, help="토큰을 적을 파일")
    port = os.environ.get("KEYCLOAK_PORT") or "18080"
    parser.add_argument("--url", default=f"http://127.0.0.1:{port}", help="Keycloak의 주소")
    parser.add_argument("--local-dir", type=Path, default=LOCAL, help="비밀의 디렉터리")
    options = parser.parse_args()
    try:
        text = (options.local_dir / "keycloak/user-passwords.json").read_text(encoding="utf-8")
    except OSError:
        raise SystemExit("비밀번호 파일이 없다. make up-stage2로 띄웠는지 본다") from None
    passwords = json.loads(text)
    if options.user not in passwords:
        raise SystemExit(f"그런 합성 사용자가 없다. 있는 것: {', '.join(sorted(passwords))}")
    callback = f"http://localhost:{os.environ.get('CONSOLE_PORT') or '8020'}/callback"
    token = login(options.url, options.client, options.user, passwords[options.user], callback)
    write_token(options.file, token)
    print(f"{options.user}의 토큰을 {options.file}에 적었다. 5분 동안 산다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
