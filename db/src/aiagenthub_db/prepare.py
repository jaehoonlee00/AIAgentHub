"""마이그레이션, 접속 역할과 권한, 합성 데이터를 차례로 적용한다. 여러 번 돌려도 결과가 같다."""

from hashlib import sha256
from importlib.resources import files

from psycopg import Connection, sql

FILES = files("aiagenthub_db")


class MigrationChanged(Exception):
    """이미 적용한 마이그레이션의 내용이 바뀌었다. 고치지 말고 새 파일을 더한다."""


def prepare(conn: Connection, passwords: dict[str, str]) -> list[str]:
    """한 트랜잭션으로 모두 적용한다. passwords는 역할의 이름과 비밀번호다.

    이번에 새로 적용한 마이그레이션의 이름을 돌려준다.
    """
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('aiagenthub_db', 0))")
        applied = _migrate(conn)
        for role, password in passwords.items():
            _ensure_role(conn, role, password)
        conn.execute((FILES / "grants.sql").read_bytes())
        conn.execute((FILES / "seed.sql").read_bytes())
    return applied


def _migrate(conn: Connection) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
        " name text PRIMARY KEY,"
        " sha256 text NOT NULL,"
        " applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = dict(conn.execute("SELECT name, sha256 FROM public.schema_migrations").fetchall())
    applied = []
    for path in sorted((FILES / "migrations").iterdir(), key=lambda path: path.name):
        if not path.name.endswith(".sql"):
            continue
        body = path.read_bytes()
        digest = sha256(body).hexdigest()
        if path.name in done:
            if done[path.name] != digest:
                raise MigrationChanged(path.name)
            continue
        conn.execute(body)
        conn.execute(
            "INSERT INTO public.schema_migrations (name, sha256) VALUES (%s, %s)",
            (path.name, digest),
        )
        applied.append(path.name)
    return applied


def _ensure_role(conn: Connection, role: str, password: str) -> None:
    name = sql.Identifier(role)
    if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
        conn.execute(sql.SQL("CREATE ROLE {}").format(name))
    # 서버 로그에 비밀번호가 남지 않게 SCRAM 검증값만 보낸다.
    verifier = conn.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256")
    conn.execute(
        sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            " PASSWORD {}"
        ).format(name, sql.Literal(verifier.decode()))
    )
