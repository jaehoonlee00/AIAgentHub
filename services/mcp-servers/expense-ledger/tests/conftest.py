"""가짜 금고. OpenBao의 정해 둔 역할(static role)을 읽는 API 하나만 흉내 낸다."""

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


class FakeVault:
    """역할마다의 답을 시험이 정한다. 멈췄다 같은 포트로 다시 띄울 수 있다."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        # 경로의 끝(ledger-reader 등): (DB의 역할, 비밀번호)
        self.passwords: dict[str, tuple[str, str]] = {}
        self.tokens: dict[str, set[str]] = {}  # 토큰: 읽을 수 있는 경로의 끝
        self.raw: tuple[int, dict[str, str], bytes] | None = None  # 있으면 언제나 이 답이다
        self.delay = 0.0  # 답의 본문을 한 바이트씩 이 간격으로 보낸다
        self.reads: list[tuple[str, str | None]] = []  # 받은 경로와 토큰
        self._port = 0
        self._server: ThreadingHTTPServer | None = None
        self.start()

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    def start(self) -> None:
        vault = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                token = self.headers.get("X-Vault-Token")
                vault.reads.append((self.path, token))
                status, headers, body = vault.raw or vault.answer(self.path, token)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    if vault.delay:
                        for byte in body:
                            time.sleep(vault.delay)
                            self.wfile.write(bytes([byte]))
                            self.wfile.flush()
                    else:
                        self.wfile.write(body)
                except OSError:
                    pass  # 기다리던 쪽이 끊었다

            def log_message(self, format: str, *args: object) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", self._port), Handler)
        self._server.daemon_threads = True
        self._server.block_on_close = False
        self._port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def answer(self, path: str, token: str | None) -> tuple[int, dict[str, str], bytes]:
        role = path.removeprefix("/v1/database/static-creds/")
        if role not in self.tokens.get(token or "", ()):
            return 403, {}, b'{"errors":["permission denied"]}'
        username, password = self.passwords[role]
        body = {"data": {"username": username, "password": password, "ttl": 86400}}
        return 200, {"Content-Type": "application/json"}, json.dumps(body).encode()

    def token_file(self, token: str, *roles: str) -> Path:
        """그 경로들만 읽는 토큰을 파일에 쓴다."""
        self.tokens[token] = set(roles)
        path = self.directory / f"token-{'-'.join(roles)}"
        path.write_text(token + "\n", encoding="utf-8")
        return path


@pytest.fixture
def vault(tmp_path: Path) -> Iterator[FakeVault]:
    directory = tmp_path / "vault"
    directory.mkdir()
    fake = FakeVault(directory)
    yield fake
    fake.stop()
