"""버릴 코드. 화면의 서버 하나로 두 방식을 견준다(docs/spikes/console-check.md).

가. 토큰을 서버에 둔다. 브라우저에는 세션 쿠키만 있다: /login, /callback, /logout,
   /api/, /desk/, /me
나. 토큰을 브라우저에 둔다. 서버는 헤더를 넘기는 중계일 뿐이다: /browser, /relay/api/, /relay/desk/

세션은 메모리에만 있고 만료도 상한도 없다. 그대로 가져다 쓰지 않는다.
"""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

HERE = Path(__file__).parent
ORIGIN = os.environ["CONSOLE_ORIGIN"]  # 예: http://127.0.0.1:18020
ISSUER = os.environ["OIDC_ISSUER"]  # 브라우저가 가는 주소
BACK = os.environ["OIDC_BACKCHANNEL"]  # 서버가 토큰을 받는 주소. 컨테이너 이름이다
UPSTREAM = {"api": os.environ["API_URL"], "desk": os.environ["DESK_URL"]}
CLIENTS = {"api": "aiagenthub-chat", "desk": "aiagenthub-desk"}
COOKIE = "console_session"
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    f"connect-src 'self' {ISSUER.split('/realms/')[0]}; frame-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)
# 위로 넘기는 헤더. 쿠키와 브라우저가 적은 Authorization은 넘기지 않는다.
PASSED = ("content-type", "last-event-id", "accept")

http = httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(30, read=None))
pending: dict[str, dict[str, str]] = {}  # state -> 쿠키, verifier, 클라이언트
sessions: dict[str, dict[str, Any]] = {}  # 쿠키 -> 클라이언트마다의 토큰


def claims(token: str) -> dict[str, Any]:
    """서명을 보지 않고 읽는다. 토큰 주소에서 직접 받은 것이고, 권한은 두 서비스가 확인한다."""
    part = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def authorize(name: str, cookie: str, prompt: str | None) -> RedirectResponse:
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    pending[state] = {"cookie": cookie, "verifier": verifier, "name": name}
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "response_type": "code",
        "client_id": CLIENTS[name],
        "redirect_uri": f"{ORIGIN}/callback",
        "scope": "openid",
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
    } | ({"prompt": prompt} if prompt else {})
    answer = RedirectResponse(f"{ISSUER}/protocol/openid-connect/auth?{urlencode(query)}", 303)
    # Strict면 Keycloak에서 돌아오는 이동에 쿠키가 실리지 않는 배치가 있다(주소의 사이트가 다를 때).
    answer.set_cookie(COOKIE, cookie, httponly=True, samesite="lax", path="/")
    return answer


async def token(name: str, form: dict[str, str]) -> dict[str, Any] | None:
    sent = {"client_id": CLIENTS[name]} | form
    got = await http.post(f"{BACK}/protocol/openid-connect/token", data=sent, timeout=10)
    return got.json() if got.status_code == 200 else None


async def login(request: Request) -> Response:
    return authorize("api", secrets.token_urlsafe(32), None)


async def callback(request: Request) -> Response:
    asked = pending.pop(request.query_params.get("state", ""), None)
    if asked is None or asked["cookie"] != request.cookies.get(COOKIE):
        return JSONResponse({"code": "bad_state"}, 400)
    if "code" not in request.query_params:
        return JSONResponse({"code": request.query_params.get("error")}, 401)
    form = {"grant_type": "authorization_code", "code": request.query_params["code"]}
    form |= {"redirect_uri": f"{ORIGIN}/callback", "code_verifier": asked["verifier"]}
    got = await token(asked["name"], form)
    if got is None:
        return JSONResponse({"code": "exchange_failed"}, 401)
    held = sessions.setdefault(asked["cookie"], {"page": secrets.token_urlsafe(24)})
    held[asked["name"]] = got
    if asked["name"] == "api":
        # 둘째 클라이언트는 이미 있는 로그인으로 받는다. 사람에게 다시 묻지 않는다.
        return authorize("desk", asked["cookie"], "none")
    first, second = (claims(held[name]["access_token"]) for name in ("api", "desk"))
    if (first["preferred_username"], first["sid"]) != (second["preferred_username"], second["sid"]):
        del sessions[asked["cookie"]]  # 두 이동 사이에 로그인한 사람이 바뀌었다
        return JSONResponse({"code": "different_person"}, 401)
    return RedirectResponse("/", 303)


