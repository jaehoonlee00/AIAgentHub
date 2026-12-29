"""마이그레이션, 접속 역할과 권한, 합성 데이터를 차례로 적용한다. 여러 번 돌려도 결과가 같다.

마이그레이션은 migrations/의 파일을 이름 순서로 적용한다. 새 파일의 번호는 병합할 때 main의
마지막 번호보다 크게 한다. 모두 한 트랜잭션에서 돌므로 COMMIT이나 CREATE INDEX CONCURRENTLY를
넣지 않는다.
"""

from hashlib import sha256
from importlib.resources import files

from psycopg import Connection, Error, sql

FILES = files("aiagenthub_db")
# 합성 데이터. M1의 칸, M2에서 더한 칸의 순서다. 서로 다른 행을 넣는다.
SEEDS = ("seed.sql", "seed_m2.sql")


class MigrationError(Exception):
    """마이그레이션 하나가 잘못됐다.

    failed: 적용하다 실패했다. 원인은 __cause__에 있다.
    changed: 이미 적용한 파일의 내용이 바뀌었다. 고치지 말고 새 파일을 더한다.
    unknown: DB에는 적용됐는데 여기에 없다. 이 코드가 DB보다 오래됐거나 파일 이름이 바뀌었다.
    """

    def __init__(self, migration: str, reason: str) -> None:
        super().__init__(f"{migration}: {reason}")
        self.migration = migration
        self.reason = reason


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
        for name in SEEDS:
            conn.execute((FILES / name).read_bytes())
    return applied


def _migrate(conn: Connection) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
        " name text PRIMARY KEY,"
        " sha256 text NOT NULL,"
        " applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = dict(conn.execute("SELECT name, sha256 FROM public.schema_migrations").fetchall())
    paths = sorted(
        (path for path in (FILES / "migrations").iterdir() if path.name.endswith(".sql")),
        key=lambda path: path.name,
    )
    for name in sorted(done.keys() - {path.name for path in paths}):
        raise MigrationError(name, "unknown")
    applied = []
    for path in paths:
        body = path.read_bytes()
        digest = sha256(body).hexdigest()
        if path.name in done:
            if done[path.name] != digest:
                raise MigrationError(path.name, "changed")
            continue
        try:
            conn.execute(body)
        except Error as error:
            raise MigrationError(path.name, "failed") from error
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
    # 다른 역할에 속하면 그 권한까지 갖는다. ledger_reader에 속한 runtime은 원장을 읽는다.
    memberships = conn.execute(
        "SELECT pg_get_userbyid(roleid)::text, pg_get_userbyid(grantor)::text"
        " FROM pg_auth_members WHERE pg_get_userbyid(member) = %s",
        (role,),
    ).fetchall()
    for parent, grantor in memberships:
        conn.execute(
            sql.SQL("REVOKE {} FROM {} GRANTED BY {} CASCADE").format(
                sql.Identifier(parent), name, sql.Identifier(grantor)
            )
        )
    # 서버 로그에 비밀번호가 남지 않게 SCRAM 검증값만 보낸다.
    verifier = conn.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256")
    conn.execute(
        sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            " PASSWORD {}"
        ).format(name, sql.Literal(verifier.decode()))
    )
