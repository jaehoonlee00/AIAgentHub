"""금고(OpenBao)에서 DB의 비밀번호를 읽어 접속을 맺는다.

약속은 contracts/vault/README.md에 있다(ADR-T104-02). 금고의 토큰, 읽은 비밀번호, 금고의 답은
로그에도 예외의 글에도 넣지 않는다.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Protocol, Self

import httpx2  # 다른 서비스와 같은 HTTP 클라이언트. 버전은 pyproject.toml에 고정한다
from psycopg import AsyncConnection
from pydantic import SecretStr

logger = logging.getLogger("expense_ledger.credentials")

UNAVAILABLE = "credentials_unavailable"
# 금고의 답 하나를 다 받기까지. 다시 묻지 않는다.
READ_SECONDS = 2
# 접속 하나를 맺고 설정하기까지. 한 요청에서 두 번까지 맺어 보므로 풀의 5초보다 짧게 둔다.
CONNECT_SECONDS = 3
# 다른 요청이 접속을 다 쓰고 있을 때 기다리는 시간. 풀의 timeout과 같다.
WAIT_SECONDS = 5
# 요청 하나가 역할마다 금고를 읽는 횟수의 상한(contracts/vault/README.md의 "읽는 때")
MAX_READS = 2

# 지금 요청이 역할마다 금고를 읽은 횟수. one_request 밖에서는 없다.
_reads: ContextVar[dict[str, int] | None] = ContextVar("vault_reads", default=None)


@contextmanager
def one_request() -> Generator[None]:
    """접속을 여러 번 맺는 요청 하나. 이 안에서는 역할마다 금고를 MAX_READS번까지만 읽는다.

    접속을 한 번만 맺는 요청은 감싸지 않아도 상한을 넘지 않는다.
    """
    token = _reads.set({})
    try:
        yield
    finally:
        _reads.reset(token)


@dataclass(frozen=True)
class VaultSettings:
    address: str  # VAULT_ADDR
    token_file: str  # VAULT_TOKEN_FILE. 토큰은 읽을 때마다 여기서 다시 읽는다
    target: str  # LEDGER_DATABASE_TARGET. 사용자와 비밀번호가 없는 접속 주소


@dataclass(frozen=True)
class Role:
    """금고의 경로와, 거기서 나와야 하는 DB의 역할. 설정이 아니라 계약의 값이다."""

    path: str
    username: str


class CredentialsUnavailableError(Exception):
    """금고에서 값을 받지 못했다. reason은 사유의 이름이고 금고의 답이 아니다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Connections(Protocol):
    """접속을 하나씩 빌려주는 것. 연결 풀(env)과 VaultConnections(vault)가 그렇다."""

    def connection(self) -> AbstractAsyncContextManager[AsyncConnection]: ...


def read_token(path: str) -> str:
    """파일의 토큰. 읽지 못하거나, 비었거나, 헤더에 실을 수 없는 글이면 token_unreadable이다."""
    try:
        with open(path, encoding="utf-8") as file:
            token = file.read().strip()
    except (OSError, ValueError):
        raise CredentialsUnavailableError("token_unreadable") from None
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise CredentialsUnavailableError("token_unreadable")
    return token


async def read_password(vault: VaultSettings, role: Role) -> SecretStr:
    """금고에서 그 역할의 지금 비밀번호를 한 번 읽는다."""
    try:
        password = await _ask(vault, role)
    except CredentialsUnavailableError as error:
        _log_unavailable(role, error)
        raise
    logger.info("credentials.read", extra={"role": role.username})
    return password


def _log_unavailable(role: Role, error: CredentialsUnavailableError) -> None:
    extra = {"role": role.username, "reason": error.reason}
    logger.error("credentials.unavailable", extra=extra)


