import argparse
import asyncio
import logging
import os
import sys

from expense_ledger import config, context, identity, logs
from expense_ledger.server import serve

logger = logging.getLogger("expense_ledger")


def main() -> int:
    parser = argparse.ArgumentParser(prog="expense_ledger", description="지출 원장 MCP 서버")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=9101)
    args = parser.parse_args()

    logs.setup()
    try:
        settings = config.load(os.environ)
        # 패키지 없이, 또는 틀린 패키지로 뜨는 길은 없다.
        package = context.load(settings)
        keys = identity.load_keys(settings.jwks_file)
    except identity.KeyFileError:
        logger.error("config.invalid", extra={"variable": "TOOL_TOKEN_JWKS_FILE"})
        return 1
    except config.ConfigError as error:
        for variable in error.variables:
            logger.error("config.invalid", extra={"variable": variable})
        return 1
    except context.ContextError:
        return 1  # context.invalid를 이미 남겼다
    try:
        asyncio.run(serve(settings, package, keys, args.host, args.port))
    except (Exception, SystemExit):  # uvicorn은 시작하지 못하면 SystemExit을 낸다
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
