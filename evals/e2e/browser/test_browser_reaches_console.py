"""브라우저가 뜨고 콘솔의 서버에 닿는지 본다. 구성(compose)은 쓰지 않는다.

콘솔이 구성에 들어가면(T-141) 그 콘솔을 여는 시험이 이것을 대신한다(T-142).
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import Browser


def test_browser_reaches_the_console(browser: Browser, tmp_path: Path) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", "aiagenthub_console", "--port", str(port)]
    origin, nowhere = f"http://127.0.0.1:{port}", "http://127.0.0.1:9"
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>console</title>")
    # 부르는 곳에는 닿지 못해도 뜬다(contracts/console/README.md의 "설정").
    settings = {
        "CONSOLE_ORIGIN": origin,
        "OIDC_ISSUER": nowhere,
        "OIDC_BACKCHANNEL_URL": nowhere,
        "CONSOLE_API_URL": nowhere,
        "CONSOLE_APPROVALS_URL": nowhere,
        "CONSOLE_WEB_DIR": str(tmp_path),
    }
    with subprocess.Popen(command, env=os.environ | settings) as server:
        try:
            wait_until_open(server, port)
            page = browser.new_page()
            answer = page.goto(f"{origin}/")
            assert answer is not None and answer.status == 200
            assert page.title() == "console"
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
