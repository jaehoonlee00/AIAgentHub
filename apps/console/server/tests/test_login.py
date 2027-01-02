"""로그인 잇기(contracts/console/README.md의 "로그인")."""

import asyncio
import secrets
from urllib.parse import parse_qs, urlsplit

import pytest
from aiagenthub_console import login, sessions

from .conftest import REQUEST_ID, SESSION_ID, World, check_problem
from .fakes import broken, refused


async def test_one_password_opens_both_services(world: World) -> None:
    browser = await world.browser()
    start = await browser.send("GET", "/login", params={"next": "/approvals"})
    assert start.status_code == 303
    address = urlsplit(start.headers["location"])
    query = parse_qs(address.query)
    assert address.netloc == "127.0.0.1:18080"
    assert address.path == "/realms/aiagenthub/protocol/openid-connect/auth"
    assert query["client_id"] == ["aiagenthub-chat"] and "prompt" not in query
    assert query["redirect_uri"] == [f"{world.origin}/callback"]
    cookie = start.headers["set-cookie"]
    assert cookie.startswith("console_login=")
    assert "Path=/callback" in cookie and "Max-Age=600" in cookie

    second = await browser.through_keycloak(start)
    query = parse_qs(urlsplit(second.headers["location"]).query)
    assert query["client_id"] == ["aiagenthub-desk"] and query["prompt"] == ["none"]
    assert query["state"] != parse_qs(address.query)["state"]
    check_problem(await browser.send("GET", "/me"), 401, "login_required")

    done = await browser.through_keycloak(second)
    assert (done.status_code, done.headers["location"]) == (303, "/approvals")
    planted = [c for c in done.headers.get_list("set-cookie") if c.startswith("console_session=")]
    assert len(planted) == 1 and "Path=/;" in f"{planted[0]};" and "Max-Age" not in planted[0]
    assert set(browser.cookies) == {"console_session"}

    me = await browser.send("GET", "/me")
    assert me.status_code == 200 and set(me.json()) == {"user", "page_key"}
    assert me.json()["user"] == "lead-park" and len(me.json()["page_key"]) >= 32
    browser.page_key = me.json()["page_key"]
    assert (await browser.send("GET", "/api/v1/sessions")).status_code == 200
    assert (await browser.send("GET", "/desk/v1/transfer-requests")).status_code == 200
    for service, client in ((world.api, "aiagenthub-chat"), (world.desk, "aiagenthub-desk")):
        bearer = service.received[0].header("authorization") or ""
        refresh = [r for r, g in world.keycloak.refreshable.items() if g.client == client]
        assert bearer.startswith("Bearer ") and len(refresh) == 1
    assert world.api.received[0].header("authorization") != world.desk.received[0].header(
        "authorization"
    )
    assert world.logs.events == [("login.completed", None)]


@pytest.mark.parametrize(
    ("given", "opened"),
    [
        ("/", "/"),
        (f"/sessions/{SESSION_ID}", f"/sessions/{SESSION_ID}"),
        (f"/approvals/{REQUEST_ID}", f"/approvals/{REQUEST_ID}"),
        (f"/transfers/{REQUEST_ID}", f"/transfers/{REQUEST_ID}"),
        ("//evil.example/", "/"),
        ("/\\evil.example", "/"),
        ("https://evil.example/approvals", "/"),
        ("/approvals\n", "/"),
        ("/approvals?x=1", "/"),
        ("/approvals/../login", "/"),
        (f"/sessions/{SESSION_ID.upper()}", "/"),
        ("/logout", "/"),
        ("/me", "/"),
        ("/assets/a-12345678.js", "/"),
    ],
)
async def test_goes_only_to_a_screen_after_login(world: World, given: str, opened: str) -> None:
    done = await (await world.browser()).log_in(target=given)
    assert (done.status_code, done.headers["location"]) == (303, opened)


async def test_takes_only_a_login_this_browser_started(world: World) -> None:
    """남의 로그인으로 들어가게 하기."""
    victim, attacker = await world.browser(), await world.browser()
    for case in ("another login", "no cookie", "two cookies"):
        started = await attacker.send("GET", "/login")
        back = world.keycloak.authorize(started.headers["location"]).removeprefix(world.origin)
        victim.cookies = {}
        if case == "another login":
            await victim.send("GET", "/login")
        elif case == "two cookies":
            planted = f"x; console_login={attacker.cookies['console_login']}"
            victim.cookies = {"console_login": planted}
        answer = await victim.send("GET", back)
        assert answer.status_code == 400 and "text/html" in answer.headers["content-type"], case
        assert "/login" in answer.text and "set-cookie" not in answer.headers
        # 한 번 쓴 state는 제 브라우저에서도 안 된다.
        assert (await attacker.send("GET", back)).status_code == 400
    for query in ("", "?state=unknown&code=x", "?state=&code=x"):
        assert (await attacker.send("GET", f"/callback{query}")).status_code == 400
    assert world.keycloak.asked == []  # 토큰을 받으러 가지 않았다
    assert set(world.logs.reasons("login.refused")) == {"other_browser", "unknown_state"}


