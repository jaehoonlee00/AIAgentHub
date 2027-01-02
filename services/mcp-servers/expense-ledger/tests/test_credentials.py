"""DB 없이 자격증명의 방식, 금고 읽기, 토큰의 꼴, 실행 서비스의 두 자리를 확인한다.

vault 픽스처는 conftest.py의 가짜 금고다.
"""

import json
import logging
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from expense_ledger import config, credentials, identity, ledger, transfers
from expense_ledger.credentials import CredentialsUnavailableError, VaultConnections, VaultSettings
from expense_ledger.writer import app, store
from expense_ledger.writer import config as writer_config
from psycopg import AsyncConnection, OperationalError

ROOT = Path(__file__).resolve().parents[4]
TOKEN = "s.TOKEN-5c1e"
PASSWORD = "PASSWORD-9a72"
TARGET = "postgresql://postgres:5432/aiagenthub"
URL = "postgresql://ledger_reader:SECRET@db/x"
COMMON = {"TOOL_TOKEN_JWKS_FILE": "/keys/jwks.json", "CONTEXT_PACKAGE": "finance-budget"}
LOADERS = pytest.mark.parametrize("load", [config.load, writer_config.load])
URLS = ("LEDGER_DATABASE_URL", "LEDGER_INTAKE_DATABASE_URL", "LEDGER_WRITER_DATABASE_URL")


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    token = tmp_path / "token"
    token.write_text(TOKEN + "\n", encoding="utf-8")
    return {
        **COMMON,
        "LEDGER_CREDENTIALS_SOURCE": "vault",
        "VAULT_ADDR": "http://openbao:8200",
        "VAULT_TOKEN_FILE": str(token),
        "LEDGER_DATABASE_TARGET": TARGET,
    }


@LOADERS
def test_vault_settings(load: Any, env: dict[str, str]) -> None:
    settings = load(env)
    assert settings.vault == VaultSettings("http://openbao:8200", env["VAULT_TOKEN_FILE"], TARGET)
    assert settings.database_url is None
    assert TOKEN not in repr(settings)  # 토큰은 설정에 담아 두지 않는다


@LOADERS
@pytest.mark.parametrize("source", [None, "", "ENV", "Vault", "vault ", "file"])
def test_the_source_has_no_default(load: Any, env: dict[str, str], source: str | None) -> None:
    changed = env | dict.fromkeys(URLS, URL) | {"LEDGER_CREDENTIALS_SOURCE": source}
    with pytest.raises(config.ConfigError) as caught:
        load({name: value for name, value in changed.items() if value is not None})
    assert caught.value.variables == ["LEDGER_CREDENTIALS_SOURCE"]


@LOADERS
@pytest.mark.parametrize("name", URLS)
def test_vault_refuses_any_leftover_database_url(load: Any, env: dict[str, str], name: str) -> None:
    """이 서비스가 쓰지 않는 역할의 주소여도 뜨지 않는다. 빈 글은 없는 것이다."""
    with pytest.raises(config.ConfigError) as caught:
        load({**env, name: URL})
    assert caught.value.variables == [name]
    load({**env, name: ""})


@LOADERS
@pytest.mark.parametrize("name", ["PGSERVICE", "PGSSLKEY", "PGHOST", "PG_ANYTHING"])
def test_vault_refuses_the_variables_libpq_reads(load: Any, env: dict[str, str], name: str) -> None:
    with pytest.raises(config.ConfigError) as caught:
        load({**env, name: "SECRET"})
    assert caught.value.variables == [name]
    load({**env, name: "", "MYPG": "x"})
    # env 방식은 그대로다.
    load({**COMMON, **dict.fromkeys(URLS, URL), "LEDGER_CREDENTIALS_SOURCE": "env", name: "x"})


@LOADERS
def test_the_target_takes_the_listed_arguments(load: Any, env: dict[str, str]) -> None:
    for target in (
        "postgresql://postgres",
        "postgresql:///x?host=postgres&port=5432",
        "postgresql://a:5432,b:5433/x",
        "postgresql://postgres:5432/x?sslmode=verify-full&sslrootcert=/certs/ca.pem",
    ):
        assert load({**env, "LEDGER_DATABASE_TARGET": target}).vault.target == target


