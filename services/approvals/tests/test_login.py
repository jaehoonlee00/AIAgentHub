"""로그인 토큰으로 사람을 얻는 방식(oidc). contracts/identity/README.md의 표를 줄마다 본다."""

import asyncio
import hashlib
import hmac
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from aiagenthub_approvals import identity, jwks
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jsonschema import Draft202012Validator

from .conftest import ROOT, Desk, closed_port, open_desk, refusal
from .fakes import CLOSE, DATA_VERSION, ISSUER, FakeKeycloak, FakeOpa, FakeWriter, b64
from .test_decide import ACTIONS, REASON

LIST = "/v1/transfer-requests"


@pytest.fixture
async def desk(
    opa: FakeOpa, writer: FakeWriter, keycloak: FakeKeycloak, tmp_path: Path
) -> AsyncIterator[Desk]:
    """단계 2의 짝이 맞는 구성. 자료의 방식이 token이다."""
    opa.source = "token"
    log = tmp_path / "records" / "approvals.jsonl"
    async for opened in open_desk(opa.url, writer.url, log, keycloak.certs):
        yield opened


async def send(
    desk: Desk, token: str, method: str = "GET", path: str = LIST, **options: Any
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"}
    return await desk.call(method, path, user=None, headers=headers, **options)


async def decide(desk: Desk, token: str, action: str, request_id: str) -> httpx.Response:
    path = f"{LIST}/{request_id}/{action}"
    options = {"json": {"reason": REASON}} if action == "reject" else {}
    return await send(desk, token, "POST", path, **options)


def reasons(caplog: pytest.LogCaptureFixture) -> list[Any]:
    return [vars(line)["reason"] for line in caplog.records if line.msg == "identity.rejected"]


# 맞는 토큰


async def test_the_owner_in_the_token_decides(
    desk: Desk, opa: FakeOpa, writer: FakeWriter, keycloak: FakeKeycloak
) -> None:
    stored = writer.add()
    token = keycloak.token("lead-park", aiagenthub_roles=["session_operator"])
    assert (await send(desk, token)).json() == {"requests": [stored]}
    response = await decide(desk, token, "approve", stored["request_id"])
    assert (response.status_code, response.json()["status"]) == (200, "executed")
    subject = {"id": "lead-park", "roles": ["session_operator"], "owns": ["영업2팀"]}
    assert [question["subject"] for question in opa.asked] == [subject, subject]
    ((_, _, body),) = writer.decisions
    assert body["decided_by"] == "lead-park"
    # 기록에는 사람만 있다. 역할, 부서, 자료의 방식은 넣지 않는다.
    attempt, _ = desk.records()
    assert attempt["user"] == "lead-park"
    assert attempt["policy"] == {"outcome": "allow", "data_version": DATA_VERSION}
    assert keycloak.reads == 1


async def test_the_four_refusals_of_the_desk(
    desk: Desk, writer: FakeWriter, keycloak: FakeKeycloak
) -> None:
    """AC-M3-23. 없는 토큰, 다른 서명, 다른 대상, 지난 토큰은 누구 이름이든 401이다."""
    stored = writer.add()
    path = f"{LIST}/{stored['request_id']}/approve"
    now = int(time.time())
    missing = await desk.call("POST", path, user="lead-park")
    forged = keycloak.sign(keycloak.claims(), key="next", kid="current")
    tokens = [
        forged,
        keycloak.token(aud="aiagenthub-api"),
        keycloak.token(iat=now - 301, exp=now - 1),
    ]
    answers = [missing] + [await send(desk, token, "POST", path) for token in tokens]
    for answer in answers:
        assert refusal(answer) == (401, "invalid_token", None)
        assert answer.headers["www-authenticate"] == "Bearer"
    # 어느 것이 틀렸는지 답으로 가려 주지 않는다.
    assert len({answer.text for answer in answers}) == 1
    assert writer.requests[stored["request_id"]]["status"] == "pending"
    assert (writer.calls, desk.records()) == ([], [])


async def test_a_changed_department_changes_the_verdict(
    desk: Desk, writer: FakeWriter, keycloak: FakeKeycloak
) -> None:
    """AC-M3-26. 토큰의 부서만 바꾸면 판정이 바뀐다. 코드도 정책의 파일도 그대로다."""
    first, second = writer.add(), writer.add()
    moved = keycloak.token(aiagenthub_owns=["영업1팀"])
    for action in ACTIONS:
        assert refusal(await decide(desk, moved, action, first["request_id"])) == (
            403,
            "not_permitted",
            "not_budget_owner",
        )
    assert (await send(desk, moved)).json() == {"requests": []}
    for removed in (None, []):
        token = keycloak.token(aiagenthub_owns=removed)
        assert refusal(await send(desk, token)) == (403, "not_permitted", "not_budget_owner")
    answer = await decide(desk, keycloak.token("staff-jung"), "approve", second["request_id"])
    assert answer.json()["decided_by"] == "staff-jung"


async def test_own_request_is_refused_by_the_name_in_the_token(
    desk: Desk, writer: FakeWriter, keycloak: FakeKeycloak
) -> None:
    own = writer.add(requested_by="lead-park")
    answer = await decide(desk, keycloak.token("lead-park"), "approve", own["request_id"])
    assert refusal(answer) == (403, "not_permitted", "self_approval")


async def test_the_user_header_is_not_read(
    desk: Desk, opa: FakeOpa, keycloak: FakeKeycloak
) -> None:
    headers = {"Authorization": f"Bearer {keycloak.token('lead-park')}"}
    assert (await desk.call("GET", LIST, user="lead-choi", headers=headers)).status_code == 200
    assert (await desk.call("GET", LIST, user="Not A Name", headers=headers)).status_code == 200
    assert [question["subject"]["id"] for question in opa.asked] == ["lead-park"] * 2


@pytest.mark.parametrize("audience", ["aiagenthub-approvals", ["account", "aiagenthub-approvals"]])
async def test_the_audience_may_be_one_name_or_a_list(
    desk: Desk, keycloak: FakeKeycloak, audience: Any
) -> None:
    assert (await send(desk, keycloak.token(aud=audience))).status_code == 200


# 받지 않는 토큰


def _unsigned(keycloak: FakeKeycloak) -> str:
    header = {"alg": "none", "typ": "JWT", "kid": "current"}
    body = json.dumps(keycloak.claims()).encode()
    return f"{b64(json.dumps(header).encode())}.{b64(body)}."


def _public_key_as_secret(keycloak: FakeKeycloak) -> str:
    """공개 키의 글을 비밀 삼아 HS256으로 서명한다. 라이브러리가 막으므로 손으로 만든다."""
    header = {"alg": "HS256", "typ": "JWT", "kid": "current"}
    body = json.dumps(keycloak.claims()).encode()
    signing = f"{b64(json.dumps(header).encode())}.{b64(body)}"
    public = keycloak.keys["current"].public_key()
    secret = public.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    return f"{signing}.{b64(hmac.digest(secret, signing.encode(), hashlib.sha256))}"


def _tampered(keycloak: FakeKeycloak) -> str:
    header, _, signature = keycloak.token().split(".")
    return f"{header}.{b64(json.dumps(keycloak.claims('lead-choi')).encode())}.{signature}"


def _with(**changes: Any) -> Callable[[FakeKeycloak], str]:
    return lambda keycloak: keycloak.token(**changes)


def _lived(seconds: int, left: int = 200) -> Callable[[FakeKeycloak], str]:
    def make(keycloak: FakeKeycloak) -> str:
        expires = int(time.time()) + left
        return keycloak.token(exp=expires, iat=expires - seconds)

    return make


def _bad_tokens() -> list[Any]:
    cases: dict[str, tuple[str, Callable[[FakeKeycloak], str]]] = {
        "JWT가 아니다": ("malformed", lambda keycloak: "not-a-token"),
        "세 토막이 아니다": ("malformed", lambda keycloak: "a.b"),
        "머리가 목록": ("malformed", lambda keycloak: f"{b64(b'[]')}.{b64(b'{}')}.{b64(b'x')}"),
        "깊은 머리": ("malformed", lambda keycloak: f"{b64(b'[' * 9000)}.{b64(b'{}')}.eA"),
        "alg가 none": ("algorithm", _unsigned),
        "공개 키로 만든 HS256": ("algorithm", _public_key_as_secret),
        "내용을 바꿨다": ("signature", _tampered),
        "다른 키의 서명": ("signature", lambda k: k.sign(k.claims(), key="next", kid="current")),
        "모르는 kid": ("signature", lambda k: k.sign(k.claims(), kid="unknown")),
        "암호화에 쓰는 키": ("signature", lambda k: k.sign(k.claims(), key="encryption")),
        "본문이 목록": ("malformed", lambda k: k.sign([])),
        "본문이 JSON이 아니다": ("malformed", lambda k: k.sign(b"{")),
        "다른 발급자": ("issuer", _with(iss="http://127.0.0.1:18080/realms/other")),
        "끝에 빗금이 붙은 발급자": ("issuer", _with(iss=f"{ISSUER}/")),
        "발급자가 목록": ("issuer", _with(iss=[ISSUER])),
        "발급자가 없다": ("issuer", _with(iss=None)),
        "지났다": ("expired", _lived(300, left=0)),
        "exp가 없다": ("claims", _with(exp=None)),
        "iat가 없다": ("claims", _with(iat=None)),
        "exp가 글자": ("claims", _with(exp="4102444800")),
        "exp가 실수": ("claims", lambda k: k.token(exp=time.time() + 100)),
        "iat가 참": ("claims", _with(iat=True)),
        "수명이 301초": ("claims", _lived(301)),
        "ID 토큰": ("claims", _with(typ="ID")),
        "갱신 토큰": ("claims", _with(typ="Refresh")),
        "typ가 없다": ("claims", _with(typ=None)),
        "진입 API에 낸 토큰": (
            "audience",
            _with(aud=["aiagenthub-api", "aiagenthub"], azp="aiagenthub-chat"),
        ),
        "대상이 없다": ("audience", _with(aud=None)),
        "대상이 이름의 일부": ("audience", _with(aud="aiagenthub-approvals-2")),
        "대상에 글자가 아닌 것": ("audience", _with(aud=["aiagenthub-approvals", 1])),
        "대상이 객체": ("audience", _with(aud={"aiagenthub-approvals": 1})),
        "다른 클라이언트": ("client", _with(azp="aiagenthub-chat")),
        "클라이언트가 없다": ("client", _with(azp=None)),
        "이름이 없다": ("username", _with(preferred_username=None)),
        "빈 이름": ("username", _with(preferred_username="")),
        "빈칸이 든 이름": ("username", _with(preferred_username="lead park")),
        "대문자 이름": ("username", _with(preferred_username="Lead-Park")),
        "줄바꿈이 붙은 이름": ("username", _with(preferred_username="lead-park\n")),
        "주소 꼴의 이름": ("username", _with(preferred_username="lead@example.com")),
        "65자 이름": ("username", _with(preferred_username="a" * 65)),
        "이름이 수": ("username", _with(preferred_username=7)),
        "역할이 글자": ("attributes", _with(aiagenthub_roles="finance_officer")),
        "역할이 객체": ("attributes", _with(aiagenthub_roles={"finance_officer": True})),
        "역할에 수": ("attributes", _with(aiagenthub_roles=["finance_officer", 1])),
        "줄바꿈이 붙은 역할": ("attributes", _with(aiagenthub_roles=["finance_officer\n"])),
        "형식이 틀린 역할": ("attributes", _with(aiagenthub_roles=["default-roles"])),
        "역할 아홉": ("attributes", _with(aiagenthub_roles=[f"r{n}" for n in range(9)])),
        "부서가 글자": ("attributes", _with(aiagenthub_owns="영업2팀")),
        "빈 부서": ("attributes", _with(aiagenthub_owns=["영업2팀", ""])),
        "51자 부서": ("attributes", _with(aiagenthub_owns=["가" * 51])),
        "부서 서른셋": ("attributes", _with(aiagenthub_owns=["영업2팀"] * 33)),
    }
    return [pytest.param(make, reason, id=name) for name, (reason, make) in cases.items()]


@pytest.mark.parametrize(("make", "reason"), _bad_tokens())
async def test_a_token_that_fails_any_check_is_refused_first(
    desk: Desk,
    opa: FakeOpa,
    writer: FakeWriter,
    keycloak: FakeKeycloak,
    caplog: pytest.LogCaptureFixture,
    make: Callable[[FakeKeycloak], str],
    reason: str,
) -> None:
    token = make(keycloak)
    # 형식이 틀린 번호보다 먼저 본다.
    for path in (LIST, f"{LIST}/nope"):
        assert refusal(await send(desk, token, path=path)) == (401, "invalid_token", None)
    answer = await send(desk, token, "POST", f"{LIST}/nope/reject", content=b"{")
    assert refusal(answer) == (401, "invalid_token", None)
    assert reasons(caplog) == [reason] * 3
    assert (opa.asked, writer.calls, desk.records()) == ([], [], [])


async def test_issued_at_may_be_ahead_by_a_minute(
    desk: Desk,
    keycloak: FakeKeycloak,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """60초는 받고 61초는 거부한다. 수명은 둘 다 상한 안이다. 경계를 보려고 시계를 세운다."""
    now = int(time.time())
    monkeypatch.setattr(identity.time, "time", lambda: float(now))
    for lifetime in (300, 100):
        near = keycloak.token(iat=now + 60, exp=now + 60 + lifetime)
        assert (await send(desk, near)).status_code == 200
        far = keycloak.token(iat=now + 61, exp=now + 61 + lifetime)
        assert refusal(await send(desk, far)) == (401, "invalid_token", None)
    huge = keycloak.token(iat=10**400, exp=10**400)  # 실수로 바꾸지 못하는 정수다
    assert refusal(await send(desk, huge)) == (401, "invalid_token", None)
    assert reasons(caplog) == ["claims"] * 3


async def test_null_claims_are_not_empty_lists(desk: Desk, keycloak: FakeKeycloak) -> None:
    for claim in ("aiagenthub_roles", "aiagenthub_owns"):
        token = keycloak.sign(keycloak.claims() | {claim: None})
        assert refusal(await send(desk, token)) == (401, "invalid_token", None)


async def test_only_one_bearer_header_is_read(
    desk: Desk, keycloak: FakeKeycloak, caplog: pytest.LogCaptureFixture
) -> None:
    token = keycloak.token()
    bad: list[tuple[Any, str]] = [
        ({}, "missing"),
        ({"X-User-Id": "lead-park"}, "missing"),
        ({"Cookie": f"token={token}"}, "missing"),
        ([("Authorization", f"Bearer {token}")] * 2, "malformed"),
        ({"Authorization": token}, "malformed"),
        ({"Authorization": f"Basic {token}"}, "malformed"),
        ({"Authorization": f"bearer {token}"}, "malformed"),
        ({"Authorization": "Bearer "}, "malformed"),
        ({"Authorization": "Bearer"}, "malformed"),
        ({"Authorization": ""}, "malformed"),
    ]
    for headers, reason in bad:
        caplog.clear()
        response = await desk.client.get(f"{LIST}?access_token={token}", headers=headers)
        assert refusal(response) == (401, "invalid_token", None)
        assert response.headers["www-authenticate"] == "Bearer"
        assert reasons(caplog) == [reason]
    assert keycloak.reads == 0


async def test_requests_that_name_another_algorithm_never_reach_keycloak(
    desk: Desk, keycloak: FakeKeycloak
) -> None:
    for token in ("x", _unsigned(keycloak), _public_key_as_secret(keycloak)):
        assert refusal(await send(desk, token)) == (401, "invalid_token", None)
    assert keycloak.reads == 0


async def test_the_token_of_the_tests_follows_the_contract(keycloak: FakeKeycloak) -> None:
    """시험이 만드는 토큰이 계약의 스키마에 맞는다."""
    schema = json.loads((ROOT / "contracts/identity/login-token.schema.json").read_text("utf-8"))
    claims = keycloak.claims(aiagenthub_roles=["finance_officer"])
    Draft202012Validator(schema).validate(claims)


# 짝이 어긋난 구성: 로그인 신원에 policy_data의 자료


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({}, id="부서가 있는 사람"),
        pytest.param(
            {"aiagenthub_owns": None, "aiagenthub_roles": None}, id="역할과 부서를 모두 뺀 사람"
        ),
    ],
)
async def test_a_verdict_from_the_other_kind_of_data_is_not_used(
    desk: Desk,
    opa: FakeOpa,
    writer: FakeWriter,
    keycloak: FakeKeycloak,
    caplog: pytest.LogCaptureFixture,
    changes: dict[str, Any],
) -> None:
    """자료에는 lead-park가 영업2팀의 책임자로 있다. 그 허용을 쓰면 뺀 권한이 살아난다."""
    opa.source = "policy_data"
    stored = writer.add()
    token = keycloak.token("lead-park", **changes)
    expected = (503, "policy_unavailable", None)
    for path in (LIST, f"{LIST}/{stored['request_id']}"):
        assert refusal(await send(desk, token, path=path)) == expected
    for action in ACTIONS:
        assert refusal(await decide(desk, token, action, stored["request_id"])) == expected
    assert writer.decisions == []
    unchecked = {"outcome": "unchecked", "reason": "policy_invalid"}
    assert [record["policy"] for record in desk.records()] == [unchecked] * 2
    # 자료에 없는 사람의 거부도 쓰지 않는다.
    assert refusal(await send(desk, keycloak.token("ops-han", **changes))) == expected
    lines = [vars(line) for line in caplog.records if line.msg == "policy.unchecked"]
    assert {line["detail"] for line in lines} == {"identity_source"}


