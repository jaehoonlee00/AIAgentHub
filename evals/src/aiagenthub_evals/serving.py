"""가짜 서버를 띄운다. 컨테이너에서는 명령으로, 시험 안에서는 스레드로."""

import argparse
import socket
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager

import uvicorn
from starlette.applications import Starlette


def main(app: Starlette, prog: str, port: int) -> None:
    parser = argparse.ArgumentParser(prog=prog, description="종단 시험의 가짜 서버")
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=port)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


@contextmanager
def running(app: Starlette) -> Generator[str]:
    """빈 포트에 띄우고 주소(예: http://127.0.0.1:40123)를 준다."""
    listener = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1, lifespan="off")
    )
    thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("가짜 서버가 뜨지 않았다")
            time.sleep(0.01)
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
