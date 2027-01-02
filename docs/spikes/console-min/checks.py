"""버릴 코드. 브라우저가 필요 없는 것을 본다. prepare.py로 띄우고 drive.cjs를 돌린 뒤에 부른다.

uv run python docs/spikes/console-min/checks.py
"""

import base64
import hashlib
import html
import json
import re
import secrets
import subprocess
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from prepare import OVERLAY, conftest, set_client

CONSOLE = "http://127.0.0.1:18020"
KEYCLOAK = f"http://127.0.0.1:{conftest.KEYCLOAK_PORT}/realms/aiagenthub/protocol/openid-connect"
CLIENTS = {"api": "aiagenthub-chat", "desk": "aiagenthub-desk"}
stack = conftest.Stack(2)


class Browserless(httpx.Client):
    """Keycloak의 쿠키에는 Secure와 Version=1이 붙어 있다. 브라우저는 127.0.0.1을 믿을 만한
    곳으로 보아 평문 HTTP에도 싣지만, 파이썬의 쿠키 상자는 싣지 않거나 다른 꼴로 싣는다.
    이름과 값만 손으로 잇는다."""

    def __init__(self, **more: Any) -> None:
        self.kept: dict[str, str] = {}
        hooks: dict[str, Any] = {"request": [self._send], "response": [self._keep]}
        super().__init__(trust_env=False, event_hooks=hooks, **more)

    def _send(self, request: httpx.Request) -> None:
        request.headers["cookie"] = "; ".join(f"{k}={v}" for k, v in self.kept.items())

    def _keep(self, response: httpx.Response) -> None:
        for line in response.headers.get_list("set-cookie"):
            name, _, value = line.split(";")[0].partition("=")
            if "max-age=0" in line.lower():
                self.kept.pop(name, None)
            else:
                self.kept[name] = value


def claims(token: str) -> dict[str, Any]:
    part = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def sign_in(http: httpx.Client, page: httpx.Response, user: str) -> httpx.Response:
    """Keycloak의 로그인 화면에 브라우저 없이 비밀번호를 넣는다."""
    found = re.search(r'<form id="kc-form-login"[^>]*action="([^"]+)"', page.text)
    assert found, page.status_code
    form = {"username": user, "password": stack.keycloak._passwords[user].reveal()}
    return http.post(html.unescape(found[1]), data=form)


def by_code(name: str, user: str, **more: str) -> tuple[int, dict[str, Any]]:
    """비밀번호 방식 없이, 브라우저도 없이 인가 코드로 토큰을 받는다."""
    verifier = secrets.token_urlsafe(48)
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    back = f"{CONSOLE}/callback"
    query = {"response_type": "code", "client_id": CLIENTS[name], "redirect_uri": back}
    query |= {"scope": "openid", "state": "x", "code_challenge_method": "S256"}
    with Browserless() as http:
        page = http.get(f"{KEYCLOAK}/auth", params=query | {"code_challenge": digest.decode()})
        moved = sign_in(http, page, user)
        code = parse_qs(urlsplit(moved.headers["location"]).query)["code"][0]
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": back}
        form |= {"client_id": CLIENTS[name], "code_verifier": verifier}
        got = http.post(f"{KEYCLOAK}/token", data=form | more)
        return got.status_code, got.json()


def desk_status(token: str) -> int:
    headers = {"Authorization": f"Bearer {token}"}
    url = f"http://127.0.0.1:{conftest.APPROVALS_PORT}/v1/transfer-requests"
    return httpx.get(url, headers=headers, trust_env=False).status_code


def networks() -> None:
    def address(service: str, network: str) -> str:
        box = stack._run(*OVERLAY, "ps", "-q", service).stdout.strip()
        shown = subprocess.run(["docker", "inspect", box], capture_output=True, check=True).stdout
        [found] = json.loads(shown)
        return found["NetworkSettings"]["Networks"][f"{conftest.PROJECT}_{network}"]["IPAddress"]

    print("== runtime에서 닿는 곳")
    targets = [("console(이름)", "console", 8020), ("approvals(이름)", "approvals", 8010)]
    for network in ("console-hop", "console-desk", "console-identity", "console-port"):
        targets.append((f"console({network}의 주소)", address("console", network), 8020))
    targets.append(("approvals(console-desk의 주소)", address("approvals", "console-desk"), 8010))
    targets += [("api-hop", "api-hop", 8000), ("console-flat", "console-flat", 8020)]
    for label, host, port in targets:
        print(f"{label}: {'닿는다' if stack.can_connect('runtime', host, port) else '닿지 않는다'}")


