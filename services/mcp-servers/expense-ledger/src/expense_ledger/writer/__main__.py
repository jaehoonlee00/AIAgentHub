import argparse
import asyncio
import logging
import os
import signal
import sys

import uvicorn
from aiagenthub_context import Package

from expense_ledger import baseline, context, logs
from expense_ledger.config import ConfigError
from expense_ledger.writer import config, store
from expense_ledger.writer.app import create_app

logger = logging.getLogger("expense_ledger.writer")

SERVICE = "expense-ledger-writer"
SHUTDOWN_SECONDS = 3


async def serve(settings: config.Settings, package: Package, host: str, port: int) -> None:
    if settings.pause is not None:
        logger.warning("test_pause.enabled", extra={"point": settings.pause})
    # DB를 기다리지 않는다. 닿지 못하는 동안의 요청은 503이다.
    async with store.open_pool(settings.database_url.get_secret_value()) as pool:
        app = create_app(store.Transfers(pool, settings, package))
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=host,
                port=port,
                lifespan="on",
                log_config=None,
                access_log=False,
                server_header=False,
                timeout_graceful_shutdown=SHUTDOWN_SECONDS,
            )
        )
        # uvicorn은 멈춘 뒤 받은 신호를 원래 처리기로 다시 보낸다. 기본 처리기면 여기서 죽는다.
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, lambda *_: None)
        logger.info("service.started", extra={"host": host, "port": port})
        await server.serve()
    logger.info("service.stopped")


def main() -> int:
    parser = argparse.ArgumentParser(prog="expense_ledger.writer", description="전용의 실행 서비스")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=9104)
    args = parser.parse_args()

    logs.setup(SERVICE)
    try:
        settings = config.load(os.environ)
        # 패키지 없이, 또는 틀린 패키지로 뜨는 길은 없다.
        package = context.load(settings)
    except ConfigError as error:
        for variable in error.variables:
            logger.error("config.invalid", extra={"variable": variable})
        return 1
    except context.ContextError:
        return 1  # context.invalid를 이미 남겼다
    if baseline.of(package) is None:
        # 실행할 때 다시 볼 기준 지표가 없으면 잔액을 보지 않고 실행하게 된다.
        logger.error("context.invalid", extra={"package": package.id, "problems": 1})
        return 1
    try:
        asyncio.run(serve(settings, package, args.host, args.port))
    except (Exception, SystemExit):  # uvicorn은 시작하지 못하면 SystemExit을 낸다
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
