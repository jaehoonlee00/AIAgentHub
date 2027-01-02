"""요청을 받아들이는 규칙. 걸린 요청마다 두 서비스가 받은 것이 0건인지 본다."""

import asyncio
from typing import Any

import pytest

from .conftest import REQUEST_ID, SESSION_ID, World, check_problem

READS = [
    "/api/v1/sessions",
    f"/api/v1/sessions/{SESSION_ID}",
    f"/api/v1/sessions/{SESSION_ID}/events",
    "/desk/v1/transfer-requests",
    f"/desk/v1/transfer-requests/{REQUEST_ID}",
    f"/desk/v1/transfer-requests/{REQUEST_ID}/trail",
]
CHANGES = [
    "/api/v1/sessions",
    f"/api/v1/sessions/{SESSION_ID}/messages",
    f"/api/v1/sessions/{SESSION_ID}/resume",
    f"/desk/v1/transfer-requests/{REQUEST_ID}/approve",
    f"/desk/v1/transfer-requests/{REQUEST_ID}/reject",
]
RELAYED = [("GET", path) for path in READS] + [("POST", path) for path in CHANGES]
GUARDED = [*RELAYED, ("POST", "/logout")]


async def still_logged_in(world: World, browser: Any) -> None:
    """거절된 로그아웃이 세션을 끊지 않았고, 어느 것도 넘어가지 않았다."""
    assert world.relayed() == 0 and world.keycloak.logged_out == []
    assert (await browser.send("GET", "/me")).status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1:{port}", "localhost", "LOCALHOST:{port}", "evil:80"])
async def test_host_must_be_the_console(world: World, host: str) -> None:
    browser = await world.logged_in()
    headers = {"Host": host.format(port=world.origin.rsplit(":", 1)[1])}
    screens = ["/", "/approvals", f"/sessions/{SESSION_ID}", "/login", "/callback", "/me"]
    for method, path in [*GUARDED, *(("GET", p) for p in [*screens, "/assets/a-12345678.js"])]:
        answer = await browser.send(method, path, headers=headers)
        check_problem(answer, 400, "invalid_request")
        assert "set-cookie" not in answer.headers
    assert (await browser.send("GET", "/healthz", headers=headers)).status_code == 200
    await still_logged_in(world, browser)


@pytest.mark.parametrize(
    "origin", [None, "null", "http://127.0.0.1:8020", "http://localhost:1", "ORIGIN/", "UPPER"]
)
async def test_changes_come_from_the_console(world: World, origin: str | None) -> None:
    browser = await world.logged_in()
    if origin is not None:
        origin = origin.replace("ORIGIN", world.origin).replace("UPPER", world.origin.upper())
    for path in [*CHANGES, "/logout"]:
        answer = await browser.send("POST", path, headers={"Origin": origin})
        check_problem(answer, 403, "not_from_console")
    await still_logged_in(world, browser)


async def test_two_origins_are_refused(world: World) -> None:
    browser = await world.logged_in()
    request = browser.request("POST", "/logout")
    request.headers = type(request.headers)(
        [*request.headers.multi_items(), ("origin", "http://evil.example")]
    )
    check_problem(await browser.client.send(request), 403, "not_from_console")
    await still_logged_in(world, browser)


@pytest.mark.parametrize("site", ["same-site", "cross-site", "none"])
async def test_reads_come_from_the_console_too(world: World, site: str) -> None:
    browser = await world.logged_in()
    for method, path in [*GUARDED, ("GET", "/me")]:
        answer = await browser.send(method, path, headers={"Sec-Fetch-Site": site})
        check_problem(answer, 403, "not_from_console")
    await still_logged_in(world, browser)


async def test_a_browser_that_does_not_send_fetch_metadata(world: World) -> None:
    browser = await world.logged_in()
    answer = await browser.send("GET", "/api/v1/sessions", headers={"Sec-Fetch-Site": None})
    assert answer.status_code == 200


async def test_needs_exactly_one_known_session(world: World) -> None:
    browser = await world.logged_in()
    good = browser.cookies["console_session"]
    for value in (None, "unknown", f"{good}; console_session={good}", f"x; console_session={good}"):
        cookie = value and f"console_session={value}"
        for method, path in [*GUARDED, ("GET", "/me")]:
            answer = await browser.send(method, path, headers={"Cookie": cookie})
            check_problem(answer, 401, "login_required")
    await still_logged_in(world, browser)


async def test_reads_and_changes_need_the_key_of_this_login(world: World) -> None:
    browser, other = await world.logged_in(), await world.logged_in("lead-choi")
    for key in (None, "x", other.page_key, browser.page_key[:-1], "é" * 43):
        for method, path in GUARDED:
            headers = {"X-Console": key and key.encode("latin-1")}
            check_problem(await browser.send(method, path, headers=headers), 403, "page_outdated")
    await still_logged_in(world, browser)


