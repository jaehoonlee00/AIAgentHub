"""판정 기록. JSON 한 줄을 파일에 이어 쓴다(contracts/gateway/contract-decision.schema.json).

답하기 전에 쓴다. 쓰지 못하면 OSError가 나고, 부른 쪽이 record_failed로 답한다.
"""

import json
import os
from pathlib import Path
from typing import Any


class DecisionLog:
    def __init__(self, path: Path) -> None:
        self._path = path

    def probe(self) -> None:
        """시작할 때 파일에 이어 쓸 수 있는지 본다. 없으면 만든다. 안 되면 OSError다."""
        os.close(self._open())

    def write(self, record: dict[str, Any]) -> None:
        """한 줄을 쓰고 디스크에 내린 뒤 돌아온다."""
        # U+2028 같은 글자가 줄을 나누지 않게 ASCII로만 쓴다. 줄은 \n으로만 나눈다.
        line = json.dumps(record, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"
        # 쓸 때마다 연다. 열어 둔 파일이 지워지면 기록이 아무도 못 보는 곳에 쌓인다.
        descriptor = self._open()
        try:
            written = os.write(descriptor, line)
            if written != len(line):
                # 디스크가 찼을 때다. 반쪽 줄이 다음 기록과 붙지 않게 줄을 끝내 본다.
                try:
                    os.write(descriptor, b"\n")
                except OSError:
                    pass
                raise OSError("판정 기록을 끝까지 쓰지 못했다")
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def _open(self) -> int:
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW
        return os.open(self._path, flags, 0o640)
