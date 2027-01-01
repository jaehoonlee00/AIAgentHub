"""환경 변수로 받는 설정(contracts/common.md의 "설정")."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx2
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

from expense_ledger import credentials
from expense_ledger.contract import TOOLS
from expense_ledger.credentials import VaultSettings

DEFAULT_PACKAGES_DIR = "packages/context"
# LEDGER_DATABASE_TARGET에 둘 수 있는 인자(contracts/vault/README.md의 "설정"). 막을 이름이 아니라
# 둘 이름이다. 더 필요하면 계약을 먼저 고친다.
TARGET_ARGUMENTS = {"host", "port", "dbname", "sslmode", "sslrootcert"}


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr | None  # env 방식에만 있다
    intake_database_url: SecretStr | None  # 접수 도구만 쓴다. env 방식에만 있다
    vault: VaultSettings | None  # vault 방식에만 있다
    jwks_file: str  # 도구 토큰의 공개 키
    context_packages_dir: str
    context_package: str
    delay_tool: str | None  # 시험에서만 쓴다
    delay_seconds: float


def ledger_access(
    env: Mapping[str, str], names: Sequence[str], invalid: list[str]
) -> tuple[list[SecretStr | None], VaultSettings | None]:
    """DB의 자격증명이 오는 곳(contracts/vault/README.md의 "방식").

    env면 names의 접속 주소를 그 순서로, vault면 금고의 설정을 돌려준다. 다른 쪽은 None이다.
    틀린 변수의 이름은 invalid에 더한다. 방식의 기본값은 없고, 한쪽이 안 될 때 다른 쪽으로
    물러서지 않는다.
    """
    source = env.get("LEDGER_CREDENTIALS_SOURCE", "")
    if source == "env":
        return [_database_url(env, name, invalid) for name in names], None
    absent: list[SecretStr | None] = [None] * len(names)
    if source != "vault":
        invalid.append("LEDGER_CREDENTIALS_SOURCE")
        return absent, None
    # 금고에서 읽는다고 해 놓고 비밀번호가 환경에 남은 구성이다. 이 서비스가 쓰지 않는 역할의
    # 주소도 있으면 안 된다. 값은 읽지 않고 이름의 꼴로 찾는다.
    invalid += sorted(
        name
        for name, value in env.items()
        if value and name.startswith("LEDGER_") and name.endswith("DATABASE_URL")
    )
    # libpq는 주소에 없는 인자를 여기서 채운다. 두면 TARGET_ARGUMENTS를 돌아간다.
    invalid += sorted(name for name, value in env.items() if value and name.startswith("PG"))
    return absent, _vault(env, invalid)


def _database_url(env: Mapping[str, str], name: str, invalid: list[str]) -> SecretStr | None:
    url = env.get(name, "")
    try:
        conninfo_to_dict(url)
    except (ProgrammingError, ValueError):
        url = ""
    if not url:
        invalid.append(name)
        return None
    return SecretStr(url)


def _vault(env: Mapping[str, str], invalid: list[str]) -> VaultSettings:
    address = env.get("VAULT_ADDR", "")
    if not _is_vault_address(address):
        invalid.append("VAULT_ADDR")
    token_file = env.get("VAULT_TOKEN_FILE", "")
    try:
        credentials.read_token(token_file)  # 읽히는지만 본다. 담아 두지 않는다
    except credentials.CredentialsUnavailableError:
        invalid.append("VAULT_TOKEN_FILE")
    target = env.get("LEDGER_DATABASE_TARGET", "")
    if not _is_target(target):
        invalid.append("LEDGER_DATABASE_TARGET")
    return VaultSettings(address, token_file, target)


def _is_vault_address(address: str) -> bool:
    if not address.startswith(("http://", "https://")) or address.endswith("/"):
        return False
    try:
        parts = urlsplit(address)
        _ = parts.port  # 숫자가 아니면 ValueError다
        httpx2.URL(address)  # 금고를 읽을 때 쓰는 해석기도 받아야 한다
    except (ValueError, httpx2.InvalidURL):
        return False
    return bool(parts.hostname) and not ("@" in parts.netloc or parts.query or parts.fragment)


def _is_target(target: str) -> bool:
    """호스트가 있고 둘 수 있는 인자만 든 접속 주소인가.

    주소의 자리에 적은 것도 `?` 뒤에 적은 것도 한 사전으로 나온다. 빈 사용자(`@`만 있는 것)는
    사전에 드러나지 않아 따로 본다.
    """
    if not target.startswith("postgresql://"):
        return False
    try:
        given = conninfo_to_dict(target)
        authority = urlsplit(target).netloc
    except (ProgrammingError, ValueError):
        return False
    # 호스트는 쉼표로 여럿일 수 있다. 하나라도 비면 접속할 곳을 libpq가 정한다.
    hosts = str(given.get("host") or "").split(",")
    return "@" not in authority and given.keys() <= TARGET_ARGUMENTS and all(hosts)


def load(env: Mapping[str, str]) -> Settings:
    invalid: list[str] = []

    # 접수 도구만 못 쓰는 채로 뜨는 길을 두지 않는다(contracts/common.md의 "M3에서 더하는 것").
    (database_url, intake_database_url), vault = ledger_access(
        env, ("LEDGER_DATABASE_URL", "LEDGER_INTAKE_DATABASE_URL"), invalid
    )
    jwks_file = env.get("TOOL_TOKEN_JWKS_FILE", "")
    if not jwks_file:
        invalid.append("TOOL_TOKEN_JWKS_FILE")

    # 패키지 없이 계산하는 길을 두지 않는다. 디렉터리는 비워 두면 기본값이다.
    context_packages_dir = env.get("CONTEXT_PACKAGES_DIR") or DEFAULT_PACKAGES_DIR
    context_package = env.get("CONTEXT_PACKAGE", "")
    if not context_package:
        invalid.append("CONTEXT_PACKAGE")

    delay_tool = env.get("TEST_DELAY_TOOL") or None
    delay_seconds = 0.0
    if delay_tool is not None:
        if delay_tool not in TOOLS:
            invalid.append("TEST_DELAY_TOOL")
        try:
            delay_seconds = float(env.get("TEST_DELAY_SECONDS", ""))
        except ValueError:
            pass
        if not (math.isfinite(delay_seconds) and delay_seconds > 0):
            invalid.append("TEST_DELAY_SECONDS")

    if invalid:
        raise ConfigError(invalid)
    return Settings(
        database_url,
        intake_database_url,
        vault,
        jwks_file,
        context_packages_dir,
        context_package,
        delay_tool,
        delay_seconds,
    )
