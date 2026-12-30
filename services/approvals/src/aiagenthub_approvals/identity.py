"""요청한 사람이 누구인지 얻는 단 하나의 자리.

단계 1은 X-User-Id에 적힌 이름이다. 시험용 신원이고 인증이 아니다(docs/architecture/m3.md 6절).
단계 2는 이 파일만 바꿔 Keycloak의 토큰에서 얻는다(ADR-T083-08). 다른 모듈은 요청의 헤더에서
사람을 읽지 않는다.
"""

import re

from fastapi import Request

from .problems import Problem

IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def identify(request: Request) -> str:
    # 승인 창구는 도구 토큰을 받지 않는다(AC-M3-06). 단계 1에는 받는 토큰이 아예 없으므로
    # Authorization을 실은 요청은 X-User-Id가 함께 있어도 신원이 없는 것으로 본다.
    if "authorization" in request.headers:
        raise Problem("missing_identity")
    values = request.headers.getlist("X-User-Id")
    if len(values) != 1 or not IDENTIFIER.fullmatch(values[0]):
        raise Problem("missing_identity")
    return values[0]
