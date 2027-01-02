"""토큰의 갱신. 가짜 Keycloak이 주는 수명으로 남은 시간을 만든다."""

import asyncio

import pytest
from aiagenthub_console import keycloak as keycloak_module
from aiagenthub_console import sessions

from .conftest import REQUEST_ID, SESSION_ID, Browser, World, check_problem
from .fakes import broken, refused

CHAT, DESK = "aiagenthub-chat", "aiagenthub-desk"
BOTH = [CHAT, DESK]
LIST, INBOX = "/api/v1/sessions", "/desk/v1/transfer-requests"
RUNS = [LIST, f"{LIST}/{SESSION_ID}/messages", f"{LIST}/{SESSION_ID}/resume"]


async def logged_in(world: World, chat: int = 290, desk: int = 290) -> Browser:
    """남은 시간이 chat초와 desk초인 토큰을 쥔 세션. 다음에 받는 것은 290초다."""
    world.keycloak.lifetime = {CHAT: chat, DESK: desk}
    browser = await world.browser()
    assert (await browser.log_in()).status_code == 303
    held = next(iter(world.console.sessions._held.values()))
    browser.page_key = held.page_key
    world.keycloak.lifetime = {}
    return browser


def bearer(world: World, service: str) -> str:
    received = getattr(world, service).received[-1]
    return (received.header("authorization") or "").removeprefix("Bearer ")


async def test_keeps_a_token_that_has_time_left(world: World) -> None:
    browser = await logged_in(world, 100, 100)
    for path in (LIST, INBOX, "/me"):
        assert (await browser.send("GET", path)).status_code == 200
    assert (await browser.send("POST", f"{INBOX}/{REQUEST_ID}/approve")).status_code == 200
    assert world.keycloak.refreshes() == []


@pytest.mark.parametrize("path", [LIST, INBOX, "/me"])
async def test_renews_both_sides_together(world: World, path: str) -> None:
    """한 서비스만 오래 쓴 뒤에 다른 서비스를 불러도 그쪽의 갱신 토큰이 늙지 않는다."""
    browser = await logged_in(world, 20, 20)
    assert (await browser.send("GET", path)).status_code == 200
    assert world.keycloak.refreshes() == BOTH
    for other in (LIST, INBOX, "/me"):
        assert (await browser.send("GET", other)).status_code == 200
    assert world.keycloak.refreshes() == BOTH


@pytest.mark.parametrize("path", RUNS)
async def test_starts_a_run_with_a_young_token(world: World, path: str) -> None:
    browser = await logged_in(world, 230, 290)
    assert (await browser.send("GET", LIST)).status_code == 200
    assert world.keycloak.refreshes() == []
    old = bearer(world, "api")
    assert (await browser.send("POST", path, json={})).status_code == 200
    assert world.keycloak.refreshes() == BOTH and bearer(world, "api") != old


async def test_requests_that_come_together_renew_once(world: World) -> None:
    browser = await logged_in(world, 20, 20)
    world.keycloak.hold = asyncio.Event()
    paths = [LIST, INBOX, "/me", LIST, INBOX, f"{LIST}/{SESSION_ID}"]
    sending = [asyncio.create_task(browser.send("GET", path)) for path in paths]
    sending.append(asyncio.create_task(browser.send("POST", LIST, json={})))
    await world.keycloak.waiting.wait()
    await asyncio.sleep(0.2)
    assert world.relayed() == 0
    world.keycloak.hold.set()
    assert [answer.status_code for answer in await asyncio.gather(*sending)] == [200] * 7
    assert world.keycloak.refreshes() == BOTH and world.relayed() == 6
    assert len({r.header("authorization") for r in world.api.received}) == 1


async def test_one_browser_leaving_does_not_stop_the_renewal(world: World) -> None:
    browser = await logged_in(world, 20, 20)
    world.keycloak.hold = asyncio.Event()
    leaving = asyncio.create_task(browser.send("GET", LIST))
    staying = asyncio.create_task(browser.send("GET", LIST))
    await world.keycloak.waiting.wait()
    leaving.cancel()
    await asyncio.sleep(0.05)
    world.keycloak.hold.set()
    assert (await staying).status_code == 200
    assert world.keycloak.refreshes() == BOTH


@pytest.mark.parametrize("client", BOTH)
@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_a_refused_renewal_ends_the_login(world: World, client: str, method: str) -> None:
    """어느 쪽이 거절되든, 쓸 쪽의 토큰이 아직 살아 있어도 넘기지 않는다."""
    browser = await logged_in(world, 20, 20)
    world.keycloak.answers = {("refresh_token", client): refused}
    check_problem(await browser.send(method, LIST), 401, "login_required")
    check_problem(await browser.send("GET", "/me"), 401, "login_required")
    assert world.relayed() == 0
    assert world.logs.reasons("session.ended") == ["login_ended"]


