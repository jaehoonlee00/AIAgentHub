"""python -m aiagenthub_db.reset_transfers. 약속은 contracts/db/README.md에 있다.

신청과 전용을 모두 지워 원장을 처음으로 되돌린다. 전용이 한 건도 없는 원장이 처음의 원장이다.
편성과 그 밖의 표는 건드리지 않는다. 관리 역할로만 된다. 시험과 시연에만 쓴다.
"""

import os
import sys

import psycopg
from psycopg import Connection

OK, USAGE, FAILED = 0, 2, 4


def reset(conn: Connection) -> None:
    conn.execute("TRUNCATE ledger.transfers, ledger.transfer_requests")


def main(arguments: list[str]) -> int:
    def say(text: str) -> None:
        print(text, file=sys.stderr)

    if arguments:
        say("쓰는 법: python -m aiagenthub_db.reset_transfers")
        return USAGE
    url = os.environ.get("DATABASE_ADMIN_URL", "")
    if not url:
        say("DATABASE_ADMIN_URL이 없다")
        return USAGE
    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            reset(conn)
    except (psycopg.Error, UnicodeError) as error:
        # 예외의 글에는 접속 정보가 섞일 수 있어 종류만 남긴다.
        say(f"원장을 되돌리지 못했다: {type(error).__name__}")
        return FAILED
    say("신청과 전용을 모두 지웠다")
    return OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
