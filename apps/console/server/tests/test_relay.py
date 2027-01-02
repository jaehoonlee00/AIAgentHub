"""넘기기. 넘긴 것과 돌려준 것을 본다."""

import asyncio
import json
import socket
from collections.abc import AsyncIterator

import httpx
import pytest
from aiagenthub_console import app as app_module
from aiagenthub_console import relay
from aiagenthub_console.app import open_client
from starlette.responses import JSONResponse, RedirectResponse, Response

from .conftest import REQUEST_ID, SESSION_ID, Browser, World, check_problem
from .fakes import listen

LIST, INBOX = "/api/v1/sessions", "/desk/v1/transfer-requests"
EVENTS = f"{LIST}/{SESSION_ID}/events"
APPROVE = f"{INBOX}/{REQUEST_ID}/approve"


async def test_rebuilds_the_headers(world: World) -> None:
    browser = await world.logged_in()
    sent = {
        "Authorization": "Bearer stolen",
        "X-User-Id": "ops-han",
        "X-Forwarded-For": "10.0.0.1",
        "X-Forwarded-User": "ops-han",
        "Forwarded": "for=10.0.0.1",
        "Accept-Language": "ko",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
        "Last-Event-ID": "7",
    }
    body = '{"reason":  "다음 분기에"}'.encode()
    await browser.send("POST", f"{INBOX}/{REQUEST_ID}/reject", headers=sent, content=body)
    received = world.desk.received[0]
    assert (received.method, received.path, received.query, received.body) == (
        "POST",
        f"/v1/transfer-requests/{REQUEST_ID}/reject",
        "",
        body,
    )
    assert {name for name, _ in received.headers} == {
        "host",
        "connection",
        "content-length",
        "accept-encoding",
        "user-agent",
        "authorization",
        "accept",
        "content-type",
        "last-event-id",
    }
    assert received.header("content-type") == "application/json; charset=utf-8"
    assert received.header("accept") == "application/json"
    assert received.header("last-event-id") == "7"
    assert received.header("accept-encoding") == "identity"
    assert received.header("host") != world.origin.removeprefix("http://")
    token = (received.header("authorization") or "").removeprefix("Bearer ")
    assert token in world.keycloak.secrets and world.api.received == []


@pytest.mark.parametrize(
    ("path", "passed"),
    [
        (f"{INBOX}?status=approved", "status=approved"),
        (f"{INBOX}?user=ops-han&status=pending&x=1", "status=pending"),
        # 둘 이상이면 승인 창구가 400으로 답한다. 콘솔이 고르지 않는다.
        (f"{INBOX}?status=pending&status=approved", "status=pending&status=approved"),
        (f"{INBOX}?status=a%26user%3Dops-han", "status=a%26user%3Dops-han"),
        (f"{LIST}?status=approved", ""),
        (f"{INBOX}/{REQUEST_ID}?status=approved", ""),
    ],
)
async def test_passes_one_query_argument(world: World, path: str, passed: str) -> None:
    browser = await world.logged_in()
    assert (await browser.send("GET", path)).status_code == 200
    (received,) = world.api.received + world.desk.received
    assert received.query == passed


async def test_gives_the_answer_as_it_is(world: World) -> None:
    browser = await world.logged_in()
    body = json.dumps({"code": "already_decided"}).encode()
    world.desk.answer = lambda: Response(
        body,
        409,
        {"Set-Cookie": "a=b; Path=/", "X-Internal": "1", "WWW-Authenticate": "Bearer"},
        "application/problem+json",
    )
    answer = await browser.send("POST", APPROVE)
    assert (answer.status_code, answer.content) == (409, body)
    assert answer.headers["content-type"] == "application/problem+json"
    assert answer.headers["cache-control"] == "no-store"
    for name in ("set-cookie", "x-internal", "www-authenticate"):
        assert name not in answer.headers
    # 서비스가 심은 쿠키가 다음 요청에 실리지 않는다.
    await browser.send("GET", INBOX)
    assert world.desk.received[-1].header("cookie") is None