async def _ask(vault: VaultSettings, role: Role) -> SecretStr:
    headers = {"X-Vault-Token": read_token(vault.token_file)}
    try:
        # httpx2의 제한은 읽기마다 걸린다. 조금씩 보내는 답까지 끊으려고 전체에 건다.
        async with (
            asyncio.timeout(READ_SECONDS),
            httpx2.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=READ_SECONDS
            ) as client,
        ):
            response = await client.get(f"{vault.address}/v1/{role.path}", headers=headers)
    except (httpx2.HTTPError, httpx2.InvalidURL, OSError, TimeoutError, ValueError):
        # 설정을 지난 주소도 이름을 바꾸다 실패할 수 있다(IDNAError는 ValueError다).
        raise CredentialsUnavailableError("vault_unreachable") from None
    if response.status_code == 403:
        raise CredentialsUnavailableError("vault_denied")
    if response.status_code != 200:
        raise CredentialsUnavailableError("vault_invalid")
    try:
        data = response.json()["data"]
        username, password = data["username"], data["password"]
    except (ValueError, LookupError, TypeError, RecursionError):
        raise CredentialsUnavailableError("vault_invalid") from None
    if username != role.username or not isinstance(password, str) or not password:
        raise CredentialsUnavailableError("vault_invalid")
    return SecretStr(password)


class VaultConnections:
    """요청마다 접속을 새로 맺고 끝나면 닫는다.

    연결 풀을 쓰지 않는다. psycopg_pool은 접속을 뒤에서 맺어, 뜰 때와 요청이 없을 때도 금고를 읽고,
    받지 못한 까닭이 부른 쪽에 오지 않으며(PoolTimeout), 수명이 지난 접속도 한 번은 내준다.
    여기서는 읽는 때가 요청 안에만 있고, 접속의 수명이 요청 하나라 300초를 넘지 않는다.
    """

    def __init__(
        self,
        vault: VaultSettings,
        role: Role,
        configure: Callable[[AsyncConnection], Awaitable[None]],
        max_size: int,
    ) -> None:
        self._vault = vault
        self._role = role
        self._configure = configure
        self._slots = asyncio.Semaphore(max_size)
        self._held: SecretStr | None = None  # 메모리에만 둔다

    async def __aenter__(self) -> Self:
        return self  # 뜰 때는 금고를 읽지 않는다

    async def __aexit__(self, *_: object) -> None:
        self._held = None

    @asynccontextmanager
    async def connection(self) -> AsyncGenerator[AsyncConnection]:
        """접속 하나. 풀의 것처럼 나올 때 커밋하거나 되돌린다."""
        async with asyncio.timeout(WAIT_SECONDS):
            await self._slots.acquire()
        try:
            async with await self._open() as conn:
                yield conn
        finally:
            self._slots.release()

    async def _open(self) -> AsyncConnection:
        password = self._held or await self._read()
        try:
            return await self._connect(password)
        except Exception:
            # 까닭을 가리지 않는다. psycopg는 틀린 비밀번호에 sqlstate를 주지 않는다.
            if self._read_out():
                raise  # 이 요청은 이미 다시 읽어 보았다. 다음 요청이 다시 읽는다
        # 예외 밖에서 다시 한다. 앞의 접속 실패가 뒤의 예외에 딸려 가지 않게 한다.
        return await self._connect(await self._read())

    def _read_out(self) -> bool:
        reads = _reads.get()
        return reads is not None and reads.get(self._role.username, 0) >= MAX_READS

    async def _read(self) -> SecretStr:
        self._held = None  # 받지 못하면 앞서 가졌던 값으로 물러서지 않는다
        if self._read_out():
            # 가진 값도 없다. 금고에 묻지 않았지만, 자격증명을 받지 못해 끝난 요청에는 언제나
            # credentials.unavailable이 있어야 한다. 금고가 멀쩡해도 여기에 올 수 있다.
            error = CredentialsUnavailableError("read_limit")
            _log_unavailable(self._role, error)
            raise error
        reads = _reads.get()
        if reads is not None:
            reads[self._role.username] = reads.get(self._role.username, 0) + 1
        password = await read_password(self._vault, self._role)
        self._held = password
        return password

    async def _connect(self, password: SecretStr) -> AsyncConnection:
        """새 접속 하나. 맺지 못할 때마다 종류만 남긴다."""
        try:
            return await self._new_connection(password)
        except Exception as error:
            extra = {"role": self._role.username, "error_type": type(error).__name__}
            logger.warning("credentials.connect_failed", extra=extra)
            raise

    async def _new_connection(self, password: SecretStr) -> AsyncConnection:
        async with asyncio.timeout(CONNECT_SECONDS):
            # 비밀번호를 주소의 글에 끼워 넣지 않는다.
            conn = await AsyncConnection.connect(
                self._vault.target,
                user=self._role.username,
                password=password.get_secret_value(),
            )
            try:
                await self._configure(conn)
            except BaseException:
                await conn.close()
                raise
        return conn
