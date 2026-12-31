"""빈 DB와, 준비 명령을 돌린 DB. 진짜 역할로 접속한다."""

import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.errors import InsufficientPrivilege

# 접속 역할. 서버 전체에 하나씩이라 이 시험을 한 PostgreSQL에서 동시에 둘 돌리지 않는다.
ROLES = ("runtime", "ledger_reader", "ledger_intake", "ledger_writer")
# 금고가 DB에 붙는 역할. passwords에 넣은 시험에서만 만든다.
ROTATOR = "ledger_rotator"


@dataclass
class Database:
    admin_url: str = field(repr=False)
    passwords: dict[str, str] = field(
        default_factory=lambda: {role: secrets.token_hex(16) for role in ROLES},
        repr=False,
    )

    def run(self, **changes: str) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.environ["PATH"],
            "DATABASE_ADMIN_URL": self.admin_url,
            **{
                f"{role.upper()}_DB_PASSWORD": password for role, password in self.passwords.items()
            },
            **changes,
        }
        return subprocess.run(
            [sys.executable, "-m", "aiagenthub_db"], env=env, capture_output=True, text=True
        )

    def restore(self, *arguments: str, **env: str) -> subprocess.CompletedProcess[bytes]:
        """판으로 패키지 내용을 되찾는 명령. runtime 역할로 접속한다."""
        env = {"PATH": os.environ["PATH"], "DATABASE_URL": self.url("runtime"), **env}
        command = [sys.executable, "-m", "aiagenthub_db.context_package", *arguments]
        return subprocess.run(command, env=env, capture_output=True)

    def url(self, role: str) -> str:
        return make_conninfo(self.admin_url, user=role, password=self.passwords[role])

    def rows(self, query: Any, role: str | None = None) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.url(role) if role else self.admin_url) as conn:
            return conn.execute(query).fetchall()

    def reset(self) -> subprocess.CompletedProcess[str]:
        """원장을 처음으로 되돌리는 명령. 관리 역할로 접속한다."""
        env = {"PATH": os.environ["PATH"], "DATABASE_ADMIN_URL": self.admin_url}
        command = [sys.executable, "-m", "aiagenthub_db.reset_transfers"]
        return subprocess.run(command, env=env, capture_output=True, text=True)

    def denied(self, role: str, statement: Any, parameters: Any = None) -> bool:
        with psycopg.connect(self.url(role)) as conn:
            try:
                conn.execute(statement, parameters)
            except InsufficientPrivilege:
                return True
            finally:
                conn.rollback()
        return False


@pytest.fixture
def empty() -> Iterator[Database]:
    server = os.environ["TEST_DATABASE_ADMIN_URL"]
    name = f"db_{secrets.token_hex(4)}"
    with psycopg.connect(server, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield Database(make_conninfo(server, dbname=name))
        finally:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            # 역할은 DB가 아니라 서버에 속한다. 다른 시험에 남기지 않는다.
            conn.execute("DROP ROLE IF EXISTS " + ", ".join((*ROLES, ROTATOR)))


@pytest.fixture
def ready(empty: Database) -> Database:
    result = empty.run()
    assert result.returncode == 0, result.stdout + result.stderr
    return empty
