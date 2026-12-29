"""넘기는 프로그램이 출발지와 목적지를 좁히는지 본다. Docker 없이 돈다."""

import asyncio
import contextlib
import importlib.util
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from types import ModuleType

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
ALLOW = "model.example:443"
HEAD = b"CONNECT model.example:443 HTTP/1.1\r\nHost: model.example:443\r\n\r\n"
OK = b"HTTP/1.1 200 Connection Established\r\n\r\n"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("model_relay", TOOLS / "model_relay.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


relay_module = load()


class Upstream:
    """세션의 프록시 자리. 요청마다 answer를 준다. 200을 준 뒤에는 받은 것을 되돌려 준다.

    200이 아닌 답을 준 뒤에도 연결을 닫지 않고 다음 요청을 기다린다.
    """

    def __init__(self) -> None:
        self.answer = OK
        self.requests: list[bytes] = []
        self.received = b""
        self.port = 0

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                self.requests.append(await reader.readuntil(b"\r\n\r\n"))
                writer.write(self.answer)
                if self.answer == OK:
                    break
            while data := await reader.read(1024):
                self.received += data
                writer.write(b"echo:" + data)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        writer.close()


@pytest.fixture
async def upstream() -> AsyncIterator[Upstream]:
    up = Upstream()
    server = await asyncio.start_server(up.handle, "127.0.0.1", 0)
    up.port = server.sockets[0].getsockname()[1]
    async with server:
        yield up


async def start(upstream_port: int, source: object) -> tuple[asyncio.Server, int]:
    async def lookup() -> object:
        return source

    relay = relay_module.Relay(ALLOW, upstream_port, lookup)
    relay.source = source
    server = await asyncio.start_server(relay.handle, "127.0.0.1", 0, limit=8192)
    return server, server.sockets[0].getsockname()[1]


async def ask(port: int, head: bytes, body: bytes = b"") -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(head)
    answer = b""
    try:
        if body:
            answer += await reader.readuntil(b"\r\n\r\n")
            writer.write(body)
            answer += await reader.readexactly(len(b"echo:" + body))
        else:
            answer = await asyncio.wait_for(reader.read(), 5)
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    writer.close()
    return answer


async def test_forwards_allowed_source_and_target(upstream: Upstream) -> None:
    server, port = await start(upstream.port, "127.0.0.1")
    async with server:
        answer = await ask(port, HEAD, b"hello")
    assert answer == OK + b"echo:hello"
    assert upstream.requests == [HEAD]
    assert upstream.received == b"hello"


async def test_request_is_rewritten_not_passed_on(upstream: Upstream) -> None:
    head = HEAD[:-2] + b"Proxy-Authorization: Basic eDp5\r\nContent-Length: 5\r\n\r\n"
    server, port = await start(upstream.port, "127.0.0.1")
    async with server:
        answer = await ask(port, head.replace(b"Host: model", b"Host: other"), b"x")
    assert answer == OK + b"echo:x"
    assert upstream.requests == [HEAD]


@pytest.mark.parametrize(
    "refusal",
    [
        b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n",
        b"HTTP/1.1 403 Forbidden\r\n\r\n",
        b"HTTP/1.1 2000 OK\r\n\r\n",
        b"HTTP/1.1 20 OK\r\n\r\n",
        b"HTTP/2 200\r\n\r\n",
        b"200 OK\r\n\r\n",
    ],
)
async def test_second_request_never_reaches_proxy_after_refusal(
    upstream: Upstream, refusal: bytes
) -> None:
    """프록시가 터널을 열지 않고 연결을 열어 두어도, 같은 연결의 다음 요청은 넘어가지 않는다."""
    upstream.answer = refusal
    server, port = await start(upstream.port, "127.0.0.1")
    async with server:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(HEAD)
        first = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        for request in (
            b"CONNECT other.example:443 HTTP/1.1\r\n\r\n",
            b"GET http://o/ HTTP/1.1\r\n\r\n",
        ):
            with contextlib.suppress(ConnectionError):
                writer.write(request)
                await writer.drain()
        rest = b""
        with contextlib.suppress(ConnectionError):
            rest = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        await asyncio.sleep(0.1)
    assert first.startswith(b"HTTP/1.1 502 ")
    assert rest == b""
    assert upstream.requests == [HEAD]


@pytest.mark.parametrize("source", ["127.0.0.2", None, relay_module.GONE])
async def test_closes_other_source_without_reading(upstream: Upstream, source: object) -> None:
    server, port = await start(upstream.port, source)
    async with server:
        answer = await ask(port, HEAD)
    assert answer == b""
    assert upstream.requests == []


@pytest.mark.parametrize(
    "head",
    [
        b"CONNECT other.example:443 HTTP/1.1\r\n\r\n",
        b"CONNECT model.example:80 HTTP/1.1\r\n\r\n",
        b"CONNECT model.example:443.other.example:443 HTTP/1.1\r\n\r\n",
        b"GET http://model.example:443/ HTTP/1.1\r\nHost: model.example:443\r\n\r\n",
        b"CONNECT model.example:443\r\n\r\n",
        b"CONNECT model.example:443 HTTP/1.9\r\n\r\n",
        b"CONNECT model.example:443 HTTP/1.1junk\r\n\r\n",
        b"CONNECT model.example.:443 HTTP/1.1\r\n\r\n",
        b"connect model.example:443 HTTP/1.1\r\n\r\n",
        b"CONNECT  model.example:443 HTTP/1.1\r\n\r\n",
        b"\xff\xfe\r\n\r\n",
    ],
)
async def test_refuses_other_target(upstream: Upstream, head: bytes) -> None:
    server, port = await start(upstream.port, "127.0.0.1")
    async with server:
        answer = await ask(port, head)
    assert answer.startswith(b"HTTP/1.1 403 ")
    assert upstream.requests == []


async def test_target_is_compared_without_case(upstream: Upstream) -> None:
    server, port = await start(upstream.port, "127.0.0.1")
    async with server:
        answer = await ask(port, HEAD.replace(b"model.example", b"MODEL.Example"), b"x")
    assert answer.endswith(b"echo:x")


async def test_oversized_head_is_dropped(upstream: Upstream) -> None:
    server, port = await start(upstream.port, "127.0.0.1")
    async with server:
        answer = await ask(port, HEAD[:-2] + b"X-Pad: " + b"a" * 20000 + b"\r\n\r\n")
    assert answer == b""
    assert upstream.requests == []


async def test_answers_502_when_proxy_is_gone() -> None:
    closed = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0)
    free = closed.sockets[0].getsockname()[1]
    closed.close()
    await closed.wait_closed()
    server, port = await start(free, "127.0.0.1")
    async with server:
        answer = await ask(port, HEAD)
    assert answer.startswith(b"HTTP/1.1 502 ")


