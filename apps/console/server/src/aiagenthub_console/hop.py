"""api-hop. 정해진 한 곳으로만 잇는 TCP 중계(contracts/console/README.md의 "api-hop").

콘솔과 runtime이 네트워크를 함께 쓰지 않게 한다. 지나가는 내용을 읽지도 남기지도 않는다.

python -m aiagenthub_console.hop [--host 127.0.0.1] [--port 8000] [--target runtime:8000]
"""

import argparse
import asyncio
import logging
import signal
import sys

from . import logs

logger = logging.getLogger("aiagenthub_console.hop")

MAX_CONNECTIONS = 256
CONNECT_SECONDS = 3.0
CHUNK_BYTES = 64 * 1024


class Hop:
    def __init__(self, host: str, port: int) -> None:
        self._target = (host, port)
        self._open = 0

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._open >= MAX_CONNECTIONS:
            logger.warning("hop.full")
            writer.transport.abort()
            return
        self._open += 1
        try:
            await self._join(reader, writer)
        finally:
            self._open -= 1
            writer.close()

    async def _join(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            async with asyncio.timeout(CONNECT_SECONDS):
                far_reader, far_writer = await asyncio.open_connection(*self._target)
        except (OSError, TimeoutError) as error:
            logger.warning("hop.unreachable", extra={"error_type": type(error).__name__})
            return
        try:
            async with asyncio.TaskGroup() as both:
                both.create_task(_pump(reader, far_writer))
                both.create_task(_pump(far_reader, writer))
        except* OSError:
            # 한쪽이 끊겼다. 보내다 만 것을 온전히 끝난 것처럼 닫지 않는다.
            writer.transport.abort()
            far_writer.transport.abort()
        finally:
            far_writer.close()


async def _pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """보내기를 마칠 때까지 옮긴다. 마치면 그 방향만 닫는다."""
    while data := await reader.read(CHUNK_BYTES):
        writer.write(data)
        await writer.drain()
    writer.write_eof()


async def run(host: str, port: int, target: tuple[str, int]) -> None:
    stop = asyncio.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(number, stop.set)
    server = await asyncio.start_server(Hop(*target).serve, host, port)
    bound_host, bound_port = server.sockets[0].getsockname()[:2]
    logger.info("service.started", extra={"host": bound_host, "port": bound_port})
    await stop.wait()
    server.close()
    server.abort_clients()
    logger.info("service.stopped")


def _target(value: str) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    if not host or not port.isascii() or not port.isdigit() or not 0 < int(port) < 65536:
        raise argparse.ArgumentTypeError("이름:포트의 꼴이 아니다")
    return host, int(port)


def main() -> int:
    parser = argparse.ArgumentParser(prog="aiagenthub_console.hop", description="TCP 중계")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--target", type=_target, default=("runtime", 8000), help="이을 한 곳")
    args = parser.parse_args()
    logs.setup("api-hop")
    try:
        asyncio.run(run(args.host, args.port, args.target))
    except (Exception, SystemExit):
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
