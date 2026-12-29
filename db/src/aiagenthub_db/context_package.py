"""python -m aiagenthub_db.context_package <판>. 약속은 contracts/db/README.md에 있다.

트레이스나 판정 기록에 남은 판으로 app.context_packages에서 그때의 패키지 내용을 되찾는다.
내용의 SHA-256이 판과 같을 때만 내용을 내놓는다.
"""

import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

import psycopg
from psycopg import Connection

OK, CHANGED, USAGE, NOT_RECORDED, UNREADABLE = 0, 1, 2, 3, 4
VERSION = re.compile("[0-9a-f]{64}")


@dataclass(frozen=True)
class Restored:
    package_id: str
    content: str
    recorded_at: datetime


class NotRecorded(Exception):
    """그 판의 줄이 없다."""


class ContentChanged(Exception):
    """줄은 있는데 내용의 해시가 판과 다르다. actual은 지금 내용의 SHA-256이다.

    처음부터 판과 다른 내용으로 넣었거나 관리 역할이 남긴 뒤에 바꾼 것이다.
    """

    def __init__(self, actual: str) -> None:
        super().__init__(actual)
        self.actual = actual


def restore(conn: Connection, version: str) -> Restored:
    row = conn.execute(
        "SELECT package_id, content, recorded_at FROM app.context_packages WHERE version = %s",
        (version,),
    ).fetchone()
    if row is None:
        raise NotRecorded(version)
    package_id, content, recorded_at = row
    actual = sha256(content.encode("utf-8")).hexdigest()
    if actual != version:
        raise ContentChanged(actual)
    return Restored(package_id, content, recorded_at)


def main(arguments: list[str]) -> int:
    def say(text: str) -> None:
        print(text, file=sys.stderr)

    # fullmatch여야 한다. match와 $는 끝에 줄 바꿈이 붙은 값을 받는다.
    if len(arguments) != 1 or not VERSION.fullmatch(arguments[0]):
        say("쓰는 법: python -m aiagenthub_db.context_package <판. 16진수 소문자 64자>")
        return USAGE
    version = arguments[0]
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        say("DATABASE_URL이 없다")
        return USAGE
    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            conn.read_only = True
            restored = restore(conn, version)
    except NotRecorded:
        say(f"남아 있지 않은 판이다: {version}")
        return NOT_RECORDED
    except ContentChanged as error:
        say(f"내용의 SHA-256이 판과 다르다. 판의 내용이 아니라서 내놓지 않는다: {error.actual}")
        return CHANGED
    except (psycopg.Error, UnicodeError) as error:
        # 예외의 글에는 접속 정보가 섞일 수 있어 종류만 남긴다.
        say(f"DB에서 읽지 못했다: {type(error).__name__}")
        return UNREADABLE
    say(f"{restored.package_id} {restored.recorded_at.isoformat()}")
    # 줄 바꿈을 붙이지 않는다. 나온 바이트의 SHA-256이 그대로 판이다.
    sys.stdout.buffer.write(restored.content.encode("utf-8"))
    sys.stdout.buffer.flush()
    return OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