@LOADERS
def test_env_does_not_read_the_vault_settings(load: Any) -> None:
    broken = {"VAULT_ADDR": "x", "VAULT_TOKEN_FILE": "/nonexistent", "LEDGER_DATABASE_TARGET": "x"}
    given = {**COMMON, **dict.fromkeys(URLS, URL), "LEDGER_CREDENTIALS_SOURCE": "env", **broken}
    assert load(given).vault is None


@LOADERS
@pytest.mark.parametrize(
    ("name", "values"),
    [
        (
            "VAULT_ADDR",
            [
                "",
                "openbao:8200",
                "ftp://openbao",
                "http://",
                "http://openbao:8200/",
                "http://openbao:port",
                "http://user:SECRET@openbao:8200",
                "http://openbao:8200?x=1",
                "http://open\tbao:8200",
                "http://☃..",
            ],
        ),
        ("VAULT_TOKEN_FILE", ["", "/nonexistent"]),
        (
            "LEDGER_DATABASE_TARGET",
            [
                "",
                "SECRET",
                "postgres://postgres/x",
                "postgresql://ledger_reader@postgres/x",
                "postgresql://ledger_reader:SECRET@postgres/x",
                "postgresql://:SECRET@postgres/x",
                "postgresql://@postgres/x",
                "postgresql://postgres/x?user=ledger_reader",
                "postgresql://postgres/x?password=SECRET",
                "postgresql://[::1",
                # 비밀이나 다른 접속 설정을 들여오는 인자와, 해가 없어도 목록에 없는 인자
                "postgresql://postgres/x?passfile=/SECRET",
                "postgresql://postgres/x?service=SECRET",
                "postgresql://postgres/x?sslpassword=SECRET",
                "postgresql://postgres/x?sslkey=/SECRET",
                "postgresql://postgres/x?hostaddr=127.0.0.1",
                "postgresql://postgres/x?connect_timeout=3",
                # 호스트가 없거나 비었다.
                "postgresql://",
                "postgresql:///x",
                "postgresql://:5432/x",
                "postgresql://postgres/x?host=",
                "postgresql://a,,b/x",
            ],
        ),
    ],
)
def test_invalid_vault_settings(
    load: Any, env: dict[str, str], name: str, values: list[str]
) -> None:
    for value in values:
        with pytest.raises(config.ConfigError) as caught:
            load({**env, name: value})
        assert caught.value.variables == [name], value
        assert "SECRET" not in str(caught.value)


@LOADERS
def test_an_empty_token_file_is_a_config_error(load: Any, env: dict[str, str]) -> None:
    Path(env["VAULT_TOKEN_FILE"]).write_text(" \n", encoding="utf-8")
    with pytest.raises(config.ConfigError) as caught:
        load(env)
    assert caught.value.variables == ["VAULT_TOKEN_FILE"]


# 금고 읽기


@pytest.fixture
def settings(vault: Any) -> VaultSettings:
    vault.passwords["ledger-reader"] = ("ledger_reader", PASSWORD)
    return VaultSettings(
        vault.address, str(vault.token_file(TOKEN, "ledger-reader")), "postgresql://127.0.0.1:1/x"
    )


@pytest.fixture
def lines(caplog: pytest.LogCaptureFixture) -> Iterator[Any]:
    """남긴 로그의 이름과 필드. 시험이 끝날 때 비밀이 없는지 본다."""
    caplog.set_level(logging.INFO, logger="expense_ledger")

    def read() -> list[dict[str, Any]]:
        names = ("role", "reason", "error_type", "request_id")
        return [
            {"event": record.msg}
            | {name: getattr(record, name) for name in names if hasattr(record, name)}
            for record in caplog.records
            if record.name.startswith("expense_ledger")
        ]

    yield read
    for record in caplog.records:
        assert TOKEN not in str(vars(record)) and PASSWORD not in str(vars(record))


async def test_reads_the_static_role(vault: Any, settings: VaultSettings, lines: Any) -> None:
    password = await credentials.read_password(settings, ledger.READER)
    assert password.get_secret_value() == PASSWORD
    assert PASSWORD not in repr(password)
    assert vault.reads == [("/v1/database/static-creds/ledger-reader", TOKEN)]
    assert lines() == [{"event": "credentials.read", "role": "ledger_reader"}]


