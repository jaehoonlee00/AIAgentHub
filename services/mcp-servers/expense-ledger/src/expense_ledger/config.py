"""환경 변수로 받는 설정(contracts/common.md의 "설정")."""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

from expense_ledger.contract import TOOLS

DEFAULT_PACKAGES_DIR = "packages/context"


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr
    intake_database_url: SecretStr  # 접수 도구만 쓴다
    jwks_file: str  # 도구 토큰의 공개 키
    context_packages_dir: str
    context_package: str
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

    # 접수 도구만 못 쓰는 채로 뜨는 길을 두지 않는다(contracts/common.md의 "M3에서 더하는 것").
    intake_database_url = env.get("LEDGER_INTAKE_DATABASE_URL", "")
    try:
        conninfo_to_dict(intake_database_url)
    except (ProgrammingError, ValueError):
        intake_database_url = ""
    if not intake_database_url:
        invalid.append("LEDGER_INTAKE_DATABASE_URL")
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
        SecretStr(database_url),
        SecretStr(intake_database_url),
        jwks_file,
        context_packages_dir,
        context_package,
        delay_tool,
        delay_seconds,
    )
