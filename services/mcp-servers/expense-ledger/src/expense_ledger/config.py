"""환경 변수로 받는 설정(contracts/common.md의 "설정")."""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

from expense_ledger.contract import TOOLS


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr
    delay_tool: str | None  # 시험에서만 쓴다
    delay_seconds: float


def load(env: Mapping[str, str]) -> Settings:
    invalid = []

    database_url = env.get("LEDGER_DATABASE_URL", "")
    try:
        conninfo_to_dict(database_url)
    except (ProgrammingError, ValueError):
        database_url = ""
    if not database_url:
        invalid.append("LEDGER_DATABASE_URL")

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
    return Settings(SecretStr(database_url), delay_tool, delay_seconds)
