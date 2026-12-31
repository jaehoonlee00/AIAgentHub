"""넘기는 프로그램이 출발지와 목적지를 좁히는지 본다. Docker 없이 돈다."""

import asyncio
import contextlib
import importlib.util
import os
import secrets
import signal
import socket
import subprocess
import sys
import threading
from collections.abc import AsyncIterator, Iterator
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


@pytest.mark.parametrize(
    "allow",
    [
        "Model.example:443",
        "model.example",
        "model.example:",
        "model.example:443 ",
        "model.example:443\r\nX-Other: 1",
        "model.example:443/path",
        "user@model.example:443",
        "[::1]:443",
        "-model.example:443",
        "model.example:123456",
        "모델.example:443",
        "model.example:４４３",
    ],
)
def test_allow_takes_only_host_and_port(allow: str) -> None:
    """--allow는 프록시로 가는 요청 줄에 쓰인다. 줄을 바꾸거나 늘릴 글자를 받지 않는다."""

    async def lookup() -> object:
        return None

    with pytest.raises(ValueError, match="호스트:포트"):
        relay_module.Relay(allow, 1, lookup)

    command = [sys.executable, TOOLS / "model_relay.py", "--listen-host", "127.0.0.1"]
    command += ["--listen-port", "1", "--upstream-port", "1", "--container", "c", "--network", "n"]
    done = subprocess.run([*command, f"--allow={allow}"], capture_output=True, text=True)
    assert done.returncode == 2
    assert "호스트:포트" in done.stderr


def fake_docker(directory: Path, body: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "docker"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("echo 'true 10.0.0.2'", "10.0.0.2"),
        ("echo 'false 10.0.0.2'", None),
        ("echo 'true '", None),
        ("echo 'true 10.0.0.2 10.0.0.3'", None),
        ("exec sleep 30", None),
    ],
)
async def test_docker_lookup_gives_no_address_unless_docker_says_so(
    body: str, expected: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Docker가 시간 안에 답하지 않으면 주소가 없는 것으로 본다. 그 사이의 연결은 모두 거절된다."""
    fake_docker(tmp_path, body)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(relay_module, "INSPECT_TIMEOUT_SECONDS", 0.5)
    lookup = relay_module.docker_lookup("container", "network")
    assert await asyncio.wait_for(lookup(), 10) == expected


async def test_docker_lookup_reports_a_removed_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_docker(tmp_path, "echo 'No such object' >&2; exit 1")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    assert await relay_module.docker_lookup("container", "network")() is relay_module.GONE


async def test_source_is_dropped_while_docker_does_not_answer(upstream: Upstream) -> None:
    """받던 주소라도 Docker가 답하지 않는 동안에는 받지 않는다."""
    answers: list[object] = ["127.0.0.1", None]

    async def lookup() -> object:
        return answers.pop(0) if answers else relay_module.GONE

    relay = relay_module.Relay(ALLOW, upstream.port, lookup)
    relay.source = await lookup()
    server = await asyncio.start_server(relay.handle, "127.0.0.1", 0, limit=8192)
    port = server.sockets[0].getsockname()[1]
    async with server:
        assert (await ask(port, HEAD, b"x")).endswith(b"echo:x")
        relay.source = await lookup()
        assert await ask(port, HEAD) == b""
    assert upstream.requests == [HEAD]


# cloud.sh가 Docker에 묻는 것마다 파일에 적어 둔 답을 준다. 컨테이너 파일이 없으면 없어진 것이다.
CLOUD_DOCKER = """
d="$FAKE_DOCKER_DIR"
case "$*" in
  compose*" ps "*) cat "$d/container" 2>/dev/null ;;
  compose*" down") rm -f "$d/container" ;;
  exec*) cat "$d/host" ;;
  "network inspect bridge"*) cat "$d/gateways" ;;
  inspect*Config.Env*) cat "$d/env" ;;
  inspect*) if [ -f "$d/container" ]; then echo "true 127.0.0.1"; else exit 1; fi ;;
  *) echo "fake docker: $*" >&2; exit 64 ;;
