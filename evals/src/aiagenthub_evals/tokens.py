"""게이트웨이를 직접 부르는 시험이 쓰는 도구 토큰(contracts/gateway/token.schema.json).

시험 키로만 서명한다. 키 파일의 경로는 TEST_TOOL_TOKEN_PRIVATE_KEY_FILE로 받는다.
"""

import os
import time
import uuid
from collections.abc import Collection
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

KEY_FILE_VARIABLE = "TEST_TOOL_TOKEN_PRIVATE_KEY_FILE"
LIFETIME_SECONDS = 300


def make_token(
    *,
    user: str = "finance-01",
    agent: str = "expense-agent",
    session_id: str | None = None,
    run_id: str | None = None,
    omit: Collection[str] = (),
    key: str | None = None,
    key_id: str = "k1",
) -> str:
    """토큰을 만든다. omit에 적은 클레임은 뺀다. key(PEM)가 없으면 시험 키 파일을 읽는다."""
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": "aiagenthub-api",
        "aud": "mcp-gateway",
        "sub": user,
        "act": {"sub": agent},
        "sid": session_id or str(uuid.uuid4()),
        "run_id": run_id or str(uuid.uuid4()),
        "iat": now,
        "exp": now + LIFETIME_SECONDS,
    }
    if unknown := set(omit) - claims.keys():
        raise ValueError(f"없는 클레임이다: {', '.join(sorted(unknown))}")
    for name in omit:
        del claims[name]
    if key is None:
        key = Path(os.environ[KEY_FILE_VARIABLE]).read_text(encoding="ascii")
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": key_id})


def token_header(key_id: str = "k1") -> str:
    """같은 kid로 만든 모든 도구 토큰의 첫 부분. 실행 중에 쓰인 토큰을 찾을 때 쓴다.

    진입 API는 호출마다 토큰을 새로 만들어 시험이 그 값을 모른다. 헤더 부분은 늘 같다.
    """
    throwaway = ec.generate_private_key(ec.SECP256R1())
    return jwt.encode({}, throwaway, algorithm="ES256", headers={"kid": key_id}).split(".")[0]
