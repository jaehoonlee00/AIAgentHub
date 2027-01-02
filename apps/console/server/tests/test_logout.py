"""로그아웃과, 그때 열려 있던 것들."""

import asyncio

import pytest
from aiagenthub_console import keycloak

from .conftest import REQUEST_ID, World, check_problem
from .fakes import broken
from .test_relay import APPROVE, INBOX, LIST, open_stream


async def test_ends_here_and_at_keycloak(world: World) -> None:
    browser = await world.logged_in()
    used = dict(browser.cookies)
    answer = await browser.send("POST", "/logout")
    assert (answer.status_code, answer.json()) == (200, {"keycloak": "ended"})
    assert "console_session" not in browser.cookies
    assert sorted(world.keycloak.logged_out) == sorted(world.keycloak.refreshable)
    browser.cookies = used
    for method, path in (("GET", "/me"), ("GET", LIST), ("POST", APPROVE), ("POST", "/logout")):
        check_problem(await browser.send(method, path), 401, "login_required")
    assert world.relayed() == 0
    assert world.logs.reasons("session.ended") == ["logout"]


async def test_works_after_the_tokens_have_ended(world: World) -> None:
    world.keycloak.lifetime = {"aiagenthub-chat": 40, "aiagenthub-desk": 40}
    browser = await world.logged_in()
    for tokens in world.console.sessions._held.values():
        for held in tokens.tokens.values():
            held.expires = 0
    assert (await browser.send("POST", "/logout")).json() == {"keycloak": "ended"}
    assert world.keycloak.refreshes() == []


async def test_keycloak_without_an_answer_is_unknown_not_an_error(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser = await world.logged_in()
    world.keycloak.answers = {
        ("logout", client): broken for client in ("aiagenthub-chat", "aiagenthub-desk")
    }
    answer = await browser.send("POST", "/logout")
    assert (answer.status_code, answer.json()) == (200, {"keycloak": "unknown"})
    assert "console_session" not in browser.cookies

    other = await world.logged_in("fin-kim")
    monkeypatch.setattr(keycloak, "ANSWER_SECONDS", 0.0)
    used = dict(other.cookies)
    answer = await other.send("POST", "/logout")
    assert (answer.status_code, answer.json()) == (200, {"keycloak": "unknown"})
    other.cookies = used
    check_problem(await other.send("GET", "/me"), 401, "login_required")


async def test_closes_the_open_stream_and_the_pending_read(world: World) -> None:
    browser, bystander = await world.logged_in(), await world.logged_in("fin-kim")
    stream, kept = await open_stream(browser), await open_stream(bystander)
    world.desk.hold = asyncio.Event()
    reading = asyncio.create_task(browser.send("GET", INBOX))
    await world.desk.arrived.wait()
    assert (await browser.send("POST", "/logout")).status_code == 200
    assert await stream.next() is None
    check_problem(await reading, 401, "login_required")
    async with asyncio.timeout(3):
        await world.desk.dropped.wait()
    # 남의 스트림은 그대로다.
    await world.api.chunks.put(b"data: 1\n\n")
    await world.api.chunks.put(b"data: 1\n\n")
    assert await kept.next() == b"data: 1\n\n"
    await kept.answer.aclose()


async def test_a_change_already_sent_goes_on_without_showing_the_result(world: World) -> None:
    browser = await world.logged_in()
    world.desk.hold = asyncio.Event()
    approving = asyncio.create_task(browser.send("POST", APPROVE))
    await world.desk.arrived.wait()
    assert (await browser.send("POST", "/logout")).status_code == 200
    # 반영됐을 수 있으므로 "넘긴 것이 없다"는 401이 아니다.
    check_problem(await approving, 504, "result_unknown")
    world.desk.hold.set()
    async with asyncio.timeout(3):
        while not world.desk.finished:
            await asyncio.sleep(0.01)
    assert world.desk.finished == [f"/v1/transfer-requests/{REQUEST_ID}/approve"]


async def test_a_new_login_closes_the_stream_of_the_person_before(world: World) -> None:
    browser = await world.logged_in("fin-kim")
    stream = await open_stream(browser)
    assert (await browser.log_in("lead-choi")).status_code == 303
    assert await stream.next() is None
