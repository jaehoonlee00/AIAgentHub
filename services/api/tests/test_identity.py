"""로그인 토큰의 확인(contracts/identity/README.md의 "토큰을 확인하는 방법")을 하나하나 본다.

토큰은 시험이 만든 키로 서명하고, 공개 키는 시험이 띄운 HTTP 서버가 준다. DB가 필요 없다.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import jwt
import pytest
from aiagenthub_api import identity
from aiagenthub_api.identity import Caller, KeySet, KeysUnavailable, Login, LoginTokens
from aiagenthub_api.problems import Problem
from aiagenthub_api.tokens import Grants
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jsonschema import Draft202012Validator
from jwt.algorithms import RSAAlgorithm
from starlette.datastructures import Headers

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = json.loads((ROOT / "contracts/identity/login-token.schema.json").read_text("utf-8"))
ISSUER = "http://127.0.0.1:18080/realms/aiagenthub"
KEY = rsa.generate_private_key(65537, 2048)
OTHER = rsa.generate_private_key(65537, 2048)


def jwk(key: rsa.RSAPrivateKey, kid: str, use: str = "sig") -> dict[str, Any]:
    return {**RSAAlgorithm.to_jwk(key.public_key(), as_dict=True), "kid": kid, "use": use}


class Keycloak:
    """공개 키를 주는 서버. 답을 바꿔 끼우고 몇 번 읽혔는지 센다."""

    def __init__(self) -> None:
        self.reads: list[str] = []
        self.status = 200
        self.headers: dict[str, str] = {}
        self.drip = 0.0
        self.body: Any = {"keys": [jwk(KEY, "s1"), jwk(OTHER, "enc", use="enc")]}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.reads.append(self.path)
                body = outer.body if isinstance(outer.body, bytes) else json.dumps(outer.body)
                self.send_response(outer.status)
                for name, value in outer.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                data = body if isinstance(body, bytes) else body.encode()
                try:
                    if outer.drip:
                        for index in range(len(data)):
                            self.wfile.write(data[index : index + 1])
                            time.sleep(outer.drip)
                    else:
                        self.wfile.write(data)
                except OSError:
                    pass  # 기다리다 끊은 것이다

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/certs"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


@pytest.fixture
def keycloak() -> Iterator[Keycloak]:
    keycloak = Keycloak()
    yield keycloak
    keycloak.server.shutdown()
    keycloak.server.server_close()


@pytest.fixture
def tokens(keycloak: Keycloak) -> LoginTokens:
    return LoginTokens(ISSUER, KeySet(keycloak.url))


def claims(**changes: Any) -> dict[str, Any]:
    """맞는 토큰의 클레임. 값이 ...인 것은 뺀다."""
    now = int(time.time())
    body = {
        "iss": ISSUER,
        "aud": ["aiagenthub-api", "aiagenthub"],
        "azp": "aiagenthub-chat",
        "typ": "Bearer",
        "sub": "0f7f3b1e-52a1-4c0e-9a55-6a3f0f6f1a01",
        "preferred_username": "fin-kim",
        "aiagenthub_roles": ["finance_officer"],
        "aiagenthub_owns": ["영업1팀"],
        "iat": now,
        "exp": now + 300,
        **changes,
    }
    return {name: value for name, value in body.items() if value is not ...}


def sign(body: dict[str, Any], key: Any = KEY, algorithm: str = "RS256", **header: Any) -> str:
    return jwt.encode(body, key, algorithm=algorithm, headers={"kid": "s1", **header})


def by_hand(header: dict[str, Any], body: dict[str, Any], secret: bytes | None = None) -> str:
    """PyJWT가 만들어 주지 않는 토큰."""

    def part(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    signed = f"{part(json.dumps(header).encode())}.{part(json.dumps(body).encode())}"
    if secret is None:
        return signed + "."
    return f"{signed}.{part(hmac.digest(secret, signed.encode(), hashlib.sha256))}"


def bearer(*tokens: str) -> Headers:
    return Headers(raw=[(b"authorization", f"Bearer {token}".encode()) for token in tokens])


async def refusal(
    tokens: LoginTokens, headers: Headers, caplog: pytest.LogCaptureFixture
) -> tuple[str, Any]:
    """거부의 코드와 로그에 남은 사유."""
    caplog.clear()
    with caplog.at_level(logging.INFO, "aiagenthub_api"), pytest.raises(Problem) as problem:
        await tokens.caller(headers)
    (record,) = caplog.records
    return problem.value.code, (record.msg, vars(record).get("reason"))


@pytest.mark.parametrize(
    ("changes", "grants"),
    [
        ({}, Grants(("finance_officer",), ("영업1팀",))),
        ({"aud": "aiagenthub-api"}, Grants(("finance_officer",), ("영업1팀",))),
        ({"aiagenthub_owns": ...}, Grants(("finance_officer",), ())),
        ({"aiagenthub_roles": ...}, Grants((), ("영업1팀",))),
        ({"aiagenthub_roles": ..., "aiagenthub_owns": ...}, Grants()),
        ({"aiagenthub_roles": [], "aiagenthub_owns": []}, Grants()),
        (
            {"aiagenthub_roles": ["a" * 40] * 8, "aiagenthub_owns": ["부" * 50] * 32},
            Grants(("a" * 40,) * 8, ("부" * 50,) * 32),
        ),
    ],
)
async def test_good_token(tokens: LoginTokens, changes: dict[str, Any], grants: Grants) -> None:
    body = claims(**changes)
    Draft202012Validator(SCHEMA).validate(body)  # 시험의 토큰이 계약의 꼴이다
    caller = await tokens.caller(bearer(sign(body)))
    assert caller == Caller("fin-kim", Login(grants, body["exp"]))
    assert "finance_officer" not in repr(caller)


def now() -> int:
    return int(time.time())


WRONG: dict[str, tuple[Callable[[], str], str]] = {
    "JWT가 아님": (lambda: "abc", "malformed"),
    "빈칸": (lambda: sign(claims()) + " x", "malformed"),
    "줄바꿈": (lambda: sign(claims()) + "\n", "malformed"),
    "헤더가 JSON이 아님": (lambda: "abc.abc.abc", "malformed"),
    "kid가 수": (lambda: by_hand({"alg": "RS256", "kid": 1}, claims()), "malformed"),
    "alg가 none": (lambda: by_hand({"alg": "none", "kid": "s1"}, claims()), "algorithm"),
    "alg가 없음": (lambda: by_hand({"kid": "s1"}, claims()), "algorithm"),
    "RS512": (lambda: sign(claims(), algorithm="RS512"), "algorithm"),
    "PS256": (lambda: sign(claims(), algorithm="PS256"), "algorithm"),
    "다른 키": (lambda: sign(claims(), OTHER), "signature"),
    "서명 없음": (lambda: by_hand({"alg": "RS256", "kid": "s1"}, claims()), "signature"),
    "kid 없음": (lambda: jwt.encode(claims(), KEY, algorithm="RS256"), "signature"),
    "모르는 kid": (lambda: sign(claims(), kid="s2"), "signature"),
    "암호화용 키": (lambda: sign(claims(), OTHER, kid="enc"), "signature"),
    "다른 발급자": (lambda: sign(claims(iss=ISSUER + "/")), "issuer"),
    "발급자 없음": (lambda: sign(claims(iss=...)), "issuer"),
    "만료": (lambda: sign(claims(iat=now() - 300, exp=now())), "expired"),
    "exp 없음": (lambda: sign(claims(exp=...)), "claims"),
    "iat 없음": (lambda: sign(claims(iat=...)), "claims"),
    "exp가 실수": (lambda: sign(claims(exp=now() + 200.5)), "claims"),
    "exp가 참": (lambda: sign(claims(exp=True)), "claims"),
    "수명이 301초": (lambda: sign(claims(iat=now(), exp=now() + 301)), "claims"),
    # 실수로 바꿀 수 없는 큰 정수도 오류가 아니라 거부다.
    "iat가 아주 큼": (lambda: sign(claims(iat=10**400, exp=10**400 + 300)), "claims"),
    "ID 토큰": (lambda: sign(claims(typ="ID")), "claims"),
    "갱신 토큰": (lambda: sign(claims(typ="Refresh")), "claims"),
    "typ 없음": (lambda: sign(claims(typ=...)), "claims"),
    "승인 창구의 대상": (lambda: sign(claims(aud="aiagenthub-approvals")), "audience"),
    "기본 대상": (lambda: sign(claims(aud=["account"])), "audience"),
    "대상의 일부": (lambda: sign(claims(aud="aiagenthub-api-x")), "audience"),
    "대상 없음": (lambda: sign(claims(aud=...)), "audience"),
    "대상이 사전": (lambda: sign(claims(aud={"aiagenthub-api": 1})), "audience"),
    "대상에 수가 섞임": (lambda: sign(claims(aud=["aiagenthub-api", 1])), "audience"),
    "다른 클라이언트": (lambda: sign(claims(azp="aiagenthub-desk")), "client"),
    "클라이언트 없음": (lambda: sign(claims(azp=...)), "client"),
    "이름 없음": (lambda: sign(claims(preferred_username=...)), "username"),
    "이름이 수": (lambda: sign(claims(preferred_username=1)), "username"),
    **{
        f"이름 {name!r}": (
            lambda name=name: sign(claims(preferred_username=name)),
            "username",
        )
        for name in ("", "Fin-Kim", "fin kim", "김재무", "a@b", "a" * 65, "fin-kim\n", "-a")
    },
    **{
        f"역할 {str(value)[:20]!r}": (
            lambda value=value: sign(claims(aiagenthub_roles=value)),
            "attributes",
        )
        for value in (
            "finance_officer",
            None,
            {"finance_officer": 1},
            ["finance_officer", 1],
            ["finance_officer", "Bad"],
            ["finance_officer\n"],
            [""],
            ["a" * 41],
            ["a"] * 9,
        )
    },
    **{
        f"부서 {str(value)[:20]!r}": (
            lambda value=value: sign(claims(aiagenthub_owns=value)),
            "attributes",
        )
        for value in ("영업1팀", None, ["영업1팀", ""], ["부" * 51], [1], ["부"] * 33)
    },
}


@pytest.mark.parametrize("name", WRONG)
async def test_wrong_token(
    tokens: LoginTokens, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    make, reason = WRONG[name]
    found = await refusal(tokens, bearer(make()), caplog)
    assert found == ("invalid_token", ("identity.rejected", reason))


async def test_issued_at_may_be_ahead_by_a_minute(
    tokens: LoginTokens, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """60초는 받고 61초는 거부한다. 수명은 둘 다 상한 안이다. 경계를 보려고 시계를 세운다."""
    at = now()
    monkeypatch.setattr(identity.time, "time", lambda: float(at))
    for lifetime in (300, 100):
        near = sign(claims(iat=at + 60, exp=at + 60 + lifetime))
        assert (await tokens.caller(bearer(near))).name == "fin-kim"
        far = sign(claims(iat=at + 61, exp=at + 61 + lifetime))
        found = await refusal(tokens, bearer(far), caplog)
        assert found == ("invalid_token", ("identity.rejected", "claims"))


async def test_public_key_used_as_a_secret(
    tokens: LoginTokens, caplog: pytest.LogCaptureFixture
) -> None:
    """RS256의 공개 키를 HS256의 비밀로 쓴 서명."""
    public = KEY.public_key()
    for encoding in (Encoding.PEM, Encoding.DER):
        secret = public.public_bytes(encoding, PublicFormat.SubjectPublicKeyInfo)
        forged = by_hand({"alg": "HS256", "kid": "s1"}, claims(), secret)
        assert (await refusal(tokens, bearer(forged), caplog))[1][1] == "algorithm"


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ([], "missing"),
        ([(b"x-user-id", b"fin-kim")], "missing"),
        ([(b"cookie", b"Authorization=Bearer x")], "missing"),
        ([(b"authorization", b"")], "malformed"),
        ([(b"authorization", b"Bearer ")], "malformed"),
        ([(b"authorization", b"Basic YTpi")], "malformed"),
        ([(b"authorization", b"Bearer \xff.\xff.\xff")], "malformed"),
    ],
)
async def test_wrong_header(
    tokens: LoginTokens,
    keycloak: Keycloak,
    caplog: pytest.LogCaptureFixture,
    raw: list[tuple[bytes, bytes]],
    reason: str,
) -> None:
    found = await refusal(tokens, Headers(raw=raw), caplog)
    assert found == ("invalid_token", ("identity.rejected", reason))
    assert keycloak.reads == []


async def test_two_headers_and_a_wrong_algorithm_do_not_reach_keycloak(
    tokens: LoginTokens, keycloak: Keycloak, caplog: pytest.LogCaptureFixture
) -> None:
    good = sign(claims())
    assert (await refusal(tokens, bearer(good, good), caplog))[1][1] == "malformed"
    forged = by_hand({"alg": "none", "kid": "s1"}, claims())
    assert (await refusal(tokens, bearer(forged), caplog))[1][1] == "algorithm"
    assert keycloak.reads == []


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_unknown_key_is_read_again_once_a_minute(keycloak: Keycloak) -> None:
    clock = Clock()
    keys = KeySet(keycloak.url, clock)
    assert await keys.find("s1") is not None
    # 처음 읽은 직후라도 모르는 kid에는 바로 한 번 다시 읽는다. 그다음은 60초 뒤다.
    for _ in range(3):
        assert await keys.find("s2") is None
    assert len(keycloak.reads) == 2
    clock.now += 59.9
    assert await keys.find("s2") is None
    assert len(keycloak.reads) == 2
    clock.now += 0.1
    # 함께 온 요청들도 한 번만 읽는다. 그사이 서명 키가 바뀌었다.
    keycloak.body = {"keys": [jwk(OTHER, "s2")]}
    found = await asyncio.gather(*(keys.find("s2") for _ in range(10)))
    assert all(key is not None for key in found)
    assert len(keycloak.reads) == 3
    assert await keys.find("s1") is None  # 다시 읽은 답에 없는 키는 버린다
    assert len(keycloak.reads) == 3


async def test_a_key_replaced_right_after_the_first_read_is_found(keycloak: Keycloak) -> None:
    keys = KeySet(keycloak.url, Clock())
    await keys.find("s1")
    keycloak.body = {"keys": [jwk(OTHER, "s2")]}
    assert await keys.find("s2") is not None
    assert len(keycloak.reads) == 2


async def test_kept_keys_outlive_keycloak(keycloak: Keycloak) -> None:
    clock = Clock()
    keys = KeySet(keycloak.url, clock)
    await keys.find("s1")
    keycloak.status = 500
    assert await keys.find("s2") is None  # 확인하지 못한 것이 아니라 모르는 키다
    assert await keys.find("s1") is not None
    assert len(keycloak.reads) == 2
    # 읽지 못한 다시 읽기도 센다.
    keycloak.status = 200
    clock.now += 59.9
    assert await keys.find("s2") is None
    assert len(keycloak.reads) == 2


async def test_without_keys_reading_is_tried_every_five_seconds(
    keycloak: Keycloak, caplog: pytest.LogCaptureFixture
) -> None:
    clock = Clock()
    tokens = LoginTokens(ISSUER, KeySet(keycloak.url, clock))
    keycloak.status = 503
    good = bearer(sign(claims()))
    unavailable = ("identity_unavailable", ("identity.unavailable", None))
    assert await refusal(tokens, good, caplog) == unavailable
    keycloak.status = 200
    clock.now += 4.9
    assert await refusal(tokens, good, caplog) == unavailable
    assert len(keycloak.reads) == 1
    clock.now += 0.1
    assert (await tokens.caller(good)).name == "fin-kim"
    assert len(keycloak.reads) == 2


@pytest.mark.parametrize(
    "body",
    [
        b"<html>",
        b"\xff",
        [],
        {},
        {"keys": None},
        {"keys": ["s1"]},
        {"keys": []},
        {"keys": [{"kid": "s1", "use": "sig", "kty": "EC"}]},
        {"keys": [{**jwk(KEY, "s1"), "n": "!"}]},
        {"keys": [{**jwk(KEY, "s1"), "kid": None}]},
        {"keys": [{k: v for k, v in jwk(KEY, "s1").items() if k != "use"}]},
        {"keys": [jwk(KEY, "s1", use="enc")]},
    ],
    ids=lambda body: str(body)[:30],
)
async def test_answer_without_usable_keys(keycloak: Keycloak, body: Any) -> None:
    keycloak.body = body
    with pytest.raises(KeysUnavailable):
        await KeySet(keycloak.url).find("s1")


async def test_one_broken_key_does_not_hide_the_others(keycloak: Keycloak) -> None:
    keycloak.body = {"keys": [{**jwk(OTHER, "bad"), "n": "!"}, jwk(KEY, "s1")]}
    assert await KeySet(keycloak.url).find("s1") is not None


async def test_redirects_and_proxies_are_not_followed(
    keycloak: Keycloak, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    assert await KeySet(keycloak.url).find("s1") is not None
    keycloak.status, keycloak.headers = 302, {"Location": "/elsewhere"}
    with pytest.raises(KeysUnavailable):
        await KeySet(keycloak.url).find("s1")
    assert keycloak.reads == ["/certs", "/certs"]


async def test_slow_answer_is_cut_as_a_whole(
    keycloak: Keycloak, monkeypatch: pytest.MonkeyPatch
) -> None:
    """조금씩 보내는 답은 읽기마다 거는 제한을 지난다. 전체에 걸린 제한이 끊는다."""
    monkeypatch.setattr(identity, "READ_SECONDS", 0.3)
    keycloak.drip = 0.02
    started = time.monotonic()
    with pytest.raises(KeysUnavailable):
        await KeySet(keycloak.url).find("s1")
    assert time.monotonic() - started < 3


def test_what_a_tool_token_may_carry() -> None:
    full = Grants(("finance_officer",), ("영업1팀",))
    alive = Caller("lead-choi", Login(full, int(time.time()) + 60))
    assert alive.grants_for("lead-choi") == full
    assert alive.grants_for("fin-kim") == Grants()
    assert Caller("lead-choi", Login(full, int(time.time()))).grants_for("lead-choi") == Grants()
    assert Caller("lead-choi").grants_for("lead-choi") is None


def test_who_may_touch_a_session() -> None:
    def caller(name: str, *roles: str) -> Caller:
        return Caller(name, Login(Grants(roles), 0))

    for who, see, write in (
        (caller("a"), True, True),
        (caller("b"), False, False),
        (caller("b", "finance_officer"), False, False),
        (caller("b", "session_operator"), True, False),
        (Caller("b"), True, True),  # header 방식은 M1 그대로다
    ):
        assert (who.can_see("a"), who.can_write("a")) == (see, write)
    assert caller("b", "session_operator").is_operator
    # header 방식은 남의 세션을 보지만 역할을 모르므로 운영자가 아니다. 목록에 남의 것이 없다.
    assert not any(who.is_operator for who in (caller("b", "finance_officer"), Caller("b")))