async def test_the_page_before_cannot_act_as_the_next_person(world: World) -> None:
    """쿠키 상자를 함께 쓰는 다른 탭에서 사람이 바뀌었다."""
    tab = await world.logged_in("lead-park")
    before = tab.page_key
    await tab.log_in("lead-choi")
    for method, path in RELAYED:
        check_problem(await tab.send(method, path), 403, "page_outdated")
    assert world.relayed() == 0
    me = (await tab.send("GET", "/me")).json()
    assert me["user"] == "lead-choi" and me["page_key"] != before


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/nowhere", 404, "not_found"),
        ("GET", "/api/v1/sessions/", 404, "not_found"),
        ("GET", "/api/v1/agents", 404, "not_found"),
        ("GET", "/api/healthz", 404, "not_found"),
        ("GET", "//api/v1/sessions", 404, "not_found"),
        ("GET", "/api/v1/sessions/..%2f..%2fhealthz", 400, "invalid_request"),
        ("GET", "/desk/v1/transfer-requests/../sessions", 404, "not_found"),
        ("GET", f"/desk/v1/transfer-requests/{REQUEST_ID}%0A", 400, "invalid_request"),
        ("GET", f"/desk/v1/transfer-requests/{REQUEST_ID.lower()}", 400, "invalid_request"),
        ("POST", "/desk/v1/transfer-requests/TRQ-1/approve", 400, "invalid_request"),
        ("GET", f"/api/v1/sessions/{SESSION_ID.upper()}", 400, "invalid_request"),
        ("GET", f"/api/v1/sessions/urn:uuid:{SESSION_ID}", 400, "invalid_request"),
        ("GET", f"/api/v1/sessions/{{{SESSION_ID}}}", 400, "invalid_request"),
        ("GET", f"/api/v1/sessions/{SESSION_ID.replace('-', '')}", 400, "invalid_request"),
        ("DELETE", f"/api/v1/sessions/{SESSION_ID}", 405, "method_not_allowed"),
        ("GET", "/logout", 405, "method_not_allowed"),
        ("OPTIONS", "/api/v1/sessions", 405, "method_not_allowed"),
        ("PUT", f"/desk/v1/transfer-requests/{REQUEST_ID}/approve", 405, "method_not_allowed"),
    ],
)
async def test_takes_only_what_the_contract_lists(
    world: World, method: str, path: str, status: int, code: str
) -> None:
    browser = await world.logged_in()
    request = browser.request(method, "/")
    request.extensions["target"] = path.encode()  # httpx가 경로를 고치지 않게 글자 그대로
    answer = await browser.client.send(request)
    check_problem(answer, status, code)
    assert ("allow" in answer.headers) == (status == 405)
    assert not [name for name in answer.headers if name.startswith("access-control")]
    await still_logged_in(world, browser)


async def test_checks_the_number_before_the_person(world: World) -> None:
    answer = await (await world.browser()).send("GET", "/api/v1/sessions/x")
    check_problem(answer, 400, "invalid_request")


async def test_body_up_to_64_kib(world: World) -> None:
    browser = await world.logged_in()
    limit = 64 * 1024
    path = f"/api/v1/sessions/{SESSION_ID}/messages"
    check_problem(
        await browser.send("POST", path, content=b"x" * (limit + 1)), 400, "invalid_request"
    )
    await still_logged_in(world, browser)
    assert (await browser.send("POST", path, content=b"x" * limit)).status_code == 200
    assert world.api.received[0].body == b"x" * limit


async def test_logs_why_without_what(world: World) -> None:
    browser = await world.logged_in()
    path = f"/desk/v1/transfer-requests/{REQUEST_ID}/approve"
    await browser.send("POST", path, headers={"Origin": "http://evil.example"})
    await browser.send("POST", path, headers={"Sec-Fetch-Site": "same-site"})
    await browser.send("POST", path, headers={"X-Console": "x"})
    await browser.send("POST", path, headers={"Cookie": "console_session=x"})
    await browser.send("GET", "/me", headers={"Cookie": None})  # 늘 있는 일이라 남기지 않는다
    assert world.logs.reasons("relay.refused") == ["origin", "fetch_site", "page_key", "session"]
    for hidden in ("evil", REQUEST_ID, "/desk", "approve"):
        assert hidden not in "".join(world.logs.lines)


async def test_a_bug_is_a_problem_without_its_words(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser = await world.logged_in()

    async def crash(*_: object) -> str:
        raise RuntimeError(f"secret {browser.page_key}")

    monkeypatch.setattr(world.console.sessions, "access", crash)
    answer = await browser.send("GET", "/api/v1/sessions")
    check_problem(answer, 500, "internal_error")
    assert "secret" not in answer.text and answer.headers["cache-control"] == "no-store"
    assert world.logs.events[-1][0] == "request.crashed" and "secret" not in world.logs.lines[-1]
    await asyncio.sleep(0)