def test_roles_are_the_ones_in_the_contract() -> None:
    contract = (ROOT / "contracts/vault/README.md").read_text("utf-8")
    for role in (ledger.READER, transfers.INTAKE, store.WRITER):
        assert f"| `{role.path}` | `{role.username}` |" in contract


def _data(**data: Any) -> tuple[int, dict[str, str], bytes]:
    return 200, {}, json.dumps({"data": data}).encode()


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ((403, {}, b"{}"), "vault_denied"),
        ((404, {}, b"{}"), "vault_invalid"),
        ((500, {}, b"{}"), "vault_invalid"),
        ((503, {}, b"{}"), "vault_invalid"),
        ((307, {"Location": "/v1/elsewhere"}, b""), "vault_invalid"),
        ((200, {}, PASSWORD.encode()), "vault_invalid"),
        ((200, {}, b"\xff"), "vault_invalid"),
        ((200, {}, b"[" * 100_000), "vault_invalid"),
        ((200, {}, b"[]"), "vault_invalid"),
        ((200, {}, b'{"data": null}'), "vault_invalid"),
        (_data(username="ledger_reader"), "vault_invalid"),
        (_data(username="ledger_reader", password=""), "vault_invalid"),
        (_data(username="ledger_reader", password=1), "vault_invalid"),
        # 금고의 역할이 다른 DB 역할을 가리키게 잘못 놓였다.
        (_data(username="ledger_writer", password=PASSWORD), "vault_invalid"),
        (_data(username="LEDGER_READER", password=PASSWORD), "vault_invalid"),
    ],
)
async def test_unusable_answers(
    vault: Any,
    settings: VaultSettings,
    lines: Any,
    raw: tuple[int, dict[str, str], bytes],
    reason: str,
) -> None:
    vault.raw = raw
    with pytest.raises(CredentialsUnavailableError) as caught:
        await credentials.read_password(settings, ledger.READER)
    assert caught.value.reason == reason
    assert PASSWORD not in str(caught.value)
    assert len(vault.reads) == 1  # 다시 묻지도, 리다이렉트를 따라가지도 않는다
    expected = {"event": "credentials.unavailable", "role": "ledger_reader", "reason": reason}
    assert lines() == [expected]


