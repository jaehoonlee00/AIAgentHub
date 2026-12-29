"""게이트웨이가 검증할 도구 토큰(contracts/gateway/token.schema.json)을 서명한다."""

import time

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, EllipticCurvePrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

LIFETIME_SECONDS = 300


class TokenSigner:
    def __init__(self, pem: bytes, key_id: str) -> None:
        try:
            key = load_pem_private_key(pem, password=None)
        except (ValueError, TypeError, UnsupportedAlgorithm):
            key = None
        if not isinstance(key, EllipticCurvePrivateKey) or not isinstance(key.curve, SECP256R1):
            raise ValueError("ES256 개인 키가 아니다")
        self._key = key
        self._key_id = key_id

    def sign(self, *, subject: str, agent_id: str, session_id: str, run_id: str) -> str:
        now = int(time.time())
        claims = {
            "iss": "aiagenthub-api",
            "aud": "mcp-gateway",
            "sub": subject,
            "act": {"sub": agent_id},
            "sid": session_id,
            "run_id": run_id,
            "iat": now,
            "exp": now + LIFETIME_SECONDS,
        }
        return jwt.encode(claims, self._key, algorithm="ES256", headers={"kid": self._key_id})
