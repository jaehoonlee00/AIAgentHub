"""python -m aiagenthub_db. 변수와 로그 형식은 contracts/common.md에 있다."""

import json
import os
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

from aiagenthub_db.prepare import MigrationError, prepare

ROLE_VARIABLES = {
    "runtime": "RUNTIME_DB_PASSWORD",
    "ledger_reader": "LEDGER_READER_DB_PASSWORD",
    "ledger_intake": "LEDGER_INTAKE_DB_PASSWORD",
    "ledger_writer": "LEDGER_WRITER_DB_PASSWORD",
}
# 금고가 DB에 붙는 역할. 변수가 있을 때만 만든다(단계 2의 구성).
OPTIONAL_ROLE_VARIABLES = {"ledger_rotator": "LEDGER_ROTATOR_DB_PASSWORD"}


def log(level: str, event: str, **fields: object) -> None:
    now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    line = {"time": now, "level": level, "service": "migrate", "event": event, **fields}
    print(json.dumps(line, ensure_ascii=False), flush=True)


def read_config() -> tuple[str, dict[str, str]] | None:
    """틀린 변수마다 이름을 한 줄씩 남긴다. 값은 남기지 않는다."""
    admin_url = os.environ.get("DATABASE_ADMIN_URL", "")
    passwords = {role: os.environ.get(name, "") for role, name in ROLE_VARIABLES.items()}
    for role, name in OPTIONAL_ROLE_VARIABLES.items():
        if password := os.environ.get(name):
            passwords[role] = password
    problems: dict[str, str] = {}
    admin_password = None
    if not admin_url:
        problems["DATABASE_ADMIN_URL"] = "missing"
    else:
        try:
            admin_password = conninfo_to_dict(admin_url).get("password") or os.environ.get(
                "PGPASSWORD"
            )
        except (psycopg.Error, UnicodeError):
            problems["DATABASE_ADMIN_URL"] = "malformed"
    # 비밀번호가 같으면 한 역할의 접속을 쥔 쪽이 다른 역할로 접속한다. runtime은 도구 경계를
    # 거치지 않고 원장을 읽고, 접수 도구는 승인과 실행을 적을 수 있게 된다.
    # 금고의 역할은 원장의 세 역할을 모두 얻는다.
    used = {admin_password}
    for role, name in (ROLE_VARIABLES | OPTIONAL_ROLE_VARIABLES).items():
        if role not in passwords:
            continue
        if not passwords[role]:
            problems[name] = "missing"
        elif passwords[role] in used:
            problems[name] = "reused"
        used.add(passwords[role])
    for name, reason in problems.items():
        log("error", "config.invalid", variable=name, reason=reason)
    return None if problems else (admin_url, passwords)


def main() -> int:
    config = read_config()
    if config is None:
        return 1
    admin_url, passwords = config
    try:
        with psycopg.connect(admin_url, connect_timeout=10) as conn:
            applied = prepare(conn, passwords)
    except Exception as error:
        # 예외의 글에는 접속 정보나 SQL이 섞일 수 있어 종류와 위치만 남긴다.
        fields = {}
        if isinstance(error, MigrationError):
            fields = {"migration": error.migration, "reason": error.reason}
            error = error.__cause__ or error
        frame = [
            f
            for f in traceback.extract_tb(error.__traceback__)
            if Path(f.filename).parent.name == "aiagenthub_db"
        ][-1]
        fields["error_type"] = type(error).__name__
        fields["error_at"] = f"aiagenthub_db/{Path(frame.filename).name}:{frame.lineno}"
        if isinstance(error, psycopg.Error) and error.sqlstate:
            fields["sqlstate"] = error.sqlstate
        log("error", "migrate.failed", **fields)
        return 1
    log("info", "migrate.finished", applied=applied)
    return 0


if __name__ == "__main__":
    sys.exit(main())
