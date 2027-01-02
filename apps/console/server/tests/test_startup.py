"""두 프로세스를 실제로 띄워 시작, 시작 실패, 로그, 끝내기를 본다."""

import asyncio
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from .conftest import Browser
from .fakes import FakeKeycloak, FakeService, address, listen, quiet, running
from .test_relay import APPROVE, open_stream
from .test_screens import build


def closed_port() -> int:
    with listen() as probe:
        return probe.getsockname()[1]


class Process:
    def __init__(self, directory: Path, args: list[str], env: dict[str, str]) -> None:
        self.output, self.errors = directory / "stdout.log", directory / "stderr.log"
        with self.output.open("wb") as out, self.errors.open("wb") as err:
            self.process = subprocess.Popen(
                [sys.executable, "-m", *args], env=env, stdout=out, stderr=err
            )

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.read_text("utf-8").splitlines()]

    def wait_started(self) -> "Process":
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if "service.started" in self.output.read_text("utf-8"):
                return self
            assert self.process.poll() is None, self.output.read_text("utf-8")
            time.sleep(0.05)
        raise AssertionError(self.output.read_text("utf-8"))

    def stop(self) -> None:
        self.process.send_signal(signal.SIGTERM)
        assert self.process.wait(timeout=10) == 0
        assert self.errors.read_text("utf-8") == ""


@pytest.fixture
def launch(tmp_path: Path) -> Iterator[Callable[..., Process]]:
    started: list[Process] = []
    nowhere = f"http://127.0.0.1:{closed_port()}"
    base = {
        "PATH": os.environ["PATH"],
        "CONSOLE_ORIGIN": "http://localhost:8020",
        "OIDC_ISSUER": "http://127.0.0.1:18080/realms/aiagenthub",
        "OIDC_BACKCHANNEL_URL": f"{nowhere}/realms/aiagenthub",
        "CONSOLE_API_URL": nowhere,
        "CONSOLE_APPROVALS_URL": nowhere,
        "CONSOLE_WEB_DIR": str(build(tmp_path / "web")),
    }

    def start(*args: str, **changes: str | None) -> Process:
        env = {key: value for key, value in (base | changes).items() if value is not None}
        directory = tmp_path / f"process-{len(started)}"
        directory.mkdir()
        process = Process(directory, list(args), env)
        started.append(process)
        return process

    yield start
    for process in started:
        process.process.kill()
        process.process.wait()


def test_starts_before_keycloak_and_keeps_no_access_log(launch: Callable[..., Process]) -> None:
    port = closed_port()
    origin = f"http://localhost:{port}"
    process = launch("aiagenthub_console", "--port", str(port), CONSOLE_ORIGIN=origin)
    process.wait_started()
    with httpx.Client(base_url=origin, trust_env=False) as client:
        assert client.get("/healthz").status_code == 200
        login = client.get("/login")
        state = re.search(r"state=([\w-]+)", login.headers["location"])
        assert login.status_code == 303 and state is not None
        answer = client.get("/callback", params={"state": state[1], "code": "CODE-SECRET"})
        assert answer.status_code == 503  # Keycloak에 닿지 못했다
        assert client.get("/callback?state=STATE-SECRET&code=CODE-SECRET").status_code == 400
    process.stop()
    lines = process.lines()
    assert [(line["event"], line.get("reason")) for line in lines] == [
        ("service.started", None),
        ("keycloak.failed", None),
        ("login.refused", "identity_unavailable"),
        ("login.refused", "unknown_state"),
        ("service.stopped", None),
    ]
    assert all(line["service"] == "console" for line in lines)
    written = process.output.read_text("utf-8")
    for hidden in ("SECRET", state[1], "callback", "http://"):
        assert hidden not in written


