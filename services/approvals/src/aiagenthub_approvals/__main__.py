import argparse
import asyncio
import logging
import os
import sys

from . import config, logs
from .record import ApprovalLog
from .server import serve

logger = logging.getLogger("aiagenthub_approvals")


def main() -> int:
    parser = argparse.ArgumentParser(prog="aiagenthub_approvals", description="승인 창구")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()

    logs.setup()
    try:
        settings = config.load(os.environ)
    except config.ConfigError as error:
        for variable in error.variables:
            logger.error("config.invalid", extra={"variable": variable})
        return 1
    records = ApprovalLog(settings.approval_log)
    try:
        records.probe()
    except OSError:
        logger.error("config.invalid", extra={"variable": "APPROVAL_LOG_PATH"})
        return 1
    try:
        asyncio.run(serve(settings, records, args.host, args.port))
    except (Exception, SystemExit):  # SystemExit의 글도 찍히지 않게 한다
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
