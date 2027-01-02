"""브라우저가 뜨고 콘솔의 서버에 닿는지 본다. 구성(compose)은 쓰지 않는다.

콘솔이 구성에 들어가면(T-141) 그 콘솔을 여는 시험이 이것을 대신한다(T-142).
"""

import socket
import subprocess
import sys
import time

from playwright.sync_api import Browser


def test_browser_reaches_the_console(browser: Browser) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", "aiagenthub_console", "--port", str(port)]
    with subprocess.Popen(command) as server:
        try:
            wait_until_open(server, port)
            page = browser.new_page()
            answer = page.goto(f"http://127.0.0.1:{port}/healthz")
            assert answer is not None and answer.status == 200
        finally:
            server.terminate()


def wait_until_open(server: subprocess.Popen[bytes], port: int) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        assert server.poll() is None, "콘솔의 서버가 뜨지 못하고 끝났다"
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.1)
    raise AssertionError("콘솔의 서버가 20초 안에 열리지 않았다")
