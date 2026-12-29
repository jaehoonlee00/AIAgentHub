"""표준 출력에 JSON을 한 줄씩 쓴다(contracts/common.md의 "로깅").

예외의 글과 라이브러리 로그의 글에는 비밀이 섞일 수 있어 종류와 위치만 남긴다.
"""

import json
import logging
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

OWN_LOGGERS = ("aiagenthub_api", "aiagenthub_harness")
_STANDARD = {*vars(logging.makeLogRecord({})), "message", "asctime", "taskName", "color_message"}


def utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        own = record.name.split(".")[0] in OWN_LOGGERS
        line = {
            "time": utc(datetime.fromtimestamp(record.created, UTC)),
            "level": "error" if record.levelno > logging.ERROR else record.levelname.lower(),
            "service": "runtime",
            "event": _event(record) if own else "library.log",
        }
        if own:
            extra = {k: v for k, v in vars(record).items() if k not in _STANDARD}
            line = {**extra, **line}
        else:
            line |= {"logger": record.name, "at": f"{_short(record.pathname)}:{record.lineno}"}
        if record.exc_info and record.exc_info[1] is not None:
            line |= describe(record.exc_info[1])
        return json.dumps(line, default=lambda value: type(value).__name__)


def _event(record: logging.LogRecord) -> str:
    # logger.error(예외)처럼 부르면 예외의 글이 메시지가 된다.
    return record.msg if isinstance(record.msg, str) else type(record.msg).__name__


def describe(error: BaseException) -> dict[str, str]:
    """예외의 종류와 위치. 우리 코드를 지났으면 그 자리를, 아니면 던진 자리를 적는다."""
    described = {"error_type": type(error).__name__}
    frames = traceback.extract_tb(error.__traceback__)
    if frames:
        own = [f for f in frames if Path(f.filename).parent.name in OWN_LOGGERS]
        frame = (own or frames)[-1]
        described["error_at"] = f"{_short(frame.filename)}:{frame.lineno}"
    return described


def _short(path: str) -> str:
    return "/".join(Path(path).parts[-2:])


def setup() -> None:
    # 줄을 쓰지 못하면 표준 logging이 예외의 글을 표준 오류에 찍는다. 그 줄을 버리는 쪽을 고른다.
    logging.raiseExceptions = False
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    for name in OWN_LOGGERS:
        logging.getLogger(name).setLevel(logging.INFO)
