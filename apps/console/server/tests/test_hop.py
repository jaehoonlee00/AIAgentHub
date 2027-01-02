"""api-hop. 내용을 읽지 않고 정해진 한 곳으로만 잇는다."""

import asyncio
import socket
import struct
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

import pytest
from aiagenthub_console import hop

from .fakes import listen

type Serve = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


@asynccontextmanager
async def joined(serve: Serve) -> AsyncGenerator[int]:
    """serve로 잇는 중계의 포트."""
    far = await asyncio.start_server(serve, "127.0.0.1", 0)
    near = await asyncio.start_server(
        hop.Hop("127.0.0.1", far.sockets[0].getsockname()[1]).serve, "127.0.0.1", 0
    )
    try:
        async with asyncio.timeout(10):
            yield near.sockets[0].getsockname()[1]
    finally:
        for server in (near, far):
            server.close()
            server.abort_clients()


async def test_one_side_finishing_does_not_cut_the_answer() -> None:
    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        got = await reader.read()  # 보내는 쪽이 마칠 때까지 읽는다
        writer.write(got[::-1])
        await writer.drain()
        writer.close()

    async with joined(serve) as port:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        sent = bytes(range(256)) * 4096
        writer.write(sent)
        writer.write_eof()
        assert await reader.read() == sent[::-1]
        writer.close()


async def test_either_side_breaking_closes_the_other() -> None:
    gone, arrived = asyncio.Event(), asyncio.Event()
    held: list[asyncio.StreamWriter] = []

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        held.append(writer)
        arrived.set()
        try:
            await reader.read()
        except ConnectionError:
            pass
        gone.set()

    async with joined(serve) as port:
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        await arrived.wait()
        writer.transport.abort()
        await gone.wait()

        arrived.clear()
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await arrived.wait()
        # 온전히 닫는 것(FIN)이 아니라 끊는 것(RST)이 가게 한다.
        reset = struct.pack("ii", 1, 0)
        held[-1].get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, reset)
        held[-1].transport.abort()
        # 보내는 쪽(reader)을 닫지 않았어도 끝난다.
        assert await reader.read() == b""
        with pytest.raises(ConnectionError):
            while True:
                writer.write(b"x")
                await writer.drain()
                await asyncio.sleep(0.01)
        writer.close()


async def test_closes_when_the_target_is_down() -> None:
    with listen() as probe:
        port = probe.getsockname()[1]
    near = await asyncio.start_server(hop.Hop("127.0.0.1", port).serve, "127.0.0.1", 0)
    reader, writer = await asyncio.open_connection(*near.sockets[0].getsockname())
    async with asyncio.timeout(3):
        assert await reader.read() == b""
    writer.close()
    near.close()


async def test_joins_a_limited_number(monkeypatch: pytest.MonkeyPatch) -> None:
    assert hop.MAX_CONNECTIONS == 256
    monkeypatch.setattr(hop, "MAX_CONNECTIONS", 2)

    async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while data := await reader.read(100):
            writer.write(data)
        writer.close()

    async def ask(port: int) -> tuple[bytes, asyncio.StreamWriter]:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            writer.write(b"hi")
            return await reader.read(2), writer
        except ConnectionError:
            return b"", writer

    async with joined(echo) as port:
        first, second, third = [await ask(port) for _ in range(3)]
        assert [answer for answer, _ in (first, second, third)] == [b"hi", b"hi", b""]
        first[1].close()
        await asyncio.sleep(0.1)
        assert (await ask(port))[0] == b"hi"  # 끝난 자리는 다시 쓴다


@pytest.mark.parametrize("value", ["runtime", "runtime:", ":8000", "runtime:0", "runtime:x"])
def test_target_is_a_name_and_a_port(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["hop", "--target", value])
    with pytest.raises(SystemExit):
        hop.main()