# 공개 키


async def test_without_any_key_the_answer_is_unavailable(
    desk: Desk,
    opa: FakeOpa,
    keycloak: FakeKeycloak,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(jwks.time, "monotonic", lambda: clock[0])
    answers: list[Any] = [
        CLOSE,
        (500, {}),
        (200, b"not json"),
        (200, []),
        (200, {"keys": []}),
        (200, {"keys": [keycloak.jwk("encryption"), {"kty": "RSA", "use": "sig", "kid": "bad"}]}),
        (302, {"keys": [keycloak.jwk("current")]}),  # 진짜 키가 있는 자리를 가리킨다
    ]
    token = keycloak.token()
    for count, answer in enumerate(answers, start=1):
        keycloak.script = lambda answer=answer: answer
        for _ in range(2):  # 5초 안의 두 번째 요청은 읽지 않는다
            assert refusal(await send(desk, token)) == (503, "identity_unavailable", None)
        assert keycloak.reads == count
        clock[0] += 5.0
    logged = [record for record in caplog.records if record.msg == "identity.unavailable"]
    assert [record.levelname for record in logged] == ["ERROR"] * 2 * len(answers)
    assert keycloak.url not in "".join(str(vars(record)) for record in logged)
    assert opa.asked == []
    # Keycloak이 뜨면 다시 띄우지 않아도 풀린다.
    keycloak.script = None
    assert (await send(desk, token)).status_code == 200


async def test_reading_the_keys_has_a_limit(
    opa: FakeOpa,
    writer: FakeWriter,
    keycloak: FakeKeycloak,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(jwks, "READ_SECONDS", 0.3)

    def slow() -> Any:
        time.sleep(0.8)
        return 200, {"keys": [keycloak.jwk("current")]}

    keycloak.script = slow
    down = f"http://127.0.0.1:{closed_port()}/certs"
    for number, url in enumerate((keycloak.certs, down)):
        async for desk in open_desk(opa.url, writer.url, tmp_path / f"{number}" / "a", url):
            started = time.monotonic()
            answer = await send(desk, keycloak.token())
            assert refusal(answer) == (503, "identity_unavailable", None)
            assert time.monotonic() - started < 0.7


async def test_known_keys_keep_working_when_keycloak_is_down(
    desk: Desk, opa: FakeOpa, keycloak: FakeKeycloak
) -> None:
    opa.source = "token"
    assert (await send(desk, keycloak.token())).status_code == 200
    keycloak.script = lambda: (200, {"keys": []})
    # 모르는 kid로 다시 읽은 답에 쓸 키가 없다. 담아 둔 키를 지우지 않는다.
    unknown = keycloak.sign(keycloak.claims(), kid="unknown")
    assert refusal(await send(desk, unknown)) == (401, "invalid_token", None)
    assert keycloak.reads == 2
    assert (await send(desk, keycloak.token())).status_code == 200


async def test_a_new_signing_key_is_read_at_most_once_a_minute(
    desk: Desk, keycloak: FakeKeycloak, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(jwks.time, "monotonic", lambda: clock[0])
    assert (await send(desk, keycloak.token())).status_code == 200
    fresh = keycloak.sign(keycloak.claims(), key="next")
    # 처음 읽은 직후라도 모르는 kid에는 한 번 다시 읽는다. 그다음은 60초 뒤다.
    for _ in range(3):
        assert refusal(await send(desk, fresh)) == (401, "invalid_token", None)
    assert keycloak.reads == 2
    keycloak.published = ["next"]
    clock[0] += 59.9
    assert refusal(await send(desk, fresh)) == (401, "invalid_token", None)
    assert keycloak.reads == 2
    clock[0] += 0.1
    assert (await send(desk, fresh)).status_code == 200
    assert keycloak.reads == 3
    # 읽은 답으로 바꾼다. 내려간 키로 서명한 토큰은 받지 않는다.
    assert refusal(await send(desk, keycloak.token())) == (401, "invalid_token", None)


async def test_requests_that_arrive_together_read_the_keys_once(
    desk: Desk, keycloak: FakeKeycloak
) -> None:
    def slow() -> Any:
        time.sleep(0.2)
        return 200, {"keys": [keycloak.jwk("current")]}

    keycloak.script = slow
    answers = await asyncio.gather(*(send(desk, keycloak.token()) for _ in range(5)))
    assert [answer.status_code for answer in answers] == [200] * 5
    assert keycloak.reads == 1


# 남기지 않는 것


async def test_the_token_and_its_claims_are_written_nowhere(
    desk: Desk, writer: FakeWriter, keycloak: FakeKeycloak, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    stored = writer.add()
    good = keycloak.token(aiagenthub_roles=["finance_officer"])
    bad = keycloak.token("lead-hidden", azp="aiagenthub-chat")
    answers = [
        await decide(desk, good, "approve", stored["request_id"]),
        await decide(desk, bad, "approve", stored["request_id"]),
        await send(desk, "hidden.token.text"),
    ]
    assert [answer.status_code for answer in answers] == [200, 401, 401]
    text = "".join(str(vars(record)) for record in caplog.records)
    text += desk.log.read_text("ascii") + json.dumps(writer.calls)
    text += "".join(answer.text for answer in answers[1:])
    for token in (good, bad):
        for part in token.split("."):
            assert part not in text
    for hidden in ("hidden.token", "lead-hidden", "finance_officer", "aiagenthub-chat"):
        assert hidden not in text
