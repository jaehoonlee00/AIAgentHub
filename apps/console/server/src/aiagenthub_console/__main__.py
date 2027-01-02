import argparse
import asyncio
import logging
import os
import sys

from . import config, logs
from .server import serve

logger = logging.getLogger("aiagenthub_console")


def main() -> int:
    parser = argparse.ArgumentParser(prog="aiagenthub_console", description="콘솔의 서버")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=8020)
    args = parser.parse_args()

    logs.setup("console")
    try:
        settings = config.load(os.environ)
    except config.ConfigError as error:
        for variable in error.variables:
            logger.error("config.invalid", extra={"variable": variable})
        return 1
    try:
        asyncio.run(serve(settings, args.host, args.port))
    except (Exception, SystemExit):  # SystemExit의 글도 찍히지 않게 한다
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
