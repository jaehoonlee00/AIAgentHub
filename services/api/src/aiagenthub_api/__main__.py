import argparse
import asyncio
import logging
import os
import sys

from aiagenthub_harness import open_harness

from aiagenthub_api import config, logs
from aiagenthub_api.server import serve

logger = logging.getLogger("aiagenthub_api")


def main() -> int:
    parser = argparse.ArgumentParser(prog="aiagenthub_api", description="진입 API")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    logs.setup()
    try:
        settings = config.load(os.environ)
    except config.ConfigError as error:
        for variable in error.variables:
            logger.error("config.invalid", extra={"variable": variable})
        return 1
    try:
        asyncio.run(serve(settings, open_harness, args.host, args.port))
    except (Exception, SystemExit):  # 포트를 열지 못하면 uvicorn이 SystemExit를 낸다
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
