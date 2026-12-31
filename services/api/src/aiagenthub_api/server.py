"""구성요소를 열고 uvicorn 하나로 요청을 받는다."""

import logging
import signal
import socket
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import uvicorn
from aiagenthub_harness import Harness
from fastapi import FastAPI

from aiagenthub_api.app import create_app
from aiagenthub_api.config import Settings
from aiagenthub_api.identity import authenticator
from aiagenthub_api.runner import Runner
from aiagenthub_api.store import Store, open_pool

logger = logging.getLogger("aiagenthub_api.server")

# 이벤트 스트림은 실행이 끝날 때까지 열려 있다. 끝낼 때 이만큼만 기다리고 끊는다.
SHUTDOWN_SECONDS = 3

type OpenHarness = Callable[[], AbstractAsyncContextManager[Harness]]


@asynccontextmanager
async def open_app(settings: Settings, open_harness: OpenHarness) -> AsyncGenerator[FastAPI]:
    pool = open_pool(settings.database_url.get_secret_value())
    async with pool, open_harness() as harness:
        await pool.wait(timeout=10)
        store = Store(pool)
        for session_id, run_id in await store.interrupt_leftovers():
            ids = {"session_id": str(session_id), "run_id": str(run_id)}
            logger.warning("run.finished", extra={**ids, "status": "interrupted"})
        runner = Runner(harness, store, settings.signer)
        try:
            yield create_app(
                harness, store, runner, settings.default_agent_id, authenticator(settings.oidc)
            )
        finally:
            await runner.stop()


async def serve(settings: Settings, open_harness: OpenHarness, host: str, port: int) -> None:
    # 포트를 먼저 연다. 이미 도는 프로세스가 있으면 여기서 끝나, 그쪽의 실행을 건드리지 않는다.
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    # uvicorn은 멈추기 시작할 때 소켓을 닫는다. 사본을 쥐어, 실행을 다 기록할 때까지 포트를 지킨다.
    with socket.create_server((host, port), family=family) as listener, listener.dup():
        await _serve(settings, open_harness, listener)
    logger.info("service.stopped")


async def _serve(settings: Settings, open_harness: OpenHarness, listener: socket.socket) -> None:
    async with open_app(settings, open_harness) as app:
        config = uvicorn.Config(
            app,
            lifespan="off",
            log_config=None,
            access_log=False,
            server_header=False,
            timeout_graceful_shutdown=SHUTDOWN_SECONDS,
        )
        # uvicorn은 멈춘 뒤 받은 신호를 원래 처리기로 다시 보낸다. 기본 처리기면 그 자리에서
        # 프로세스가 끝나 도는 실행을 중단으로 기록하지 못한다.
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, lambda *_: None)
        host, port = listener.getsockname()[:2]
        logger.info("service.started", extra={"host": host, "port": port})
        await uvicorn.Server(config).serve(sockets=[listener])
