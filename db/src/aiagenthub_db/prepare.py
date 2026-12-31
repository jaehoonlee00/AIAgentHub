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
# 금고가 DB에 붙는 역할과, 그 역할이 비밀번호를 바꾸는 접속 역할(ADR-T104-02).
ROTATOR = "ledger_rotator"
ROTATED = ("ledger_reader", "ledger_intake", "ledger_writer")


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

    ledger_rotator는 passwords에 있을 때만 만든다. 없는데 앞서 만든 역할이 남아 있으면 닫는다.
    이번에 새로 적용한 마이그레이션의 이름을 돌려준다.
    """
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('aiagenthub_db', 0))")
        applied = _migrate(conn)
        for role, password in passwords.items():
            _ensure_role(conn, role, password)
        conn.execute((FILES / "grants.sql").read_bytes())
        if ROTATOR in passwords:
            _allow_rotation(conn)
        elif _exists(conn, ROTATOR):
            _close_rotator(conn)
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


def _exists(conn: Connection, role: str) -> bool:
    found = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
    return found is not None


def _ensure_role(conn: Connection, role: str, password: str) -> None:
    name = sql.Identifier(role)
    if not _exists(conn, role):
        conn.execute(sql.SQL("CREATE ROLE {}").format(name))
    _leave_all_roles(conn, role)
    # 서버 로그에 비밀번호가 남지 않게 SCRAM 검증값만 보낸다.
    verifier = conn.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256")
    conn.execute(
        sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            " CONNECTION LIMIT -1 VALID UNTIL 'infinity' PASSWORD {}"
        ).format(name, sql.Literal(verifier.decode()))
    )
    # 역할마다 붙는 설정(search_path 등)도 ledger_rotator가 바꿀 수 있다. 우리는 쓰지 않는다.
    conn.execute(sql.SQL("ALTER ROLE {} RESET ALL").format(name))
    database = sql.Identifier(conn.info.dbname)
    conn.execute(sql.SQL("ALTER ROLE {} IN DATABASE {} RESET ALL").format(name, database))


def _leave_all_roles(conn: Connection, role: str) -> None:
    # 다른 역할에 속하면 그 권한까지 갖는다. ledger_reader에 속한 runtime은 원장을 읽는다.
    memberships = conn.execute(
        "SELECT pg_get_userbyid(roleid)::text, pg_get_userbyid(grantor)::text"
        " FROM pg_auth_members WHERE pg_get_userbyid(member) = %s",
        (role,),
    ).fetchall()
    for parent, grantor in memberships:
        conn.execute(
            sql.SQL("REVOKE {} FROM {} GRANTED BY {} CASCADE").format(
                sql.Identifier(parent), sql.Identifier(role), sql.Identifier(grantor)
            )
        )


def _allow_rotation(conn: Connection) -> None:
    """세 접속 역할의 비밀번호를 바꾸는 힘만 준다. _ensure_role이 소속을 모두 거둔 뒤에 부른다."""
    name = sql.Identifier(ROTATOR)
    _revoke_objects(conn)
    conn.execute(sql.SQL("ALTER ROLE {} CREATEROLE").format(name))
    conn.execute(
        sql.SQL("GRANT {} TO {} WITH ADMIN TRUE, INHERIT FALSE, SET FALSE").format(
            sql.SQL(", ").join(map(sql.Identifier, ROTATED)), name
        )
    )


def _close_rotator(conn: Connection) -> None:
    """금고를 쓰지 않는 구성이다. 앞의 금고가 아는 비밀번호로 원장의 역할을 얻지 못하게 한다.

    지우지는 않는다. 역할은 서버 전체의 것이라 다른 DB에 걸린 것이 있으면 지우기가 실패한다.
    """
    _leave_all_roles(conn, ROTATOR)
    _revoke_objects(conn)
    conn.execute(
        sql.SQL(
            "ALTER ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            " PASSWORD NULL"
        ).format(sql.Identifier(ROTATOR))
    )


def _revoke_objects(conn: Connection) -> None:
    """손으로 준 권한을 거둔다. 역할이 없을 수 있어 grants.sql에 두지 못한다."""
    for statement in (
        # CASCADE는 이 역할이 다시 남에게 준 것까지 거둔다. 없으면 그때 명령 전체가 실패한다.
        "REVOKE ALL ON SCHEMA app, checkpoint, ledger FROM {} CASCADE",
        "REVOKE ALL ON ALL TABLES IN SCHEMA app, ledger FROM {} CASCADE",
    ):
        conn.execute(sql.SQL(statement).format(sql.Identifier(ROTATOR)))
