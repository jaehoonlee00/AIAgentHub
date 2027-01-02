"""콘솔의 서버를 uvicorn 하나로 띄운다."""

import logging
import signal
import socket

import uvicorn

from .app import Console, open_client
from .config import Settings
from .relay import ANSWER_SECONDS, CONNECT_SECONDS

logger = logging.getLogger("aiagenthub_console.server")

# 넘긴 승인은 답까지 기다린 뒤 끝낸다.
SHUTDOWN_SECONDS = int(CONNECT_SECONDS + ANSWER_SECONDS) + 2


class Server(uvicorn.Server):
    """끝낼 때 열린 이벤트 스트림을 먼저 닫는다. 그냥 두면 실행이 끝날 때까지 기다린다."""

    def __init__(self, console: Console) -> None:
        config = uvicorn.Config(
            console,
            interface="asgi3",
            http="h11",
            ws="none",
            lifespan="off",
            log_config=None,
            # 접근 로그에는 /callback의 인가 코드가 남는다. 켜지 않는다.
            access_log=False,
            # 앞에 프록시를 두지 않는다. 요청이 적어 온 X-Forwarded-*를 믿지 않는다.
            proxy_headers=False,
            server_header=False,
            timeout_graceful_shutdown=SHUTDOWN_SECONDS,
        )
        super().__init__(config)
        self._console = console

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self._console.relay.stopping.set()
        await super().shutdown(sockets)


def listen(host: str, port: int) -> socket.socket:
    """포트를 연다. 이미 도는 프로세스가 있으면 여기서 끝난다."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    listener = socket.create_server((host, port), family=family)
    # 미리 연 소켓에는 asyncio가 이것을 켜지 않는다. 없으면 답마다 40ms쯤 늦는다.
    listener.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return listener


async def serve(settings: Settings, host: str, port: int) -> None:
    with listen(host, port) as listener:
        async with open_client() as http:
            console = Console(settings, http)
            # uvicorn은 멈춘 뒤 받은 신호를 원래 처리기로 다시 보낸다. 기본 처리기면 그 자리에서
            # 프로세스가 끝나 멈췄다는 로그를 남기지 못한다.
            for number in (signal.SIGINT, signal.SIGTERM):
                signal.signal(number, lambda *_: None)
            bound_host, bound_port = listener.getsockname()[:2]
            logger.info("service.started", extra={"host": bound_host, "port": bound_port})
            await Server(console).serve(sockets=[listener])
            await console.sessions.settle()
    logger.info("service.stopped")