async def test_another_tab_that_starts_over_keeps_its_login(world: World) -> None:
    """둘째 차례에서 짝이 어긋나면 토큰을 버리기만 한다. 로그아웃하면 새 탭의 것도 끊긴다."""
    browser = await world.browser()
    second = await browser.through_keycloak(await browser.send("GET", "/login"))
    newer = await browser.through_keycloak(await browser.send("GET", "/login"))
    assert (await browser.through_keycloak(second)).status_code == 400
    assert world.keycloak.logged_out == []
    assert (await browser.through_keycloak(newer)).status_code == 303
    await browser.open_page()


async def test_a_started_login_expires(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """시간이 지나면 다음 로그인이 없어도 지운다. 첫째의 토큰을 계속 쥐지 않는다."""
    assert login.LOGIN_SECONDS == 600
    monkeypatch.setattr(login, "LOGIN_SECONDS", 0.3)
    browser = await world.browser()
    second = await browser.through_keycloak(await browser.send("GET", "/login"))
    started = await browser.send("GET", "/login")
    held = world.console._logins._started
    assert [one.first is not None for one in held.values()] == [True, False]
    await asyncio.sleep(0.4)
    assert held == {}
    world.keycloak.asked.clear()
    for late in (second, started):
        assert (await browser.through_keycloak(late)).status_code == 400
    assert world.keycloak.asked == world.keycloak.logged_out == []


async def test_forgets_the_oldest_login_and_session(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(login, "MAX_LOGINS", 2)
    monkeypatch.setattr(sessions, "MAX_SESSIONS", 2)
    browsers = [await world.browser() for _ in range(3)]
    started = [await browser.send("GET", "/login") for browser in browsers]
    answers = [await b.through_keycloak(s) for b, s in zip(browsers, started, strict=True)]
    assert [answer.status_code for answer in answers] == [400, 303, 303]
    oldest, *others = [await world.logged_in(user) for user in ("fin-kim", "lead-choi", "x")]
    check_problem(await oldest.send("GET", "/me"), 401, "login_required")
    assert [(await b.send("GET", "/me")).status_code for b in others] == [200, 200]


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ({"preferred_username": "lead-choi"}, "different_person"),
        ({"sid": "another"}, "different_person"),
        ({"preferred_username": None}, "wrong_token"),
        ({"preferred_username": "lead-park\n"}, "wrong_token"),
        ({"sid": None}, "wrong_token"),
        ({"azp": "aiagenthub-chat"}, "wrong_token"),
        ({"aud": "aiagenthub-api"}, "wrong_token"),
        ({"exp": None}, "wrong_token"),
        ({"exp": "soon"}, "wrong_token"),
    ],
)
async def test_two_tokens_must_be_one_login(
    world: World, claims: dict[str, str | None], reason: str
) -> None:
    world.keycloak.claims["aiagenthub-desk"] = claims
    browser = await world.browser()
    answer = await browser.log_in()
    assert answer.status_code == 401 and "text/html" in answer.headers["content-type"]
    assert "console_session" not in browser.cookies
    # 받은 토큰 둘을 모두 로그아웃했다.
    assert sorted(world.keycloak.logged_out) == sorted(world.keycloak.refreshable)
    assert len(world.keycloak.logged_out) == 2
    assert world.logs.reasons("login.refused") == [reason]


async def test_a_wrong_first_token_is_logged_out(world: World) -> None:
    world.keycloak.claims["aiagenthub-chat"] = {"azp": "account"}
    browser = await world.browser()
    answer = await browser.through_keycloak(await browser.send("GET", "/login"))
    assert answer.status_code == 401
    assert world.keycloak.logged_out == list(world.keycloak.refreshable)


