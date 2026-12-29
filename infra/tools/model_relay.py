"""클라우드 세션에서 runtime의 모델 호출을 세션의 프록시로 넘긴다.

infra/tools/cloud.sh가 띄우고 내린다. 세션의 프록시는 이 컴퓨터의 루프백에만 있어
컨테이너에서 보이지 않는다. 이 프로그램은 컨테이너가 닿는 이 컴퓨터의 주소 하나에서
연결을 받아 루프백의 그 포트로 넘긴다. 프록시는 모델 API로 가는 요청에 키를 붙이므로,
넘기는 것을 셋으로 좁힌다.

- 출발지: 지정한 컨테이너가 지정한 네트워크에서 받은 주소 하나.
  다른 주소의 연결은 읽지 않고 닫는다.
- 목적지: `CONNECT 호스트:포트`의 값이 --allow와 같을 때만 프록시에 묻는다.
  그 밖의 요청은 403으로 닫는다. 받은 요청은 넘기지 않고 `CONNECT`를 새로 써서 보내며,
  프록시가 2xx로 답했을 때만 양쪽을 잇는다. 이은 뒤의 터널 안은 보지 못한다.
- 넘기는 곳: 루프백의 --upstream-port 하나.

컨테이너가 없어지면 스스로 끝난다. 표준 라이브러리만 쓴다. 호스트의 python3로 돈다.
파이썬 3.12 이상이 필요하다(f-string의 식 안에 역슬래시를 쓴다. 그보다 낮으면 SyntaxError다).
"""

import argparse
import asyncio
import contextlib
import ipaddress
import os
import re
import subprocess
import sys
from collections.abc import Awaitable, Callable

HEAD_LIMIT = 8192
HEAD_TIMEOUT_SECONDS = 10.0
CONNECT_TIMEOUT_SECONDS = 10.0
MAX_CONNECTIONS = 32
POLL_SECONDS = 1.0
INSPECT_TIMEOUT_SECONDS = 5.0
VERSIONS = (b"HTTP/1.0", b"HTTP/1.1")
GONE = object()
# --allow는 프록시로 가는 요청 줄에 그대로 쓰인다. 호스트 이름과 포트의 글자만 받는다.
ALLOW_PATTERN = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?:[0-9]{1,5}", re.ASCII)
BAD_GATEWAY = b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"

# 컨테이너의 주소를 돌려준다. 떠 있지 않으면 None, 없어졌으면 GONE.
Lookup = Callable[[], Awaitable[object]]


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def connect_target(head: bytes) -> str | None:
    """요청의 첫 줄이 CONNECT면 그 목적지(소문자)를, 아니면 None을 돌려준다."""
    parts = head.split(b"\r\n", 1)[0].split(b" ")
    if len(parts) != 3 or parts[0] != b"CONNECT" or parts[2] not in VERSIONS:
        return None
    try:
        return parts[1].decode("ascii").lower()
    except UnicodeDecodeError:
        return None


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    with contextlib.suppress(OSError):
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()


