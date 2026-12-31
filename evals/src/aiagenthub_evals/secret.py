"""실패한 시험의 출력에 값이 드러나지 않는 비밀.

pytest는 실패하면 마지막 프레임의 인자와 단언에 쓴 값의 repr을 찍고, 저장소가 공개라 CI의 로그를
누구나 본다. 토큰, 비밀번호, 모델 키는 받은 자리에서 Secret으로 감싸 도우미의 인자까지 그대로
넘기고, 밖으로 내보내는 호출에서만 reveal()로 꺼낸다. 꺼낸 값은 변수나 인자로 넘기지 않고,
단언에도 쓰지 않는다. Secret끼리 견준다.

잘못 쓴 것을 막는 함수는 받은 글이 감싸지 않은 비밀일 수 있어 __tracebackhide__로 자기 프레임을
pytest의 출력에서 숨긴다.
"""

import json
import re
from collections.abc import Iterable
from typing import Any, final

HIDDEN = "<비밀>"
HEADER_SAFE = re.compile(r"[!-~]+")  # 빈칸이 아닌 ASCII 글자


@final
class Secret:
    """글 하나를 감싼다. str이 아니다. str이면 pytest가 견준 두 글의 차이를 그대로 찍는다."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return HIDDEN

    def __format__(self, spec: str) -> str:
        # f"Bearer {token}"이 가린 글을 조용히 보내지 않게 한다.
        raise TypeError("Secret은 글에 끼워 넣지 않는다. bearer()나 reveal()을 쓴다")

    def __eq__(self, other: object) -> bool:
        __tracebackhide__ = True
        if isinstance(other, str | bytes):
            # 늘 다르다고 답하면 "같지 않다"는 단언이 언제나 통과한다.
            raise TypeError("Secret은 Secret끼리 견준다")
        return isinstance(other, Secret) and self._value == other._value

    def __hash__(self) -> int:
        return hash(self._value)


def reveal(value: str | Secret) -> str:
    """Secret이면 꺼낸 값, 글이면 그대로."""
    return value.reveal() if isinstance(value, Secret) else value


def bearer(token: Secret) -> Secret:
    """Authorization 헤더의 값.

    헤더에 실을 수 없는 글이면 여기서 막는다. HTTP 클라이언트는 그 값을 오류 글에 그대로 적는다.
    파일에서 읽은 토큰의 끝에 줄바꿈이 남은 때가 그렇다.
    """
    __tracebackhide__ = True
    if not isinstance(token, Secret):
        raise TypeError("토큰을 Secret으로 감싸지 않았다")
    if not HEADER_SAFE.fullmatch(token.reveal()):
        raise ValueError("토큰이 비었거나, 헤더에 실을 수 없는 글자나 빈칸이 있다")
    return Secret(f"Bearer {token.reveal()}")


def lines_of(secrets: Iterable[Secret]) -> Secret:
    """여러 비밀을 한 줄에 하나씩 적은 글. find_secrets는 줄마다 찾는다."""
    return Secret("\n".join(secret.reveal() for secret in secrets))


def dump_json(value: Any) -> Secret:
    """안에 든 Secret을 꺼내 적은 JSON의 글. 글 전체가 비밀이 된다."""
    __tracebackhide__ = True
    problem = ""
    try:
        return Secret(json.dumps(value, default=_plain))
    except (TypeError, ValueError) as error:
        problem = str(error)
    # json의 프레임은 적던 값을 인자로 들고 있다. 그 프레임이 없는 예외를 새로 낸다.
    raise TypeError(problem)


def _plain(value: object) -> str:
    __tracebackhide__ = True
    if isinstance(value, Secret):
        return value.reveal()
    raise TypeError(f"JSON으로 적을 수 없다: {type(value).__name__}")