async def fresh(held: dict[str, Any], name: str) -> str | None:
    """살아 있는 접근 토큰. 20초 안에 끝날 것이면 갱신한다. 동시에 온 요청은 한 번만 갱신한다."""
    async with held.setdefault(f"{name}-lock", asyncio.Lock()):
        if claims(held[name]["access_token"])["exp"] - time.time() < 20:
            form = {"grant_type": "refresh_token", "refresh_token": held[name]["refresh_token"]}
            got = await token(name, form)
            if got is None:
                return None
            held[name] = got
        return held[name]["access_token"]


def trusted(request: Request, held: dict[str, Any]) -> bool:
    """다른 사이트가 시킨 요청을 막는다. 쿠키는 브라우저가 스스로 붙이기 때문이다.

    바꾸는 요청은 페이지가 /me에서 받은 값도 실어야 한다. 다른 탭에서 사람이 바뀌면 쿠키는 새 사람의
    것이 되지만 옛 탭의 값은 그대로라 여기서 걸린다.
    """
    if request.method == "GET":
        return request.headers.get("sec-fetch-site", "same-origin") == "same-origin"
    given = request.headers.get("x-console", "")
    return request.headers.get("origin") == ORIGIN and secrets.compare_digest(given, held["page"])


async def relay(request: Request, name: str, bearer: str) -> Response:
    headers = {key: request.headers[key] for key in PASSED if key in request.headers}
    url = f"{UPSTREAM[name]}/{request.path_params['path']}"
    asked = http.build_request(
        request.method,
        url,
        params=request.url.query.encode(),
        headers=headers | {"authorization": bearer},
        content=await request.body(),
    )
    got = await http.send(asked, stream=True)

    async def body():
        try:
            async for chunk in got.aiter_raw():
                yield chunk
        finally:  # 브라우저가 끊으면 위쪽도 끊는다
            await got.aclose()

    kind = got.headers.get("content-type", "application/json")
    return StreamingResponse(body(), got.status_code, {"cache-control": "no-store"}, kind)


async def by_cookie(request: Request) -> Response:
    held = sessions.get(request.cookies.get(COOKIE, ""))
    if held is None or "desk" not in held:
        return JSONResponse({"code": "login_required"}, 401)
    if not trusted(request, held):
        return JSONResponse({"code": "not_from_this_page"}, 403)
    name = request.path_params["name"]
    access = await fresh(held, name)
    if access is None:
        return JSONResponse({"code": "login_required"}, 401)
    return await relay(request, name, f"Bearer {access}")


async def by_header(request: Request) -> Response:
    """나 방식. 받은 Authorization을 그대로 넘긴다."""
    bearer = request.headers.get("authorization", "")
    return await relay(request, request.path_params["name"], bearer)


async def me(request: Request) -> Response:
    held = sessions.get(request.cookies.get(COOKIE, ""))
    if held is None or "desk" not in held:
        return JSONResponse({"code": "login_required"}, 401)
    seen = {name: claims(held[name]["access_token"]) for name in CLIENTS}
    keys = ("preferred_username", "azp", "aud", "iat", "exp", "sid")
    shown = {n: {k: c.get(k) for k in keys} for n, c in seen.items()}
    return JSONResponse(shown | {"page": held["page"]})


async def logout(request: Request) -> Response:
    cookie = request.cookies.get(COOKIE, "")
    held = sessions.get(cookie)
    if held is None or "desk" not in held:
        return JSONResponse({"code": "login_required"}, 401)
    if not trusted(request, held):
        return JSONResponse({"code": "not_from_this_page"}, 403)
    del sessions[cookie]
    statuses = []
    for name in CLIENTS:
        form = {"client_id": CLIENTS[name], "refresh_token": held[name]["refresh_token"]}
        got = await http.post(f"{BACK}/protocol/openid-connect/logout", data=form, timeout=10)
        statuses.append(got.status_code)
    answer = JSONResponse({"keycloak": statuses})
    answer.delete_cookie(COOKIE, path="/")
    return answer


def page(name: str, kind: str):
    async def serve(request: Request) -> Response:
        text = (HERE / name).read_text(encoding="utf-8")
        return Response(text, media_type=kind, headers={"content-security-policy": CSP})

    return serve


METHODS = ["GET", "POST"]
app = Starlette(
    routes=[
        Route("/", page("index.html", "text/html")),
        Route("/browser", page("browser.html", "text/html")),
        Route("/index.js", page("index.js", "text/javascript")),
        Route("/browser.js", page("browser.js", "text/javascript")),
        Route("/login", login),
        Route("/callback", callback),
        Route("/me", me),
        Route("/logout", logout, methods=["POST"]),
        Route("/relay/{name:str}/{path:path}", by_header, methods=METHODS),
        Route("/{name:str}/{path:path}", by_cookie, methods=METHODS),
    ]
)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8020, log_level="warning")