esac
"""


class Cloud:
    """Docker 자리에 가짜를 두고 cloud.sh를 부른다.

    프록시 자리는 연결마다 받은 머리를 적고 200을 준다.
    """

    def __init__(self, tmp_path: Path) -> None:
        self.docker = tmp_path / "docker"
        self.state = tmp_path / "state"
        fake_docker(tmp_path / "bin", CLOUD_DOCKER)
        self.docker.mkdir()
        self.container = secrets.token_hex(32)
        self.write("container", self.container)
        self.write("host", "127.0.0.1")
        self.write("gateways", "127.0.0.1")
        self.write("env", "PATH=/usr/bin\nMODEL_BASE_URL=https://Model.Example/v1\nMODEL_NAME=m")
        (tmp_path / "ca.crt").write_text("ca")
        self.proxy = socket.create_server(("127.0.0.1", 0))
        self.heads: list[bytes] = []
        threading.Thread(target=self.serve, daemon=True).start()
        self.port = free_port()
        self.env = {
            "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(tmp_path),
            "HTTPS_PROXY": f"http://127.0.0.1:{self.proxy.getsockname()[1]}",
            "CLOUD_CA_SOURCE": str(tmp_path / "ca.crt"),
            "CLOUD_STATE_DIR": str(self.state),
            "FAKE_DOCKER_DIR": str(self.docker),
            "ENV_FILE": "",
            "LOCAL_DIR": str(tmp_path / "local"),
        }

    def write(self, name: str, text: str) -> None:
        (self.docker / name).write_text(text + "\n")

    def serve(self) -> None:
        while True:
            try:
                connection, _ = self.proxy.accept()
            except OSError:
                return
            with connection:
                self.heads.append(connection.recv(1000))
                connection.sendall(OK)

    def run(self, *command: str, port: int | None = None) -> subprocess.CompletedProcess[str]:
        env = self.env | {"CLOUD_RELAY_PORT": str(port or self.port)}
        return subprocess.run(
            [TOOLS / "cloud.sh", *command], env=env, capture_output=True, text=True, timeout=60
        )

    def relays(self) -> list[int]:
        """이 컨테이너 이름으로 떠 있는 넘기는 프로그램."""
        found = subprocess.run(
            ["pgrep", "-f", f"model_relay.py .*--container {self.container} "],
            capture_output=True,
            text=True,
        )
        return [int(pid) for pid in found.stdout.split()]

    def connect(self) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), 5) as client:
            client.sendall(b"CONNECT model.example:443 HTTP/1.1\r\n\r\n")
            return client.recv(1000)


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as probe:
        return int(probe.getsockname()[1])


@pytest.fixture
def cloud(tmp_path: Path) -> Iterator[Cloud]:
    stage = Cloud(tmp_path)
    try:
        yield stage
    finally:
        for pid in stage.relays():
            os.kill(pid, signal.SIGKILL)
        stage.proxy.close()


def test_sync_reads_target_on_the_host_and_waits_for_the_listening_line(cloud: Cloud) -> None:
    # 브리지에 IPv6 범위가 먼저 있어도 IPv4의 게이트웨이와 견준다.
    cloud.write("gateways", "fd00::1\n127.0.0.1")
    done = cloud.run("sync")
    assert done.returncode == 0, done.stderr
    (pid,) = cloud.relays()
    assert f"넘기는 프로그램을 띄웠다(pid {pid})" in done.stdout
    assert (cloud.state / "relay.pid").read_text().split() == [str(pid)]
    log = (cloud.state / "relay.log").read_text()
    assert f"듣는 중: 127.0.0.1:{cloud.port} (pid {pid})" in log.splitlines()
    # 목적지는 컨테이너 안에서 받은 답(가짜의 exec는 주소만 준다)이 아니라 적혀 있는 설정에서 온다.
    assert cloud.connect() == OK
    assert cloud.heads == [HEAD]


def test_stage2_uses_its_own_project(cloud: Cloud) -> None:
    done = cloud.run("--stage2", "sync")
    assert done.returncode == 0, done.stderr
    (pid,) = cloud.relays()
    command = Path(f"/proc/{pid}/cmdline").read_text().split("\0")
    assert command[command.index("--network") + 1] == "aiagenthub-stage2_edge"
    done = cloud.run("--stage2", "down")
    assert done.returncode == 0, done.stderr
    assert "stage2.sh down" in done.stdout and cloud.relays() == []


def test_sync_fails_when_something_else_holds_the_port(cloud: Cloud) -> None:
    """포트가 열려 있다는 것만으로 띄웠다고 하지 않는다. 방금 띄운 것이 적은 줄이 있어야 한다."""
    cloud.state.mkdir()
    # 앞서 띄웠던 것이 남긴 줄(번호가 다르다)은 세지 않는다.
    (cloud.state / "relay.log").write_text(f"듣는 중: 127.0.0.1:{cloud.port} (pid 1)\n")
    with socket.create_server(("127.0.0.1", cloud.port)):
        done = cloud.run("sync")
    assert done.returncode == 1
    assert "띄웠다" not in done.stdout
    assert "넘기는 프로그램이 시작하지 못했다" in done.stderr
    assert cloud.relays() == []


def test_sync_refuses_an_address_that_is_not_a_bridge_gateway(cloud: Cloud) -> None:
    cloud.write("gateways", "fd00::1\n127.0.0.10")
    done = cloud.run("sync")
    assert done.returncode == 1
    assert "기본 브리지의 게이트웨이가 아니다" in done.stderr
    assert cloud.relays() == []


def test_sync_refuses_an_address_that_is_not_one_ipv4_address(cloud: Cloud) -> None:
    """컨테이너 안에서 받은 답이 여러 줄이면 그 가운데 한 줄이 게이트웨이여도 받지 않는다."""
    cloud.write("host", "127.0.0.1\n127.0.0.10")
    done = cloud.run("sync")
    assert done.returncode == 1
    assert "IPv4 주소 하나가 아니다" in done.stderr
    assert cloud.relays() == []


def test_down_says_so_when_it_cannot_look_for_the_relay(cloud: Cloud) -> None:
    (cloud.docker / "container").unlink()
    done = cloud.run("down")
    assert done.returncode == 0, done.stderr
    assert "확인하지 않았다" in done.stdout
    assert "남아 있지 않다" not in done.stdout


@pytest.mark.parametrize(
    "env",
    [
        "MODEL_NAME=m",
        "MODEL_BASE_URL=http://model.example/v1",
        "MODEL_BASE_URL=https:///v1",
        "MODEL_BASE_URL=https://model.example:port/v1",
        "MODEL_BASE_URL=https://[::1]:443/v1",
        "MODEL_BASE_URL=https://model.example%0d%0ax:443/v1",
        "MODEL_BASE_URL=https://model.example x/v1",
        "MODEL_BASE_URL=https://model.example/v1\nMODEL_BASE_URL=https://other.example/v1",
        "XMODEL_BASE_URL=https://model.example/v1",
    ],
)
def test_sync_refuses_a_target_that_is_not_one_https_host(cloud: Cloud, env: str) -> None:
    cloud.write("env", env)
    done = cloud.run("sync")
    assert done.returncode == 1
    assert "https://호스트[:포트] 꼴이 아니다" in done.stderr
    assert cloud.relays() == []


def test_down_finds_the_relay_without_pid_file_or_port(cloud: Cloud) -> None:
    """번호 파일을 잃고 CLOUD_RELAY_PORT까지 바뀌어도 이 컨테이너로 띄운 것은 끝낸다."""
    assert cloud.run("sync").returncode == 0
    assert len(cloud.relays()) == 1
    (cloud.state / "relay.pid").unlink()
    other = Cloud(cloud.state.parent / "other")
    try:
        assert other.run("sync").returncode == 0
        done = cloud.run("down", port=free_port())
        assert done.returncode == 0, done.stderr
        assert "남아 있지 않다" in done.stdout
        assert cloud.relays() == []
        # 다른 컨테이너로 띄운 것(시험, 다른 복제본)은 건드리지 않는다.
        assert len(other.relays()) == 1
    finally:
        for left in other.relays():
            os.kill(left, signal.SIGKILL)
        other.proxy.close()