async def test_stopping_waits_for_a_change_and_not_for_a_stream(
    launch: Callable[..., Process],
) -> None:
    keycloak, api, desk = FakeKeycloak(), FakeService(), FakeService()
    sockets = [listen() for _ in range(3)]
    servers = [quiet(fake.app) for fake in (keycloak, api, desk)]
    port = closed_port()
    origin = f"http://localhost:{port}"
    async with running(*zip(servers, sockets, strict=True)):
        process = launch(
            "aiagenthub_console",
            "--port",
            str(port),
            CONSOLE_ORIGIN=origin,
            OIDC_BACKCHANNEL_URL=f"{address(sockets[0])}/realms/aiagenthub",
            CONSOLE_API_URL=address(sockets[1]),
            CONSOLE_APPROVALS_URL=address(sockets[2]),
        ).wait_started()
        async with httpx.AsyncClient(base_url=origin, timeout=20, trust_env=False) as client:
            browser = Browser(client, origin, keycloak)
            await browser.log_in()
            await browser.open_page()
            stream = await open_stream(browser)
            desk.hold = asyncio.Event()
            approving = asyncio.create_task(browser.send("POST", APPROVE))
            await desk.arrived.wait()
            process.process.send_signal(signal.SIGTERM)
            assert await stream.next() is None  # 답을 기다리는 사이에 먼저 닫힌다
            await asyncio.sleep(1.5)
            assert not approving.done()
            desk.hold.set()
            assert (await approving).status_code == 200
        assert await asyncio.to_thread(process.process.wait, 10) == 0
    assert process.lines()[-1]["event"] == "service.stopped"


@pytest.mark.parametrize(
    "variable",
    [
        "CONSOLE_ORIGIN",
        "OIDC_ISSUER",
        "OIDC_BACKCHANNEL_URL",
        "CONSOLE_API_URL",
        "CONSOLE_APPROVALS_URL",
        "CONSOLE_WEB_DIR",
    ],
)
def test_names_the_variable_that_is_missing_or_wrong(
    launch: Callable[..., Process], variable: str
) -> None:
    wrong = {
        "CONSOLE_ORIGIN": [
            "http://localhost:8020/",
            "http://localhost:80",
            "https://localhost:443",
            "http://LOCALHOST:8020",
            "http://localhost:99999",
            "localhost:8020",
        ],
        "OIDC_ISSUER": ["http://127.0.0.1:18080/realms/aiagenthub/"],
        "CONSOLE_WEB_DIR": ["/nowhere"],
    }.get(variable, ["ftp://x", "http://u:SECRET@x", "http://x?y=1", "http://x:port"])
    started = [
        (value, launch("aiagenthub_console", **{variable: value})) for value in (None, "", *wrong)
    ]
    for value, process in started:
        assert process.process.wait(timeout=20) == 1, value
        assert process.errors.read_text("utf-8") == ""
        assert [(line["event"], line["variable"]) for line in process.lines()] == [
            ("config.invalid", variable)
        ], value
        assert "SECRET" not in process.output.read_text("utf-8")


def test_a_port_in_use_is_a_startup_failure(launch: Callable[..., Process]) -> None:
    with listen() as taken:
        port = str(taken.getsockname()[1])
        for args in (["aiagenthub_console"], ["aiagenthub_console.hop"]):
            process = launch(*args, "--port", port)
            assert process.process.wait(timeout=20) == 1
            assert [line["event"] for line in process.lines()] == ["startup.failed"]
            assert process.errors.read_text("utf-8") == ""


def test_hop_says_that_it_started_and_nothing_it_carried(launch: Callable[..., Process]) -> None:
    port = closed_port()
    with listen() as target:
        address = f"127.0.0.1:{target.getsockname()[1]}"
        args = ("aiagenthub_console.hop", "--port", str(port), "--target", address)
        process = launch(*args).wait_started()
        with socket.create_connection(("127.0.0.1", port), timeout=5) as near:
            near.sendall(b"CONTENT")
            far, _ = target.accept()
            with far:
                far.settimeout(5)
                assert far.recv(100) == b"CONTENT"
                process.stop()  # 이어 둔 연결이 있어도 끝난다
    lines = process.lines()
    assert [(line["service"], line["event"]) for line in lines] == [
        ("api-hop", "service.started"),
        ("api-hop", "service.stopped"),
    ]
    assert "CONTENT" not in process.output.read_text("utf-8")
