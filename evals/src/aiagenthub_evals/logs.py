"""서비스 로그를 읽는 도우미."""

import json
from collections import Counter
from collections.abc import Mapping
from typing import Any

from aiagenthub_evals.secret import Secret, reveal

RECEIVED = "tool.received"
MIN_SECRET_LENGTH = 12


def log_events(log: str, event: str) -> list[dict[str, Any]]:
    """서비스의 로그에서 이 이벤트의 줄만 적힌 순서대로 준다.

    log는 서비스의 표준 출력이다. docker compose logs로 모을 때는 --no-log-prefix를 붙인다.
    """
    found = []
    for content in log.split("\n"):
        if event not in content:
            continue
        try:
            line = json.loads(content)
        except ValueError:
            # 읽지 못한 줄을 넘기면 일이 없었던 것처럼 보인다.
            raise ValueError(f"{event}가 있는 줄을 JSON으로 읽을 수 없다") from None
        if isinstance(line, dict) and line.get("event") == event:
            found.append(line)
    return found


def count_tool_received(log: str) -> Counter[str]:
    """MCP 서버가 받은 도구 호출 수를 도구 이름별로 센다. 모두 더한 수는 .total()이다."""
    return Counter(line["tool"] for line in log_events(log, RECEIVED))


def find_secrets(
    secrets: Mapping[str, str | Secret], sources: Mapping[str, str | bytes | Secret]
) -> list[str]:
    """비밀이 나온 자리를 "비밀 이름: 출처 이름"으로 알려 준다. 비밀의 값은 넣지 않는다.

    pg_dump는 bytea를 16진수로 적는다. 체크포인트가 bytea이므로 16진수로 적힌 것도 찾는다.
    base64로 다시 바뀐 것은 찾지 못한다.
    찾을 비밀이나 뒤질 출처가 없거나 비어 있으면 ValueError다. 모으지 못한 로그를 "없음"으로
    보지 않게 한다.
    assert 안에서 바로 부르지 않고 결과를 변수로 받아 견준다. 비교 없이 쓰면 실패할 때 pytest가 넘긴
    비밀과 출처를 찍는다. 여기서 난 예외에도 찍히지 않게 이 프레임은 pytest의 출력에서 숨긴다.
    PEM처럼 여러 줄인 비밀은 줄마다 찾는다. JSON 안에서는 줄바꿈이 다른 글자로 바뀐다.
    """
    __tracebackhide__ = True
    if not secrets or not sources:
        raise ValueError("찾을 비밀이나 뒤질 출처가 없다")
    contents = {name: _as_bytes(content) for name, content in sources.items()}
    if empty := [name for name, data in contents.items() if not data.strip()]:
        raise ValueError(f"비어 있는 출처가 있다: {', '.join(empty)}")
    needles = {name: _needles(name, secret) for name, secret in secrets.items()}
    found = []
    for source, data in contents.items():
        lowered = data.lower()
        for name, values in needles.items():
            if any(value in data or value.hex().encode() in lowered for value in values):
                found.append(f"{name}: {source}")
    return found


def _as_bytes(content: str | bytes | Secret) -> bytes:
    if isinstance(content, bytes):
        return content
    return reveal(content).encode("utf-8", "surrogatepass")


def _needles(name: str, secret: str | Secret) -> list[bytes]:
    __tracebackhide__ = True
    lines = [line.strip() for line in reveal(secret).splitlines()]
    values = [
        line.encode()
        for line in lines
        if len(line) >= MIN_SECRET_LENGTH and not line.startswith("-----")
    ]
    if not values:
        raise ValueError(f"{name}이(가) 너무 짧아 우연히 같은 글과 가릴 수 없다")
    return values