async def test_keycloak_refuses_or_is_silent(world: World) -> None:
    code = "authorization_code"
    for client, answer, status, logged_out in (
        ("aiagenthub-chat", refused, 401, 0),
        ("aiagenthub-chat", broken, 503, 0),
        ("aiagenthub-desk", refused, 401, 1),
        ("aiagenthub-desk", broken, 503, 1),
    ):
        world.keycloak.answers = {(code, client): answer}
        world.keycloak.logged_out.clear()
        world.keycloak.sid = secrets.token_hex(8)  # 앞의 것은 로그아웃됐다
        browser = await world.browser()
        last = await browser.through_keycloak(await browser.send("GET", "/login"))
        if client == "aiagenthub-desk":
            last = await browser.through_keycloak(last)
        assert last.status_code == status and "text/html" in last.headers["content-type"]
        assert len(world.keycloak.logged_out) == logged_out
        check_problem(await browser.send("GET", "/me"), 401, "login_required")


async def test_a_login_screen_that_was_cancelled(world: World) -> None:
    """Keycloak이 코드 대신 error를 준다. 둘째 차례면 첫째 토큰을 로그아웃한다."""
    browser = await world.browser()
    started = await browser.send("GET", "/login")
    state = parse_qs(urlsplit(started.headers["location"]).query)["state"][0]
    answer = await browser.send("GET", f"/callback?state={state}&error=access_denied")
    assert answer.status_code == 401 and world.keycloak.asked == []
    assert "access_denied" not in answer.text
    second = await browser.through_keycloak(await browser.send("GET", "/login"))
    state = parse_qs(urlsplit(second.headers["location"]).query)["state"][0]
    answer = await browser.send("GET", f"/callback?state={state}&error=login_required")
    assert answer.status_code == 401 and len(world.keycloak.logged_out) == 1
    # Keycloak이 로그아웃에도 답하지 않아도 세션은 없다.
    world.keycloak.answers = {("logout", "aiagenthub-chat"): broken}
    second = await browser.through_keycloak(await browser.send("GET", "/login"))
    state = parse_qs(urlsplit(second.headers["location"]).query)["state"][0]
    answer = await browser.send("GET", f"/callback?state={state}&error=login_required")
    assert answer.status_code == 401
    check_problem(await browser.send("GET", "/me"), 401, "login_required")


async def test_the_session_before_ends_when_the_first_code_comes(world: World) -> None:
    """새 사람이 비밀번호를 넣은 뒤 어디서 실패해도 앞사람의 화면이 나오지 않는다."""
    browser = await world.logged_in("fin-kim")
    other = await world.logged_in("ops-han")
    before = dict(browser.cookies)
    started = await browser.send("GET", "/login")
    assert (await browser.send("GET", "/me")).status_code == 200  # 시작만으로는 끊지 않는다
    world.keycloak.user, world.keycloak.sid = "lead-choi", "next"
    # 같은 이름의 쿠키가 둘 이상 실려 오면 아는 것은 모두 끊는다.
    both = f"{before['console_session']}; console_session={other.cookies['console_session']}"
    browser.cookies["console_session"] = f"planted; console_session={both}"
    world.keycloak.answers = {("authorization_code", "aiagenthub-chat"): broken}
    assert (await browser.through_keycloak(started)).status_code == 503
    browser.cookies = before
    for known in (browser, other):
        check_problem(await known.send("GET", "/me"), 401, "login_required")
    assert world.logs.reasons("session.ended") == ["login", "login"]


async def test_logging_in_again_replaces_the_session_of_the_same_login(world: World) -> None:
    browser = await world.logged_in()
    old, old_key = dict(browser.cookies), browser.page_key
    browser.cookies = {}  # 앞 쿠키가 실려 오지 않아도 같은 sid면 끊는다
    first = await browser.through_keycloak(await browser.send("GET", "/login"))
    await browser.through_keycloak(first)
    new = dict(browser.cookies)
    assert new["console_session"] != old["console_session"]
    check_problem(await browser.send("GET", "/api/v1/sessions"), 403, "page_outdated")
    await browser.open_page()
    assert browser.page_key != old_key
    browser.cookies = old
    check_problem(await browser.send("GET", "/me"), 401, "login_required")
    assert world.relayed() == 0


async def test_a_session_ends_after_ten_hours(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sessions.SESSION_SECONDS == 36000
    monkeypatch.setattr(sessions, "SESSION_SECONDS", 0.2)
    browser = await world.logged_in()
    await asyncio.sleep(0.3)
    check_problem(await browser.send("GET", "/me"), 401, "login_required")
    assert world.logs.reasons("session.ended") == ["expired"]