async def pipe_both(
    a: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    b: tuple[asyncio.StreamReader, asyncio.StreamWriter],
) -> None:
    """양쪽으로 넘긴다. 한쪽이 끝나면 다른 쪽도 끝낸다."""
    tasks = [asyncio.create_task(pipe(a[0], b[1])), asyncio.create_task(pipe(b[0], a[1]))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def close(writer: asyncio.StreamWriter) -> None:
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()


class Relay:
    def __init__(self, allow: str, upstream_port: int, lookup: Lookup) -> None:
        if not ALLOW_PATTERN.fullmatch(allow):
            raise ValueError("넘길 목적지는 호스트:포트 하나로 준다")
        self.allow = allow
        self.upstream_port = upstream_port
        self.lookup = lookup
        self.source: object = None
        self.open = 0

    async def watch(self) -> None:
        """컨테이너의 주소를 따라간다. 컨테이너가 없어지면 돌아온다."""
        while True:
            self.source = await self.lookup()
            if self.source is GONE:
                return
            await asyncio.sleep(POLL_SECONDS)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")[0]
        if not isinstance(self.source, str) or peer != self.source:
            log(f"거절: 출발지 {peer}")
            await close(writer)
            return
        if self.open >= MAX_CONNECTIONS:
            log("거절: 연결이 너무 많다")
            await close(writer)
            return
        self.open += 1
        try:
            await self.forward(reader, writer)
        finally:
            self.open -= 1
            await close(writer)

    async def forward(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            async with asyncio.timeout(HEAD_TIMEOUT_SECONDS):
                head = await reader.readuntil(b"\r\n\r\n")
        except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
            return
        target = connect_target(head)
        if target != self.allow:
            log(f"거절: 목적지 {target!r}")
            writer.write(
                b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            )
            with contextlib.suppress(OSError):
                await writer.drain()
            return
        opened = await self.open_tunnel()
        if opened is None:
            writer.write(BAD_GATEWAY)
            with contextlib.suppress(OSError):
                await writer.drain()
            return
        up_reader, up_writer, answer = opened
        try:
            writer.write(answer)
            await pipe_both((reader, writer), (up_reader, up_writer))
        finally:
            await close(up_writer)

    async def open_tunnel(
        self,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, bytes] | None:
        """프록시에 허용한 목적지의 CONNECT를 새로 써서 보낸다. 2xx가 아니면 닫고 None."""
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT_SECONDS):
                up_reader, up_writer = await asyncio.open_connection(
                    "127.0.0.1", self.upstream_port, limit=HEAD_LIMIT
                )
        except (TimeoutError, OSError):
            log("세션의 프록시에 닿지 못했다. 포트가 바뀌었으면 cloud.sh sync를 부른다.")
            return None
        request = f"CONNECT {self.allow} HTTP/1.1\r\nHost: {self.allow}\r\n\r\n"
        try:
            up_writer.write(request.encode("ascii"))
            async with asyncio.timeout(CONNECT_TIMEOUT_SECONDS):
                answer = await up_reader.readuntil(b"\r\n\r\n")
        except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
            answer = b""
        status = answer.split(b"\r\n", 1)[0].split(b" ")
        if len(status) < 2 or status[0] not in VERSIONS or not _is_2xx(status[1]):
            log(f"프록시가 터널을 열지 않았다: {answer.split(b'\r\n', 1)[0][:60]!r}")
            await close(up_writer)
            return None
        return up_reader, up_writer, answer


def _is_2xx(code: bytes) -> bool:
    return len(code) == 3 and code.isdigit() and code.startswith(b"2")


def docker_lookup(container: str, network: str) -> Lookup:
    template = (
        "{{.State.Running}} "
        f'{{{{with index .NetworkSettings.Networks "{network}"}}}}{{{{.IPAddress}}}}{{{{end}}}}'
    )

    def inspect() -> object:
        try:
            done = subprocess.run(
                ["docker", "inspect", "--format", template, container],
                capture_output=True,
                text=True,
                check=False,
                timeout=INSPECT_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            # Docker가 답하지 않으면 마지막에 본 주소를 믿지 않는다.
            return None
        if done.returncode != 0:
            return GONE
        fields = done.stdout.split()
        return fields[1] if len(fields) == 2 and fields[0] == "true" else None

    async def lookup() -> object:
        return await asyncio.to_thread(inspect)

    return lookup


async def serve(listen_host: str, listen_port: int, relay: Relay) -> None:
    relay.source = await relay.lookup()
    if relay.source is GONE:
        log("컨테이너가 없다")
        return
    server = await asyncio.start_server(
        relay.handle, listen_host, listen_port, limit=HEAD_LIMIT, reuse_address=True
    )
    # cloud.sh가 이 줄을 기다린다. 번호는 포트를 잡은 것이 방금 띄운 것인지 가리는 데 쓴다.
    log(f"듣는 중: {listen_host}:{listen_port} (pid {os.getpid()})")
    async with server:
        await relay.watch()
    log("컨테이너가 없어져 끝낸다")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen-host", required=True)
    parser.add_argument("--listen-port", required=True, type=int)
    parser.add_argument("--upstream-port", required=True, type=int)
    parser.add_argument("--allow", required=True, help="넘길 목적지 하나. 호스트:포트")
    parser.add_argument("--container", required=True, help="출발지로 받을 컨테이너의 ID")
    parser.add_argument("--network", required=True, help="그 컨테이너의 주소를 읽을 네트워크")
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.listen_host)
    except ValueError:
        parser.error("듣는 주소는 IP 주소 하나로 준다")
    if address.is_unspecified:
        parser.error("모든 주소에 묶지 않는다")
    try:
        relay = Relay(args.allow, args.upstream_port, docker_lookup(args.container, args.network))
    except ValueError as error:
        parser.error(str(error))
    asyncio.run(serve(args.listen_host, args.listen_port, relay))


if __name__ == "__main__":
    main()
