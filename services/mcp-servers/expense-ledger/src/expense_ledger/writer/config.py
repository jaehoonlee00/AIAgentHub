"""실행 서비스의 설정(contracts/common.md의 "M3에서 더하는 것").

쓰기 역할의 접속 주소를 읽는 코드는 이 파일 하나다. 원장 MCP 서버의 설정은 expense_ledger.config다.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

from expense_ledger.config import DEFAULT_PACKAGES_DIR, ConfigError

# 시험에서만 쓴다. 실행을 이 자리에서 멈춰 둔다(contracts/approvals/README.md의 "실행 서비스").
PAUSES = ("before_execute", "before_commit", "after_commit")
# 잘못 켜진 채로 뜬 구성이 칸의 잠금을 쥐고 끝없이 서 있지 않게 한다.
MAX_PAUSE_SECONDS = 300


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr  # ledger_writer. 읽기도 이 역할로 한다
    context_packages_dir: str
    context_package: str
    pause: str | None
    pause_seconds: float


def load(env: Mapping[str, str]) -> Settings:
    invalid = []

    database_url = env.get("LEDGER_WRITER_DATABASE_URL", "")
    try:
        conninfo_to_dict(database_url)
    except (ProgrammingError, ValueError):
        database_url = ""
    if not database_url:
        invalid.append("LEDGER_WRITER_DATABASE_URL")

    context_packages_dir = env.get("CONTEXT_PACKAGES_DIR") or DEFAULT_PACKAGES_DIR
    context_package = env.get("CONTEXT_PACKAGE", "")
    if not context_package:
        invalid.append("CONTEXT_PACKAGE")

    pause = env.get("TEST_WRITER_PAUSE") or None
    pause_seconds = 0.0
    if pause is not None:
        if pause not in PAUSES:
            invalid.append("TEST_WRITER_PAUSE")
        try:
            pause_seconds = float(env.get("TEST_WRITER_PAUSE_SECONDS", ""))
        except ValueError:
            pass
        if not (math.isfinite(pause_seconds) and 0 < pause_seconds <= MAX_PAUSE_SECONDS):
            invalid.append("TEST_WRITER_PAUSE_SECONDS")

    if invalid:
        raise ConfigError(invalid)
    return Settings(
        SecretStr(database_url), context_packages_dir, context_package, pause, pause_seconds
    )
