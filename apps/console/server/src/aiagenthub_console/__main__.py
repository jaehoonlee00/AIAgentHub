import argparse
import sys

import uvicorn

from .app import create_app


def main() -> int:
    parser = argparse.ArgumentParser(prog="aiagenthub_console", description="콘솔의 서버")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=8020)
    args = parser.parse_args()
    # 접근 로그에는 /callback의 인가 코드가 남는다. 켜지 않는다(contracts/console/README.md).
    uvicorn.run(create_app(), host=args.host, port=args.port, access_log=False, server_header=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
