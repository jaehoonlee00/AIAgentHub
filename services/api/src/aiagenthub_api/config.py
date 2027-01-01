"""환경 변수로 받는 설정(contracts/common.md의 "설정"). 하네스의 변수는 하네스가 읽는다."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

from aiagenthub_api.tokens import TokenSigner

IDENTIFIER = r"^[a-z0-9][a-z0-9._-]{0,63}$"


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Oidc:
    issuer: str
    jwks_url: str


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr
    default_agent_id: str
    signer: TokenSigner
    oidc: Oidc | None  # None이면 header 방식(시험용 신원)이다


def load(env: Mapping[str, str]) -> Settings:
    invalid = []

    database_url = env.get("DATABASE_URL", "")
    try:
        conninfo_to_dict(database_url)
    except (ProgrammingError, ValueError):
        database_url = ""
    if not database_url:
        invalid.append("DATABASE_URL")

    default_agent_id = env.get("DEFAULT_AGENT_ID") or "expense-agent"
    if not re.fullmatch(IDENTIFIER, default_agent_id):
        invalid.append("DEFAULT_AGENT_ID")

    signer = None
    try:
        with open(env.get("TOOL_TOKEN_PRIVATE_KEY_FILE", ""), "rb") as file:
            signer = TokenSigner(file.read(), env.get("TOOL_TOKEN_KEY_ID") or "k1")
    except (OSError, ValueError):
        pass
    if signer is None:
        invalid.append("TOOL_TOKEN_PRIVATE_KEY_FILE")

    # 기본값이 없다. 설정이 빠진 탓에 시험용 신원이 켜지는 일을 막는다.
    mode = env.get("IDENTITY_MODE")
    oidc = None
    if mode == "oidc":
        oidc = Oidc(env.get("OIDC_ISSUER", ""), env.get("OIDC_JWKS_URL", ""))
        # 토큰의 iss와 글자까지 견줄 값이다. Keycloak의 iss는 빗금으로 끝나지 않으므로, 그대로 뜨면
        # 모든 토큰이 거부된다. 떼어 내고 쓰지 않는다.
        if not _is_http_url(oidc.issuer) or oidc.issuer.endswith("/"):
            invalid.append("OIDC_ISSUER")
        if not _is_http_url(oidc.jwks_url):
            invalid.append("OIDC_JWKS_URL")
    elif mode != "header":
        invalid.append("IDENTITY_MODE")

    if invalid or signer is None:
        raise ConfigError(invalid)
    return Settings(SecretStr(database_url), default_agent_id, signer, oidc)


def _is_http_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        parts.port  # noqa: B018 범위 밖의 포트는 읽을 때 ValueError다
    except ValueError:
        return False
    return value.startswith(("http://", "https://")) and bool(parts.hostname)
