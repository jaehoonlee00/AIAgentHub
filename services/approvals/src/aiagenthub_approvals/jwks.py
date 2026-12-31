"""로그인 토큰의 공개 키를 읽어 담아 둔다(contracts/identity/README.md의 "공개 키").

시작할 때 읽지 않는다. 처음 필요할 때 읽고, 담아 둔 키가 있으면 Keycloak이 내려가도 그 키로 본다.
"""

import asyncio
import json
import time
from typing import Any

import httpx2
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt.algorithms import RSAAlgorithm

READ_SECONDS = 3.0
# 담아 둔 키가 하나도 없을 때 다시 읽기까지. Keycloak이 뜬 뒤 길어야 이만큼 안에 풀린다.
EMPTY_INTERVAL_SECONDS = 5.0
# 모르는 kid 때문에 다시 읽기까지. 그런 토큰으로 Keycloak을 두드리지 못하게 한다.
UNKNOWN_INTERVAL_SECONDS = 60.0


class KeysUnavailable(Exception):
    """담아 둔 키가 하나도 없고 읽지도 못했다."""


class SigningKeys:
    def __init__(self, http: httpx2.AsyncClient, url: str) -> None:
        self._http = http
        self._url = url
        self._keys: dict[str, RSAPublicKey] = {}
        self._lock = asyncio.Lock()
        # 읽기 시작한 때. 담아 둔 키가 없을 때의 읽기와 모르는 kid 때문에 다시 읽기를 따로 센다.
        self._read_at: float | None = None
        self._reread_at: float | None = None

    async def find(self, kid: str) -> RSAPublicKey | None:
        """그 이름의 공개 키. 없으면 None, 확인할 길이 없으면 KeysUnavailable이다."""
        if (key := self._keys.get(kid)) is not None:
            return key
        # 읽기는 한 번에 하나다. 기다린 요청은 앞의 읽기가 가져온 것을 먼저 본다.
        async with self._lock:
            if kid not in self._keys:
                await self._refresh()
            if not self._keys:
                raise KeysUnavailable
            return self._keys.get(kid)

    async def _refresh(self) -> None:
        now = time.monotonic()
        if not self._keys:
            if self._read_at is not None and now - self._read_at < EMPTY_INTERVAL_SECONDS:
                return
            self._read_at = now
        else:
            if self._reread_at is not None and now - self._reread_at < UNKNOWN_INTERVAL_SECONDS:
                return
            self._reread_at = now
        # 쓸 키가 없는 답은 읽지 못한 것과 같다. 담아 둔 키를 지우지 않는다.
        self._keys = await self._read() or self._keys

    async def _read(self) -> dict[str, RSAPublicKey]:
        try:
            async with asyncio.timeout(READ_SECONDS):
                # 돌리는 답(3xx)을 따라가지 않는다. 클라이언트의 설정에 기대지 않고 여기서도 끈다.
                response = await self._http.get(self._url, follow_redirects=False)
            if response.status_code != 200:
                return {}
            document = json.loads(response.content)
        except Exception:  # 연결 실패, 시간 초과, JSON이 아닌 답. 무엇이든 읽지 못한 것이다
            return {}
        listed = document.get("keys") if isinstance(document, dict) else None
        found = {}
        for entry in listed if isinstance(listed, list) else []:
            if (named := _signing_key(entry)) is not None:
                found[named[0]] = named[1]
        return found


def _signing_key(entry: Any) -> tuple[str, RSAPublicKey] | None:
    """서명을 확인하는 RSA 공개 키와 그 이름. 암호화에 쓰는 키(use: enc)는 쓰지 않는다."""
    if not isinstance(entry, dict) or entry.get("use") != "sig" or entry.get("kty") != "RSA":
        return None
    kid = entry.get("kid")
    if not isinstance(kid, str) or not kid:
        return None
    try:
        key = RSAAlgorithm.from_jwk(entry)
    except Exception:  # 읽을 수 없는 키 하나가 다른 키를 막지 않는다
        return None
    return (kid, key) if isinstance(key, RSAPublicKey) else None