def refreshing() -> None:
    print("== 토큰의 갱신")
    manage = stack.keycloak._manage
    realm = manage("GET", "")
    keys = ("accessTokenLifespan", "ssoSessionIdleTimeout", "ssoSessionMaxLifespan")
    print({key: realm[key] for key in (*keys, "revokeRefreshToken")})
    manage("PUT", "", {"accessTokenLifespan": 24})
    try:
        with Browserless(follow_redirects=True) as http:
            sign_in(http, http.get(f"{CONSOLE}/login"), "lead-park")
            before = http.get(f"{CONSOLE}/me").json()
            time.sleep(26)  # 처음 받은 둘 다 수명이 지났다
            used = [http.get(f"{CONSOLE}/desk/v1/transfer-requests").status_code for _ in range(2)]
            after = http.get(f"{CONSOLE}/me").json()
            print("수명(24초)이 지난 뒤의 조회:", used)
            print("iat의 차이:", {n: after[n]["iat"] - before[n]["iat"] for n in CLIENTS})
    finally:
        manage("PUT", "", {"accessTokenLifespan": realm["accessTokenLifespan"]})
    _, got = by_code("desk", "lead-park")
    form = {"client_id": CLIENTS["desk"], "refresh_token": got["refresh_token"]}
    refresh = form | {"grant_type": "refresh_token"}
    twice = [httpx.post(f"{KEYCLOAK}/token", data=refresh, trust_env=False) for _ in range(2)]
    print("같은 갱신 토큰을 두 번:", [answer.status_code for answer in twice])
    out = httpx.post(f"{KEYCLOAK}/logout", data=form, trust_env=False).status_code
    again = httpx.post(f"{KEYCLOAK}/token", data=refresh, trust_env=False)
    print("로그아웃:", out, "그 뒤의 갱신:", again.status_code, again.json().get("error"))
    print("로그아웃 뒤 옛 접근 토큰으로 승인 창구의 목록:", desk_status(got["access_token"]))


def changed_person() -> None:
    print("== 두 이동 사이에 로그인한 사람이 바뀌면")
    with Browserless() as http:
        asked = http.get(f"{CONSOLE}/login").headers["location"]
        back = sign_in(http, http.get(asked), "fin-kim").headers["location"]
        second = http.get(back).headers["location"]  # 둘째 클라이언트로 가는 이동. 잠시 멈춘다
        http.kept = {"console_session": http.kept["console_session"]}  # Keycloak의 것만 지운다
        sign_in(http, http.get(asked), "lead-park")
        answer = http.get(http.get(second).headers["location"])
        print("둘째 callback:", answer.status_code, answer.json())
        print("그 뒤의 /me:", http.get(f"{CONSOLE}/me").status_code)


def clients() -> None:
    print("== 비밀번호 방식 끄기와 비밀이 있는 클라이언트")
    set_client(stack, CLIENTS["desk"], directAccessGrantsEnabled=False)
    password = stack.keycloak._passwords["lead-park"].reveal()
    form = {"grant_type": "password", "client_id": CLIENTS["desk"], "username": "lead-park"}
    got = httpx.post(f"{KEYCLOAK}/token", data=form | {"password": password}, trust_env=False)
    print("끈 뒤 비밀번호 방식:", got.status_code, got.json().get("error"))
    status, token = by_code("desk", "lead-park")
    print("끈 뒤 브라우저 없는 인가 코드:", status, "승인 창구", desk_status(token["access_token"]))
    secret = secrets.token_urlsafe(24)
    set_client(stack, CLIENTS["desk"], publicClient=False, secret=secret)
    status, token = by_code("desk", "lead-park")
    print("비밀이 있는 클라이언트, 비밀 없이:", status, token.get("error"))
    status, token = by_code("desk", "lead-park", client_secret=secret)
    print(
        "비밀이 있는 클라이언트, 비밀로:", status, "승인 창구", desk_status(token["access_token"])
    )
    set_client(stack, CLIENTS["desk"], publicClient=True, directAccessGrantsEnabled=True)


def records() -> None:
    print("== 기록 파일 셋")
    [request] = [row for row in stack.transfer_requests() if row["status"] == "executed"][-1:]
    print(
        "신청:", request["status"], "잇지 못한 곳:", stack.trail(request["request_id"]).problems()
    )
    places = {
        "gateway-audit": ("gateway", "audit.log", request["call_id"]),
        "contract-decisions": ("contract-check", "decisions.jsonl", request["call_id"]),
        "approval-records": ("approvals", "approvals.jsonl", request["request_id"]),
    }
    for volume, (service, name, key) in places.items():
        for user in ("10001:10001", "10002:10002"):
            script = f"stat -c '%u:%g %a' /r /r/{name}; grep -c -- {key} /r/{name}"
            command = ["docker", "run", "--rm", "--network", "none", "--user", user]
            command += ["-v", f"{conftest.PROJECT}_{volume}:/r:ro", "aiagenthub-python:local"]
            got = subprocess.run([*command, "sh", "-c", script], capture_output=True, text=True)
            said = " | ".join((got.stdout + got.stderr).split("\n")).strip(" |")
            print(f"{service} {name}, 읽는 쪽 {user}: {said}")


def buffering() -> None:
    print("== nginx를 거친 이벤트가 오는 사이(ms)")
    headers = {"Authorization": f"Bearer {stack.keycloak.login('fin-kim').reveal()}"}
    for label, port in (("기본값", 18021), ("모으기 끔", 18022)):
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as http:
            made = http.post(
                "/v1/sessions", json={"message": "얼마 남았어?"}, headers=headers
            ).json()
            came: list[float] = []
            url = f"/v1/sessions/{made['session_id']}/events"
            with http.stream("GET", url, headers=headers, timeout=30) as got:
                came = [time.monotonic() for line in got.iter_lines() if line.startswith("id:")]
        print(label, [round((b - a) * 1000) for a, b in zip(came, came[1:], strict=False)])


for check in (networks, buffering, records, changed_person, clients, refreshing):
    check()