async def test_watch_follows_address_and_returns_when_container_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(relay_module, "POLL_SECONDS", 0)
    answers = iter(["10.0.0.2", None, "10.0.0.3", relay_module.GONE])
    seen = []

    async def lookup() -> object:
        answer = next(answers)
        seen.append(answer)
        return answer

    relay = relay_module.Relay(ALLOW, 1, lookup)
    await asyncio.wait_for(relay.watch(), 5)
    assert seen == ["10.0.0.2", None, "10.0.0.3", relay_module.GONE]
    assert relay.source is relay_module.GONE


@pytest.mark.parametrize(
    ("host", "reason"),
    [
        ("0.0.0.0", "모든 주소에 묶지 않는다"),
        ("::", "모든 주소에 묶지 않는다"),
        ("::0", "모든 주소에 묶지 않는다"),
        ("0:0:0:0:0:0:0:0", "모든 주소에 묶지 않는다"),
        ("", "IP 주소 하나로 준다"),
        ("0", "IP 주소 하나로 준다"),
        ("0.0.0", "IP 주소 하나로 준다"),
        ("localhost", "IP 주소 하나로 준다"),
    ],
)
def test_refuses_to_listen_on_every_address(host: str, reason: str) -> None:
    command = [sys.executable, TOOLS / "model_relay.py", "--listen-port", "1", "--upstream-port"]
    command += ["1", "--allow", ALLOW, "--container", "c", "--network", "n", "--listen-host", host]
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 2
    assert reason in done.stderr


@pytest.mark.parametrize("proxy", ["", "http://proxy.example:3128", "http://127.0.0.1:x"])
@pytest.mark.parametrize("command", ["up", "sync"])
def test_cloud_command_stops_outside_cloud(proxy: str, command: str, tmp_path: Path) -> None:
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "HTTPS_PROXY": proxy}
    done = subprocess.run([TOOLS / "cloud.sh", command], env=env, capture_output=True, text=True)
    assert done.returncode == 1
    assert "make up을 쓴다" in done.stderr
