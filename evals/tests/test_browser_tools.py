"""브라우저 시험의 도구 가운데 브라우저와 구성 없이 볼 수 있는 것.

브라우저를 쓰는 것은 evals/e2e/browser/가, 전체 구성에서 듣는지는 evals/e2e/base/test_m4_tools.py가
본다.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from aiagenthub_evals import console_tap
from aiagenthub_evals.browser import hide, without_queries
from aiagenthub_evals.console_tap import read_received
from aiagenthub_evals.keycloak import Keycloak
from aiagenthub_evals.other_site import other_site
from aiagenthub_evals.secret import HIDDEN, Secret, bearer
from aiagenthub_evals.serving import running
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

VALUE = "value-canary-5d1c0f7e2b9a"
# {"preferred_username": "fin-kim"}이 든, 서명하지 않은 토큰
TOKEN = "e30.eyJwcmVmZXJyZWRfdXNlcm5hbWUiOiAiZmluLWtpbSJ9.x"


def test_secrets_are_hidden_even_when_cut() -> None:
    secrets = [Secret(VALUE), Secret("짧다")]
    assert hide(f"앞 {VALUE} 뒤 {VALUE}", secrets) == f"앞 {HIDDEN} 뒤 {HIDDEN}"
    # pytest는 긴 값의 가운데를 잘라 찍는다.
    assert hide(f"{VALUE[:14]}...{VALUE[-12:]}", secrets) == f"{HIDDEN}...{HIDDEN}"
    assert hide(f"{VALUE[:11]} 짧다", secrets) == f"{VALUE[:11]} 짧다"
    assert hide("그대로", []) == "그대로"


def test_queries_are_removed_from_addresses() -> None:
    told = "navigating to http://a/callback?code=x.y-z&state=%3D, waiting\n(/login?session_code=1)"
    assert without_queries(told) == "navigating to http://a/callback?… waiting\n(/login?…"
    assert without_queries("정말? 그렇다") == "정말? 그렇다"


async def echo(request: Request) -> Response:
    """받은 것을 그대로 돌려주는 서비스. 로그인 서버 노릇도 한다."""
    if request.url.path == "/token":
        return JSONResponse({"access_token": TOKEN, "refresh_token": VALUE, "expires_in": 1})
    if request.url.path == "/events":
        return StreamingResponse(slowly(), media_type="text/event-stream")
    seen = {"query": request.url.query, "headers": dict(request.headers)}
    return JSONResponse(seen | {"body": (await request.body()).decode()}, 418)


async def slowly() -> AsyncIterator[bytes]:
    yield b"data: 1\n\n"
    await asyncio.sleep(1)
    yield b"data: 2\n\n"


@pytest.fixture
def tap() -> Iterator[httpx.Client]:
    with running(Starlette(routes=[Route("/{path:path}", echo, methods=["GET", "POST"])])) as to:
        names = {"api": ("api", to), "kc": ("keycloak", to), "down": ("desk", "http://127.0.0.1:9")}
        with running(console_tap.create_app(names)) as url:
            yield httpx.Client(base_url=url, trust_env=False, timeout=10)


def received(tap: httpx.Client) -> list[console_tap.Received]:
    return read_received(Secret(tap.get("/_test/requests").text))


def test_the_tap_passes_requests_on_and_keeps_them(tap: httpx.Client) -> None:
    headers = {"Host": "api:9203", "Authorization": bearer(Secret(TOKEN)).reveal()}
    answer = tap.post("/v1/x%2Fy?a=%20b&a=2", headers=headers, content=b'{"a": 1}')
    seen = answer.json()
    assert (answer.status_code, seen["query"], seen["body"]) == (418, "a=%20b&a=2", '{"a": 1}')
    assert seen["headers"]["authorization"] == headers["Authorization"]
    [kept] = received(tap)
    assert (kept.to, kept.method, kept.query, kept.status) == ("api", "POST", "a=%20b&a=2", 418)
    assert kept.user == "fin-kim" and kept.authorization == bearer(Secret(TOKEN))
    assert "authorization" in kept.headers and "host" not in kept.headers
    assert TOKEN not in repr(kept)


def test_the_tap_keeps_what_keycloak_gives_as_secrets(tap: httpx.Client) -> None:
    form = {"grant_type": "authorization_code", "code": "a code", "code_verifier": VALUE}
    answer = tap.post("/token", headers={"Host": "kc"}, data=form)
    assert answer.json()["access_token"] == TOKEN
    [kept] = received(tap)
    assert kept.secrets == {
        "code": Secret("a code"),
        "code_verifier": Secret(VALUE),
        "access_token": Secret(TOKEN),
        "refresh_token": Secret(VALUE),
    }


def test_the_tap_does_not_hold_back_a_stream(tap: httpx.Client) -> None:
    started = time.monotonic()
    with tap.stream("GET", "/events", headers={"Host": "api"}) as answer:
        pieces = answer.iter_bytes()
        assert next(pieces) == b"data: 1\n\n" and time.monotonic() - started < 0.9
        assert next(pieces) == b"data: 2\n\n"


def test_the_tap_answers_for_a_service_that_is_down(tap: httpx.Client) -> None:
    assert tap.get("/x", headers={"Host": "down"}).status_code == 502
    assert tap.get("/x", headers={"Host": "other"}).status_code == 404
    [kept] = received(tap)
    assert (kept.to, kept.status, kept.user) == ("desk", None, None)


def test_the_other_site_is_two_origins_and_wraps_cookies() -> None:
    with other_site() as site:
        path = site.put("<p>다른 페이지</p>", "/page")
        for origin in (site.other_host, site.other_port):
            answer = httpx.get(origin + path, headers={"Cookie": f"c={VALUE}"}, trust_env=False)
            assert answer.status_code == 200 and "다른 페이지" in answer.text
        assert httpx.get(f"{site.other_host}/none", trust_env=False).status_code == 404
        first, second, _ = site.visits
    assert first.host.startswith("127.0.0.1:") and second.host.startswith("localhost:")
    assert first.cookies == {"c": Secret(VALUE)}
    assert VALUE not in repr(first)


def test_shortened_tokens_go_back_to_the_first_lifespan(monkeypatch: pytest.MonkeyPatch) -> None:
    realm: dict[str, Any] = {"accessTokenLifespan": 290}
    sent = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append((request.method, request.url.path))
        if request.method == "PUT":
            realm.update(json.loads(request.content))
            return httpx.Response(204)
        if request.url.path.endswith("/users"):
            return httpx.Response(200, json=[{"id": "u1"}])
        return httpx.Response(200, json=realm) if request.method == "GET" else httpx.Response(204)

    made = Keycloak("http://keycloak", Secret("x"), {}, 8020)
    made._http = httpx.Client(base_url="http://keycloak", transport=httpx.MockTransport(answer))
    monkeypatch.setattr(made, "foreign_token", lambda: Secret("admin"))
    logins = iter(range(9))
    monkeypatch.setattr(made, "login", lambda user, client: Secret(f"token-{next(logins)}"))

    assert made.token("fin-kim") == made.token("fin-kim") == Secret("token-0")
    made.shorten_tokens(40)
    made.shorten_tokens(20)
    assert realm == {"accessTokenLifespan": 20}
    assert made.token("fin-kim") == Secret("token-1")
    made.end_logins("fin-kim")
    assert sent[-1] == ("POST", "/admin/realms/aiagenthub/users/u1/logout")
    assert made.token("fin-kim") == Secret("token-2")
    made.restore()
    assert realm == {"accessTokenLifespan": 290}
    with pytest.raises(AssertionError):
        made.shorten_tokens(5)