async def test_no_answer_keeps_the_login_but_not_a_dead_token(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser = await logged_in(world, 1, 290)
    world.keycloak.hold = asyncio.Event()  # 답하지 않는다
    monkeypatch.setattr(keycloak_module, "ANSWER_SECONDS", 0.1)
    for method, path in (("GET", LIST), ("POST", LIST), ("GET", "/me")):
        check_problem(await browser.send(method, path), 503, "identity_unavailable")
    assert world.relayed() == 0 and world.logs.reasons("session.ended") == []
    world.keycloak.hold.set()
    assert (await browser.send("GET", LIST)).status_code == 200


@pytest.mark.parametrize(("left", "status"), [(3, 503), (20, 200)])
@pytest.mark.parametrize("answer", [broken, lambda: refused("unauthorized_client")])
async def test_uses_a_living_token_when_keycloak_has_no_answer(
    world: World, left: int, status: int, answer: object
) -> None:
    """다섯 초가 안 남은 토큰은 서비스에 닿기 전에 끝날 수 있어 쓰지 않는다."""
    browser = await logged_in(world, left, 290)
    world.keycloak.answers = {("refresh_token", client): answer for client in BOTH}  # ty: ignore
    for method in ("GET", "POST"):
        assert (await browser.send(method, LIST, json=None)).status_code == status
    assert world.relayed() == (2 if status == 200 else 0)


async def test_retries_the_side_that_had_no_answer(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser = await logged_in(world, 20, 60)
    world.keycloak.answers = {("refresh_token", DESK): broken}
    assert (await browser.send("GET", LIST)).status_code == 200
    assert world.keycloak.refreshes() == BOTH
    # 30초 안에는 다시 해 보지 않는다. 두 쪽 모두 아직 쓸 수 있다.
    for path in (LIST, INBOX):
        assert (await browser.send("GET", path)).status_code == 200
    assert world.keycloak.refreshes() == BOTH
    # 지나면 어느 쪽을 쓰는 요청이든 다시 해 본다.
    monkeypatch.setattr(sessions, "RETRY_SECONDS", 0)
    world.keycloak.answers = {}
    assert (await browser.send("GET", LIST)).status_code == 200
    assert world.keycloak.refreshes() == sorted(BOTH * 2)
    assert (await browser.send("GET", LIST)).status_code == 200
    assert world.keycloak.refreshes() == sorted(BOTH * 2)


async def test_the_used_side_alone_lacks_an_answer(world: World) -> None:
    browser = await logged_in(world, 1, 290)
    world.keycloak.answers = {("refresh_token", CHAT): broken}
    check_problem(await browser.send("GET", LIST), 503, "identity_unavailable")
    assert (await browser.send("GET", INBOX)).status_code == 200
    assert len(world.api.received) == 0


@pytest.mark.parametrize(
    "claims", [{"preferred_username": "lead-choi"}, {"sid": "another"}, {"azp": "account"}]
)
async def test_a_renewed_token_of_another_person_ends_the_session(
    world: World, claims: dict[str, str]
) -> None:
    browser = await logged_in(world, 20, 20)
    world.keycloak.claims = {DESK: claims}
    check_problem(await browser.send("GET", LIST), 401, "login_required")
    assert world.relayed() == 0
    assert world.logs.reasons("session.ended") == ["different_person"]


async def test_logging_out_while_a_request_waits_for_the_renewal(world: World) -> None:
    browser = await logged_in(world, 20, 20)
    world.keycloak.hold = asyncio.Event()
    waiting = [
        asyncio.create_task(browser.send("POST", LIST, json={})),
        asyncio.create_task(browser.send("GET", INBOX)),
        asyncio.create_task(browser.send("GET", "/me")),
    ]
    await world.keycloak.waiting.wait()
    before = set(world.keycloak.refreshable)
    # Keycloak이 로그아웃에 답하지 않아서 갱신이 되는 경우다.
    world.keycloak.answers = {("logout", client): broken for client in BOTH}
    assert (await browser.send("POST", "/logout")).json() == {"keycloak": "unknown"}
    for answer in await asyncio.gather(*waiting):
        check_problem(answer, 401, "login_required")
    world.keycloak.answers = {}
    world.keycloak.hold.set()
    await world.console.sessions.settle()
    # 새로 받은 것도 로그아웃했고 아무것도 넘어가지 않았다.
    new = set(world.keycloak.refreshable) - before
    assert len(new) == 2 and set(world.keycloak.logged_out) == new
    assert world.relayed() == 0


async def test_a_new_login_during_the_renewal_is_not_logged_out(world: World) -> None:
    """같은 Keycloak 로그인으로 다시 들어왔다. 앞 세션의 갱신 결과는 버리기만 한다."""
    browser = await logged_in(world, 20, 20)
    world.keycloak.hold = asyncio.Event()
    waiting = asyncio.create_task(browser.send("GET", LIST))
    await world.keycloak.waiting.wait()
    first = await browser.through_keycloak(await browser.send("GET", "/login"))
    assert (await browser.through_keycloak(first)).status_code == 303
    check_problem(await waiting, 401, "login_required")
    world.keycloak.hold.set()
    await world.console.sessions.settle()
    assert world.keycloak.logged_out == []
    await browser.open_page()
    assert (await browser.send("GET", LIST)).status_code == 200