async def test_does_not_send_again(world: World) -> None:
    browser = await world.logged_in()
    world.api.answer = lambda: JSONResponse({"code": "invalid_token"}, 401)
    world.desk.answer = lambda: RedirectResponse("/v1/elsewhere", 307)
    answer = await browser.send("GET", LIST)
    assert (answer.status_code, answer.json()) == (401, {"code": "invalid_token"})
    answer = await browser.send("POST", APPROVE)
    assert answer.status_code == 307 and "location" not in answer.headers
    assert world.relayed() == 2
    assert (await browser.send("GET", "/me")).status_code == 200


async def test_a_service_that_is_down(world: World) -> None:
    browser = await world.logged_in()
    with listen() as probe:
        closed = f"http://127.0.0.1:{probe.getsockname()[1]}"
    world.console._upstream["desk"] = closed
    for method, path in (("GET", INBOX), ("POST", APPROVE)):
        check_problem(await browser.send(method, path), 503, "service_unreachable")
    assert (await browser.send("GET", LIST)).status_code == 200  # 대화는 그대로 된다
    lines = [json.loads(line) for line in world.logs.lines if "relay.failed" in line]
    assert [(line["upstream"], line["error_type"]) for line in lines] == [
        ("desk", "ConnectError")
    ] * 2


