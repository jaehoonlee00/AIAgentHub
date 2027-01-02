"""화면의 파일과 모든 답에 붙는 헤더, 여는 경로가 계약과 같은지."""

import re
from pathlib import Path

import pytest
from aiagenthub_console import routes
from aiagenthub_console.web import Web, WebError

from .conftest import INDEX, OPENAPI, REQUEST_ID, SESSION_ID, World, check_problem

METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE")
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
SCREENS = [
    "/",
    "/approvals",
    f"/sessions/{SESSION_ID}",
    f"/approvals/{REQUEST_ID}",
    f"/transfers/{REQUEST_ID}",
]


def in_contract() -> dict[str, set[str]]:
    return {
        path: {name.upper() for name in item if name.upper() in METHODS}
        for path, item in OPENAPI["paths"].items()
    }


def test_opens_what_the_contract_lists() -> None:
    opened: dict[str, set[str]] = {}
    for route in routes.ROUTES:
        opened.setdefault(route.template, set()).add(route.method)
    assert opened == in_contract()


def test_the_paths_without_login_are_the_ones_in_the_contract() -> None:
    free = {
        (method.upper(), path)
        for path, item in OPENAPI["paths"].items()
        for method, operation in item.items()
        if isinstance(operation, dict) and operation.get("security") == []
    }
    kinds = ("screen", "asset", "health", "login", "callback")
    assert free == {(r.method, r.template) for r in routes.ROUTES if r.kind in kinds}


async def test_answers_every_method_as_the_contract_says(world: World) -> None:
    """표가 아니라 도는 서버에 묻는다. 405가 아니면 여는 메서드다."""
    browser = await world.browser()
    numbers = {"session_id": SESSION_ID, "request_id": REQUEST_ID, "name": "a-12345678.js"}
    for template, listed in in_contract().items():
        path = template.format_map(numbers)
        answers = {method: await browser.send(method, path) for method in METHODS}
        assert {method for method, a in answers.items() if a.status_code != 405} == listed, path
        for answer in answers.values():
            assert answer.headers["content-security-policy"] == CSP
            assert answer.headers["x-content-type-options"] == "nosniff"
            assert answer.headers["referrer-policy"] == "no-referrer"
            assert answer.headers["cross-origin-opener-policy"] == "same-origin"
            assert answer.headers["cross-origin-resource-policy"] == "same-origin"
            if template != "/assets/{name}":
                assert answer.headers["cache-control"] == "no-store"
            assert "server" not in answer.headers
    assert world.relayed() == 0


async def test_screens_are_the_same_empty_page_for_everyone(world: World) -> None:
    for browser in (await world.browser(), await world.logged_in()):
        for path in SCREENS:
            answer = await browser.send("GET", path, headers={"Sec-Fetch-Site": "cross-site"})
            assert (answer.status_code, answer.content) == (200, INDEX)
            assert answer.headers["content-type"] == "text/html; charset=utf-8"
    for path in ("/sessions/x", "/approvals/TRQ-1", f"/transfers/{REQUEST_ID}%0a"):
        answer = await browser.send("GET", path)
        assert answer.status_code == 404 and "text/html" in answer.headers["content-type"]
        assert not re.search(r"<script|<style|style=", answer.text)
    assert world.relayed() == 0


async def test_assets_come_from_the_list(world: World) -> None:
    browser = await world.browser()
    answer = await browser.send("GET", "/assets/a-12345678.js")
    assert (answer.status_code, answer.content) == (200, b"1")
    assert answer.headers["content-type"] == "text/javascript; charset=utf-8"
    assert answer.headers["cache-control"] == "public, max-age=31536000, immutable"
    for name in ("b.js", "index.html", "%2e%2e%2findex.html", "..", "x" * 201):
        request = browser.request("GET", "/")
        request.extensions["target"] = f"/assets/{name}".encode()  # 글자 그대로 보낸다
        missing = await browser.client.send(request)
        check_problem(missing, 404, "not_found")
        assert missing.headers["cache-control"] == "no-store"


def build(directory: Path) -> Path:
    (directory / "assets").mkdir(parents=True)
    (directory / "index.html").write_bytes(INDEX)
    for name in ("index-12345678.js", "index-12345678.css", "licenses-12345678.txt", "f-1.woff2"):
        (directory / "assets" / name).write_bytes(name.encode())
    return directory


def test_reads_the_build_once(tmp_path: Path) -> None:
    web = Web.read(str(build(tmp_path / "web")))
    assert web.index == INDEX
    assert {name: kind for name, (_, kind) in web.assets.items()} == {
        "index-12345678.js": "text/javascript; charset=utf-8",
        "index-12345678.css": "text/css; charset=utf-8",
        "licenses-12345678.txt": "text/plain; charset=utf-8",
        "f-1.woff2": "font/woff2",
    }


@pytest.mark.parametrize("wrong", ["nothing", "no index", "no assets", "nested", "name"])
def test_does_not_take_another_shape(tmp_path: Path, wrong: str) -> None:
    root = build(tmp_path / "web")
    match wrong:
        case "nothing":
            root = tmp_path / "elsewhere"
        case "no index":
            (root / "index.html").unlink()
        case "no assets":
            (root / "assets").rename(tmp_path / "moved")
        case "nested":
            (root / "assets" / "deeper").mkdir()
        case "name":
            (root / "assets" / "한글.js").write_text("")
    with pytest.raises(WebError):
        Web.read(str(root))
