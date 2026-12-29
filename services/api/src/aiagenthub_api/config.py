"""환경 변수로 받는 설정(contracts/common.md의 "설정"). 하네스의 변수는 하네스가 읽는다."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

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
class Settings:
    database_url: SecretStr
    default_agent_id: str
    signer: TokenSigner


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

    if invalid or signer is None:
        raise ConfigError(invalid)
    return Settings(SecretStr(database_url), default_agent_id, signer)