async def test_unreachable_or_slow_vault(
    vault: Any, settings: VaultSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 프록시 설정을 쓰지 않는다. 쓰면 아래의 성공이 실패가 된다.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    for name in ("NO_PROXY", "no_proxy"):  # 돌리는 환경이 루프백을 빼 두면 시험이 무뎌진다
        monkeypatch.delenv(name, raising=False)
    await credentials.read_password(settings, ledger.READER)

    # 답을 조금씩 보내 읽기마다의 제한에 걸리지 않아도 2초에 끊는다.
    vault.delay = 0.3
    started = time.monotonic()
    with pytest.raises(CredentialsUnavailableError) as caught:
        await credentials.read_password(settings, ledger.READER)
    assert caught.value.reason == "vault_unreachable"
    assert 1.5 < time.monotonic() - started < 4

    vault.stop()
    with pytest.raises(CredentialsUnavailableError) as caught:
        await credentials.read_password(settings, ledger.READER)
    assert caught.value.reason == "vault_unreachable"


@LOADERS
async def test_an_address_that_fails_only_when_read_is_unreachable(
    load: Any, env: dict[str, str], lines: Any
) -> None:
    """설정을 지나고 읽을 때 IDNAError가 나는 주소다."""
    vault = load({**env, "VAULT_ADDR": "http://%2fxn--a"}).vault
    with pytest.raises(CredentialsUnavailableError) as caught:
        await credentials.read_password(vault, ledger.READER)
    assert caught.value.reason == "vault_unreachable"
    [line] = lines()
    assert (line["event"], line["reason"]) == ("credentials.unavailable", "vault_unreachable")


async def test_the_token_is_read_from_the_file_every_time(
    vault: Any, settings: VaultSettings
) -> None:
    await credentials.read_password(settings, ledger.READER)
    vault.token_file("s.second", "ledger-reader")
    await credentials.read_password(settings, ledger.READER)
    assert [token for _, token in vault.reads] == [TOKEN, "s.second"]

    path = Path(settings.token_file)
    for content in (b"", b" \n", b"\xff\xfe", "토큰".encode(), b"two\nlines", b"two words"):
        path.write_bytes(content)
        with pytest.raises(CredentialsUnavailableError) as caught:
            await credentials.read_password(settings, ledger.READER)
        assert caught.value.reason == "token_unreadable", content
    path.unlink()
    with pytest.raises(CredentialsUnavailableError) as caught:
        await credentials.read_password(settings, ledger.READER)
    assert caught.value.reason == "token_unreadable"
    assert len(vault.reads) == 2  # 토큰이 없으면 금고에 묻지 않는다


# 접속 맺기


class _Database:
    """psycopg의 접속 맺기를 대신한다. 비밀번호가 맞을 때만 맺어진다."""

    def __init__(self, password: str) -> None:
        self.password = password
        self.tried: list[str] = []
        self.opened: list[_Connection] = []

    async def connect(self, target: str, *, user: str, password: str) -> "_Connection":
        assert (target, user) == ("postgresql://127.0.0.1:1/x", "ledger_reader")
        self.tried.append(password)
        if password != self.password:
            raise OperationalError(f"틀린 비밀번호 {password}")
        self.opened.append(_Connection())
        return self.opened[-1]


class _Connection:
    closed = False
    status = "pending"  # 승인 시험이 보는 신청의 상태

    async def __aenter__(self) -> "_Connection":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> _Database:
    fake = _Database(PASSWORD)
    monkeypatch.setattr(AsyncConnection, "connect", fake.connect)
    return fake


async def _nothing(conn: AsyncConnection) -> None:
    pass


async def test_reads_only_when_a_connection_needs_it(
    vault: Any, settings: VaultSettings, database: _Database, lines: Any
) -> None:
    async with VaultConnections(settings, ledger.READER, _nothing, 2) as connections:
        assert vault.reads == []  # 뜰 때는 읽지 않는다
        for _ in range(3):
            async with connections.connection():
                assert not database.opened[-1].closed
            assert database.opened[-1].closed  # 접속의 수명은 요청 하나다
        assert len(vault.reads) == 1

        # 비밀번호가 바뀌면 그 요청 안에서 한 번 다시 읽어 맺는다.
        database.password = "rotated"
        vault.passwords["ledger-reader"] = ("ledger_reader", "rotated")
        async with connections.connection():
            pass
        assert len(vault.reads) == 2
        assert database.tried[-2:] == [PASSWORD, "rotated"]

        # DB만 바뀌었다. 요청 하나가 읽는 것은 한 번 더까지다.
        database.password = "elsewhere"
        with pytest.raises(OperationalError):
            async with connections.connection():
                pass
        assert len(vault.reads) == 3
        # 맺지 못할 때마다 남는다. 다시 읽은 값으로 맺는 둘째 시도도 그렇다.
        failed = {
            "event": "credentials.connect_failed",
            "role": "ledger_reader",
            "error_type": "OperationalError",
        }
        read = {"event": "credentials.read", "role": "ledger_reader"}
        assert lines() == [read, failed, read, failed, read, failed]
        # 실패한 요청이 자리를 쥐고 있지 않다.
        database.password = "rotated"
        for _ in range(3):
            async with connections.connection():
                pass
    assert "rotated" not in str(lines())


async def test_never_falls_back_to_the_old_password(
    vault: Any, settings: VaultSettings, database: _Database
) -> None:
    async with VaultConnections(settings, ledger.READER, _nothing, 1) as connections:
        async with connections.connection():
            pass
        vault.stop()
        # 가진 값으로 맺어지는 동안은 금고가 없어도 된다.
        async with connections.connection():
            pass
        database.password = "rotated"
        with pytest.raises(CredentialsUnavailableError):
            async with connections.connection():
                pass
        # 버린 값은 DB가 다시 받게 되어도 쓰지 않는다.
        database.password = PASSWORD
        tried = len(database.tried)
        with pytest.raises(CredentialsUnavailableError):
            async with connections.connection():
                pass
        assert len(database.tried) == tried


async def test_one_request_reads_at_most_twice(
    vault: Any, settings: VaultSettings, database: _Database, lines: Any
) -> None:
    async with VaultConnections(settings, ledger.READER, _nothing, 1) as connections:

        async def connect() -> None:
            async with connections.connection():
                pass

        with credentials.one_request():
            await connect()
            database.password = "elsewhere"
            for reads in (2, 2, 2):  # 두 번째 접속이 다시 읽고, 그 뒤로는 읽지 않는다
                with pytest.raises(OperationalError):
                    await connect()
                assert len(vault.reads) == reads
            # 가진 값으로 맺어지면 상한에 닿은 요청도 이어진다.
            database.password = PASSWORD
            await connect()
        assert len(vault.reads) == 2

        # 상한은 요청마다다. 다음 요청은 다시 읽는다.
        database.password = "rotated"
        vault.passwords["ledger-reader"] = ("ledger_reader", "rotated")
        with credentials.one_request():
            await connect()
        assert len(vault.reads) == 3

        # 금고를 잃어도 두 번까지 묻는다. 셋째는 묻지 않고 끝나며 그 까닭을 남긴다.
        database.password = "elsewhere"
        vault.raw = (503, {}, b"{}")
        with credentials.one_request():
            for _ in range(3):
                with pytest.raises(CredentialsUnavailableError):
                    await connect()
        assert len(vault.reads) == 5
        unavailable = [line for line in lines() if line["event"] == "credentials.unavailable"]
        assert [line["reason"] for line in unavailable] == ["vault_invalid"] * 2 + ["read_limit"]
        assert {line["role"] for line in unavailable} == {"ledger_reader"}

        # 센 것은 요청이 끝나면 버린다. 같은 태스크의 뒤의 접속이 앞 요청의 상한에 걸리지 않는다.
        with pytest.raises(CredentialsUnavailableError) as caught:
            await connect()
        assert caught.value.reason == "vault_invalid"
        assert len(vault.reads) == 6


async def test_a_request_caught_while_another_reads_again_leaves_the_reason(
    vault: Any, settings: VaultSettings, database: _Database, lines: Any
) -> None:
    """두 번을 다 쓴 요청이, 겹친 요청이 값을 비운 사이에 접속을 맺는다. 금고는 멀쩡하다."""
    async with VaultConnections(settings, ledger.READER, _nothing, 2) as connections:
        with credentials.one_request():
            async with connections.connection():
                pass
            database.password = "rotated"
            vault.passwords["ledger-reader"] = ("ledger_reader", "rotated")
            async with connections.connection():
                pass
            connections._held = None
            with pytest.raises(CredentialsUnavailableError) as caught:
                async with connections.connection():
                    pass
    assert caught.value.reason == "read_limit"
    assert len(vault.reads) == 2
    expected = {"event": "credentials.unavailable", "role": "ledger_reader"}
    assert lines()[-1] == expected | {"reason": "read_limit"}


async def test_a_connection_that_cannot_be_configured_is_closed(
    vault: Any, settings: VaultSettings, database: _Database
) -> None:
    async def broken(conn: AsyncConnection) -> None:
        raise OperationalError

    async with VaultConnections(settings, ledger.READER, broken, 1) as connections:
        with pytest.raises(OperationalError):
            async with connections.connection():
                pass
    assert [conn.closed for conn in database.opened] == [True, True]
    assert len(vault.reads) == 2


# 도구 토큰의 선택 클레임과 수명

KEY = ec.generate_private_key(ec.SECP256R1())


def _identity(**changes: Any) -> identity.Identity:
    now = int(time.time())
    claims = {
        "iss": "aiagenthub-api",
        "aud": "mcp-gateway",
        "sub": "fin-kim",
        "act": {"sub": "expense-agent"},
        "sid": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 300,
    } | changes
    token = jwt.encode(claims, KEY, algorithm="ES256", headers={"kid": "k1"})
    return identity.Verifier({"k1": KEY.public_key()}).identity([f"Bearer {token}"])


@pytest.mark.parametrize(
    ("roles", "owns"),
    [
        ([], []),
        (["finance_officer"], ["영업1팀"]),
        (["a" * 40] * 8, ["가" * 50] * 32),
    ],
)
def test_optional_claims_are_taken(roles: list[str], owns: list[str]) -> None:
    who = _identity(roles=roles, owns=owns)
    assert who.user == "fin-kim"
    assert set(vars(who)) == {"user", "agent", "session_id", "run_id"}  # 두 값은 읽지 않는다


@pytest.mark.parametrize(
    "changes",
    [
        {"roles": []},
        {"owns": []},
        {"roles": [], "owns": [], "groups": []},
        {"groups": []},
        {"roles": None, "owns": None},
        {"roles": "finance_officer", "owns": []},
        {"roles": ["Finance"], "owns": []},
        {"roles": ["finance\n"], "owns": []},
        {"roles": ["a" * 41], "owns": []},
        {"roles": [1], "owns": []},
        {"roles": ["a"] * 9, "owns": []},
        {"roles": [], "owns": [""]},
        {"roles": [], "owns": ["가" * 51]},
        {"roles": [], "owns": ["가"] * 33},
        {"roles": [], "owns": {}},
    ],
)
def test_malformed_optional_claims_are_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(identity.RejectedError) as caught:
        _identity(**changes)
    assert caught.value.reason == "token_claims"


def test_the_lifetime_is_checked_by_the_receiver() -> None:
    now = int(time.time())
    _identity(iat=now + 50, exp=now + 350)  # 발급한 곳의 시계가 조금 앞섰다
    _identity(iat=now - 200, exp=now + 100)
    for iat, exp in (
        (now, now + 301),
        (now - 200, now + 101),
        (now + 90, now + 390),
        (10**400, 10**400 + 300),  # 실수로 바꿀 수 없는 큰 정수도 오류가 아니라 거부다
    ):
        with pytest.raises(identity.RejectedError) as caught:
            _identity(iat=iat, exp=exp)
        assert caught.value.reason == "token_lifetime"


# 실행 서비스


@pytest.mark.parametrize(
    ("step", "status", "recorded"),
    [
        ("approve", "approved", True),
        ("approve", "executed", True),
        ("approve", "failed", True),
        ("approve", "rejected", False),
        ("reject", "rejected", True),
        ("reject", "approved", False),
        ("reject", "executed", False),
    ],
)
async def test_an_unknown_commit_counts_only_with_the_status_of_its_step(
    monkeypatch: pytest.MonkeyPatch, step: str, status: str, recorded: bool
) -> None:
    """같은 decision_id라도 다시 읽은 상태가 그 단계의 것이 아니면 이 호출이 적은 것이 아니다."""
    decision_id = uuid.uuid4()
    current = {"decision_id": decision_id, "status": status}

    async def read(self: Any, request_id: str) -> dict[str, Any]:
        return current

    monkeypatch.setattr(
        store.Transfers, "_writing", lambda self, step: _Raising(store.UnknownError())
    )
    monkeypatch.setattr(store.Transfers, "read", read)
    transfers = object.__new__(store.Transfers)
    found = await transfers._record(step, "SELECT 1", ("lead-park", decision_id, "TRQ-1"))
    assert found == (current, recorded)
    # 다른 결정의 id면 상태가 맞아도 아니다.
    found = await transfers._record(step, "SELECT 1", ("lead-park", uuid.uuid4(), "TRQ-1"))
    assert found == (current, False)


class _Raising:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def __aenter__(self) -> None:
        raise self._error

    async def __aexit__(self, *_: object) -> None:
        pass


async def test_an_approval_reads_the_vault_at_most_twice(
    monkeypatch: pytest.MonkeyPatch, vault: Any, settings: VaultSettings, database: _Database
) -> None:
    """가진 값이 없던 첫 승인이 승인을 적은 뒤 DB를 잃는다. 접속은 네 번 맺어 본다."""
    decision_id = uuid.uuid4()
    row: dict[str, Any] = {"request_id": "TRQ-1", "requested_by": "fin-kim", "amount": 1}
    row |= dict.fromkeys(("from_department", "expense_item", "quarter"), "x")

    async def execute(self: _Connection, statement: str, *_: object) -> _Connection:
        self.status = "approved" if statement == store._APPROVE else "pending"
        return self

    async def fetchone(self: _Connection) -> dict[str, Any]:
        return row | {"status": self.status}

    async def commit(self: _Connection) -> None:
        database.password = "elsewhere"

    async def rollback(self: _Connection) -> None:
        pass

    monkeypatch.setattr(_Connection, "cursor", lambda self, **_: self, raising=False)
    for method in (execute, fetchone, commit, rollback):
        monkeypatch.setattr(_Connection, method.__name__, method, raising=False)

    async with VaultConnections(settings, ledger.READER, _nothing, 1) as connections:
        transfers = object.__new__(store.Transfers)
        transfers._pool = connections
        transfers._settings = cast("Any", SimpleNamespace(pause=None))
        found = await transfers.approve("TRQ-1", "lead-park", decision_id)
    assert found["status"] == "approved"
    assert len(database.opened) == 2  # 읽기와 승인. 실행과 다시 읽기는 맺지 못했다
    assert len(vault.reads) == 2


async def test_a_rejection_reads_the_vault_at_most_twice(
    monkeypatch: pytest.MonkeyPatch, vault: Any, settings: VaultSettings, database: _Database
) -> None:
    """읽은 뒤와 거절을 커밋할 때 비밀번호가 바뀐다. 다시 읽는 접속이 상한에 닿는다."""
    row = {"request_id": "TRQ-1", "requested_by": "fin-kim", "status": "pending"}

    def rotate(password: str) -> None:
        database.password = password
        vault.passwords["ledger-reader"] = ("ledger_reader", password)

    async def execute(self: _Connection, *_: object) -> _Connection:
        return self

    async def fetchone(self: _Connection) -> dict[str, Any]:
        if len(database.opened) == 1:
            rotate("second")
        return row

    async def commit(self: _Connection) -> None:
        rotate("third")
        raise OperationalError

    async def rollback(self: _Connection) -> None:
        pass

    monkeypatch.setattr(_Connection, "cursor", lambda self, **_: self, raising=False)
    for method in (execute, fetchone, commit, rollback):
        monkeypatch.setattr(_Connection, method.__name__, method, raising=False)

    async with VaultConnections(settings, ledger.READER, _nothing, 1) as connections:
        transfers = object.__new__(store.Transfers)
        transfers._pool = connections
        # 커밋의 성패를 모른다. 다시 읽지 못한 것을 "바뀐 것이 없다"로 답하지 않는다.
        with pytest.raises(store.UnknownError):
            await transfers.reject("TRQ-1", "lead-park", uuid.uuid4(), "사유")
    assert len(database.opened) == 2
    assert len(vault.reads) == 2


async def test_resume_failures_leave_only_the_kind(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """예외의 글에는 접속 정보가 있을 수 있다. 처리기가 버리는지에 기대지 않고 넘기지 않는다."""

    async def broken(self: Any, *_: object) -> None:
        raise LookupError(f"password={PASSWORD}")

    class Unfinished:
        """approved로 남은 신청 하나를 읽어 주는 접속."""

        conn = property(lambda self: self)

        async def __aenter__(self) -> "Unfinished":
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

        def cursor(self, **_: object) -> "Unfinished":
            return self

        async def execute(self, *_: object) -> "Unfinished":
            return self

        async def fetchall(self) -> list[dict[str, Any]]:
            return [{"request_id": "TRQ-1"}]

    monkeypatch.setattr(store.Transfers, "_writing", lambda self, step: Unfinished())
    monkeypatch.setattr(store.Transfers, "execute", broken)
    await object.__new__(store.Transfers).resume()

    class Broken:
        async def resume(self) -> None:
            api._stopping.set()
            await broken(self)

    api = app.Api(cast("store.Transfers", Broken()))
    await api._resume()

    failed = [record for record in caplog.records if record.msg == "writer.resume_failed"]
    assert len(failed) == 2
    for record in failed:
        assert record.levelname == "ERROR"
        assert vars(record)["error_type"] == "LookupError"
        assert record.exc_info is None and PASSWORD not in str(vars(record))