async def test_a_service_that_cannot_be_connected_in_time(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """연결하지 못했으면 승인도 넘긴 것이 없다."""
    browser = await world.logged_in()
    monkeypatch.setattr(world.console.relay._http, "timeout", httpx.Timeout(5, connect=0.3))
    with socket.create_server(("127.0.0.1", 0), backlog=0) as full:
        # 받아 주지 않는 연결로 줄을 채우면 다음 연결은 답을 얻지 못한다.
        waiting = [socket.socket() for _ in range(3)]
        for one in waiting:
            one.setblocking(False)
            one.connect_ex(full.getsockname())
        world.console._upstream["desk"] = f"http://127.0.0.1:{full.getsockname()[1]}"
        check_problem(await browser.send("POST", APPROVE), 503, "service_unreachable")
        for one in waiting:
            one.close()
    assert '"error_type": "ConnectTimeout"' in world.logs.lines[-2] + world.logs.lines[-1]


async def test_does_not_use_a_proxy(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """환경 변수의 프록시로 사람의 토큰이 나가지 않는다."""
    with listen() as probe:
        proxy = f"http://127.0.0.1:{probe.getsockname()[1]}"
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, proxy)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    async with open_client() as http:
        answer = await http.get(f"{world.console._upstream['api']}/v1/sessions")
    assert answer.status_code == 200


async def dropping() -> AsyncIterator[str]:
    """연결은 받고 답 없이 끊는 서비스. api-hop 뒤의 runtime이 내려간 것과 같다."""

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(1)
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    server.close()


async def test_an_answer_that_never_comes(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """바꾸는 요청은 반영됐을 수 있다고, 조회는 바뀐 것이 없다고 한다."""
    browser = await world.logged_in()
    async for address in dropping():
        world.console._upstream["desk"] = address
        check_problem(await browser.send("GET", INBOX), 503, "service_unreachable")
        check_problem(await browser.send("POST", APPROVE), 504, "result_unknown")
    monkeypatch.setattr(relay, "CONNECT_SECONDS", 0.1)
    monkeypatch.setattr(relay, "ANSWER_SECONDS", 0.1)
    world.api.hold = asyncio.Event()
    check_problem(await browser.send("GET", LIST), 503, "service_unreachable")
    check_problem(await browser.send("POST", LIST), 504, "result_unknown")
    assert len(world.api.received) == 2


async def test_does_not_keep_connections(world: World) -> None:
    """서비스가 막 닫은 연결을 다시 쓰면 보내지 않은 승인이 결과를 모름이 된다."""
    browser = await world.logged_in()
    await browser.send("GET", LIST)
    pool = world.console.relay._http._transport._pool  # ty: ignore
    assert len(world.api.received) == 1 and pool.connections == []


class Stream:
    """열어 둔 이벤트 스트림."""

    def __init__(self, browser: Browser, answer: httpx.Response) -> None:
        self.answer = answer
        self.chunks = answer.aiter_raw()
        browser.answers.append(answer)

    async def next(self) -> bytes | None:
        async with asyncio.timeout(3):
            return await anext(self.chunks, None)


async def open_stream(browser: Browser, **headers: str) -> Stream:
    request = browser.request("GET", EVENTS, headers={"Accept": "text/event-stream", **headers})
    return Stream(browser, await browser.client.send(request, stream=True))


async def test_passes_events_as_they_come(world: World) -> None:
    browser = await world.logged_in()
    stream = await open_stream(browser, **{"Last-Event-ID": "4"})
    assert stream.answer.status_code == 200
    assert stream.answer.headers["content-type"].startswith("text/event-stream")
    assert stream.answer.headers["cache-control"] == "no-store"
    assert world.api.received[0].header("last-event-id") == "4"
    for number in range(3):
        event = f"id: {number}\ndata: {{}}\n\n".encode()
        await world.api.chunks.put(event)
        assert await stream.next() == event  # 다음 조각을 기다리지 않고 온다
    await world.api.chunks.put(None)  # 위쪽이 끝나면 브라우저의 것도 끝난다
    assert await stream.next() is None


async def test_an_error_instead_of_events(world: World) -> None:
    browser = await world.logged_in()
    world.api.answer = lambda: JSONResponse({"code": "session_not_found"}, 404)
    answer = await browser.send("GET", EVENTS)
    assert (answer.status_code, answer.json()) == (404, {"code": "session_not_found"})


async def test_a_browser_that_leaves_ends_the_stream_and_reads(world: World) -> None:
    browser = await world.logged_in()
    stream = await open_stream(browser)
    await world.api.chunks.put(b"data: 1\n\n")
    await stream.next()
    await stream.answer.aclose()
    await world.api.chunks.put(b"data: 2\n\n")
    async with asyncio.timeout(3):
        await world.api.dropped.wait()

    world.desk.hold = asyncio.Event()
    reading = asyncio.create_task(browser.send("GET", INBOX))
    await world.desk.arrived.wait()
    reading.cancel()
    async with asyncio.timeout(3):
        await world.desk.dropped.wait()


async def test_a_browser_that_leaves_does_not_stop_a_change(world: World) -> None:
    browser = await world.logged_in()
    world.desk.hold = asyncio.Event()
    approving = asyncio.create_task(browser.send("POST", APPROVE))
    await world.desk.arrived.wait()
    approving.cancel()
    await asyncio.sleep(0.1)
    world.desk.hold.set()
    async with asyncio.timeout(3):
        while not world.desk.finished:
            await asyncio.sleep(0.01)
    assert not world.desk.dropped.is_set()


async def test_a_silent_stream_is_closed(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    assert relay.SILENCE_SECONDS == 45
    monkeypatch.setattr(relay, "SILENCE_SECONDS", 0.3)
    async with app_module.open_client() as http:
        world.console.relay._http = http
        browser = await world.logged_in()
        stream = await open_stream(browser)
        await world.api.chunks.put(b"data: 1\n\n")
        assert await stream.next() == b"data: 1\n\n"
        assert await stream.next() is None
        async with asyncio.timeout(3):
            await world.api.dropped.wait()
    assert "ReadTimeout" in "".join(world.logs.lines)


async def test_stopping_the_server_closes_streams(world: World) -> None:
    browser = await world.logged_in()
    stream = await open_stream(browser)
    world.console.relay.stopping.set()
    assert await stream.next() is None
