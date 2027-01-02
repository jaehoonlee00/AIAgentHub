"""DB 없이 확인하는 것: 토큰, 설정, 로그, 하네스에서 불러오는 이름."""

import ast
import asyncio
import json
import logging
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import cast
from uuid import uuid4

import jwt
import pytest
from aiagenthub_api import logs
from aiagenthub_api.app import session_title, submitted_requests
from aiagenthub_api.config import ConfigError, Oidc, load
from aiagenthub_api.identity import Caller
from aiagenthub_api.runner import Runner
from aiagenthub_api.store import Run, Store
from aiagenthub_api.tokens import TokenSigner
from aiagenthub_harness import HarnessEvent, RunRequest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "services/api/src/aiagenthub_api"
CONTRACT_NAMES = {"Harness", "HarnessError", "HarnessEvent", "RunRequest", "open_harness"}


def pem(key: ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())


def test_token_matches_the_contract() -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    session_id, run_id = str(uuid4()), str(uuid4())
    token = TokenSigner(pem(key), "k9").sign(
        subject="finance-01", agent_id="expense-agent", session_id=session_id, run_id=run_id
    )

    assert jwt.get_unverified_header(token) == {"alg": "ES256", "kid": "k9", "typ": "JWT"}
    claims = jwt.decode(token, key.public_key(), algorithms=["ES256"], audience="mcp-gateway")
    schema = json.loads((ROOT / "contracts/gateway/token.schema.json").read_text("utf-8"))
    checker = Draft202012Validator.FORMAT_CHECKER
    Draft202012Validator(schema, format_checker=checker).validate(claims)
    assert (claims["sub"], claims["act"]["sub"]) == ("finance-01", "expense-agent")
    assert (claims["sid"], claims["run_id"]) == (session_id, run_id)
    # header 방식의 토큰은 M1과 같은 꼴이다. 역할과 부서의 클레임이 없다.
    assert list(claims) == ["iss", "aud", "sub", "act", "sid", "run_id", "iat", "exp"]
    assert claims["exp"] - claims["iat"] == 300
    assert abs(claims["iat"] - time.time()) < 5


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    path = tmp_path / "key.pem"
    path.write_bytes(pem(ec.generate_private_key(ec.SECP256R1())))
    return {
        "DATABASE_URL": "postgresql://u:pw@h/d",
        "TOOL_TOKEN_PRIVATE_KEY_FILE": str(path),
        "IDENTITY_MODE": "header",
    }


OIDC = {
    "IDENTITY_MODE": "oidc",
    "OIDC_ISSUER": "http://127.0.0.1:18080/realms/aiagenthub",
    "OIDC_JWKS_URL": "http://keycloak:8080/realms/aiagenthub/protocol/openid-connect/certs",
}


@pytest.mark.parametrize("mode", [None, "", "HEADER", "Oidc", " header", "header,oidc", "none"])
def test_identity_mode_has_no_default(env: dict[str, str], mode: str | None) -> None:
    changed = {k: v for k, v in env.items() if k != "IDENTITY_MODE"}
    if mode is not None:
        changed["IDENTITY_MODE"] = mode
    with pytest.raises(ConfigError) as error:
        load(changed)
    assert error.value.variables == ["IDENTITY_MODE"]


def test_oidc_needs_both_addresses(env: dict[str, str]) -> None:
    settings = load({**env, **OIDC})
    assert settings.oidc == Oidc(OIDC["OIDC_ISSUER"], OIDC["OIDC_JWKS_URL"])
    for name in ("OIDC_ISSUER", "OIDC_JWKS_URL"):
        for value in ("", "keycloak:8080", "ftp://keycloak/", "http://", "http://h:99999/"):
            with pytest.raises(ConfigError) as error:
                load({**env, **OIDC, name: value})
            assert error.value.variables == [name]


def test_the_issuer_does_not_end_with_a_slash(env: dict[str, str]) -> None:
    """그대로 뜨면 모든 토큰이 거부된다. 키의 주소는 견주는 값이 아니라 해당하지 않는다."""
    for value in (OIDC["OIDC_ISSUER"] + "/", "http://keycloak/"):
        with pytest.raises(ConfigError) as error:
            load({**env, **OIDC, "OIDC_ISSUER": value})
        assert error.value.variables == ["OIDC_ISSUER"]
    settings = load({**env, **OIDC, "OIDC_JWKS_URL": "http://keycloak/certs/"})
    assert settings.oidc is not None and settings.oidc.jwks_url == "http://keycloak/certs/"


def test_header_mode_does_not_read_the_oidc_variables(env: dict[str, str]) -> None:
    assert load({**env, "OIDC_ISSUER": "틀린 값"}).oidc is None


def test_defaults_and_hidden_secret(env: dict[str, str]) -> None:
    settings = load(env)
    assert settings.default_agent_id == "expense-agent"
    assert "pw" not in repr(settings)


def test_every_missing_variable_is_named() -> None:
    with pytest.raises(ConfigError) as error:
        load({})
    assert error.value.variables == [
        "DATABASE_URL",
        "TOOL_TOKEN_PRIVATE_KEY_FILE",
        "IDENTITY_MODE",
    ]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DEFAULT_AGENT_ID", "Bad Agent"),
        ("DATABASE_URL", "secret value"),
        ("DATABASE_URL", "postgresql://h/\udcff"),
        ("KEY", "rsa"),
    ],
)
def test_wrong_value_is_named_but_not_shown(
    env: dict[str, str], tmp_path: Path, name: str, value: str
) -> None:
    if name == "KEY":
        name, value = "TOOL_TOKEN_PRIVATE_KEY_FILE", str(tmp_path / "rsa.pem")
        Path(value).write_bytes(pem(rsa.generate_private_key(65537, 2048)))
    with pytest.raises(ConfigError) as error:
        load({**env, name: value})
    assert str(error.value) == name


def test_command_names_missing_variables_and_fails() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "aiagenthub_api"], env={}, capture_output=True, text=True
    )
    assert result.returncode == 1
    lines = [json.loads(line) for line in result.stdout.splitlines()]
    assert [(line["event"], line["level"], line["variable"]) for line in lines] == [
        ("config.invalid", "error", "DATABASE_URL"),
        ("config.invalid", "error", "TOOL_TOKEN_PRIVATE_KEY_FILE"),
        ("config.invalid", "error", "IDENTITY_MODE"),
    ]
    assert result.stderr == ""


def record(name: str, message: str, *args: object, **extra: object) -> dict[str, str]:
    logger = logging.getLogger(name)
    try:
        raise ValueError("SECRET")
    except ValueError:
        made = logger.makeRecord(
            name, logging.ERROR, __file__, 7, message, args, sys.exc_info(), extra=extra
        )
    return json.loads(logs.JsonFormatter().format(made))


def test_own_log_keeps_fields_and_drops_exception_text() -> None:
    line = record("aiagenthub_harness.model", "model.failed", run_id="r1", status_code=401)
    assert line.pop("time").endswith("Z")
    assert line.pop("error_at").startswith("tests/test_units.py:")
    assert line == {
        "level": "error",
        "service": "runtime",
        "event": "model.failed",
        "run_id": "r1",
        "status_code": 401,
        "error_type": "ValueError",
    }


def test_library_log_drops_its_text() -> None:
    line = record("psycopg.pool", "error: %s SECRET", "SECRET")
    assert (line["event"], line["logger"]) == ("library.log", "psycopg.pool")
    assert line["at"] == "tests/test_units.py:7"
    assert "SECRET" not in json.dumps(line)


def test_exception_as_message_leaves_only_its_type() -> None:
    logger = logging.getLogger("aiagenthub_harness")
    made = logger.makeRecord(logger.name, logging.ERROR, __file__, 7, KeyError("SECRET"), (), None)
    assert json.loads(logs.JsonFormatter().format(made))["event"] == "KeyError"


@pytest.mark.parametrize("redirect", ["", ">/dev/full"])
def test_unwritable_line_does_not_print_the_exception(redirect: str) -> None:
    code = """
import logging
from aiagenthub_api import logs
logs.setup()
try:
    raise RuntimeError("SECRET")
except RuntimeError:
    logging.getLogger("aiagenthub_harness").exception("x", extra={"tool": "a\\ud800"})
"""
    result = subprocess.run(
        ["sh", "-c", f'"$0" -c "$1" {redirect}', sys.executable, code],
        capture_output=True,
        text=True,
    )
    assert "SECRET" not in result.stdout + result.stderr
    if not redirect:
        assert json.loads(result.stdout)["tool"] == "a\ud800"


async def test_stopping_while_the_end_is_being_recorded_keeps_the_record() -> None:
    recorded = []

    class SlowStore:
        async def finish(self, run: Run, status: str, error_code: str | None) -> None:
            finishing.set()
            await asyncio.sleep(0.05)
            recorded.append(status)

    class EmptyHarness:
        def has_agent(self, agent_id: str) -> bool:
            return True

        async def run(self, request: RunRequest) -> AsyncIterator[HarnessEvent]:
            for event in ():
                yield event

    finishing = asyncio.Event()
    signer = TokenSigner(pem(ec.generate_private_key(ec.SECP256R1())), "k1")
    runner = Runner(EmptyHarness(), cast(Store, SlowStore()), signer)
    run_id = uuid4()
    runner.start(Run(uuid4(), run_id, run_id, "질문", "expense-agent", "finance-01"), Caller("a"))
    await finishing.wait()
    await runner.stop()
    assert recorded == ["completed"]


def test_only_contract_names_are_imported_from_the_harness() -> None:
    found = set()
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                assert not any(a.name.startswith("aiagenthub_harness") for a in node.names), path
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "aiagenthub_harness"
            ):
                assert node.module == "aiagenthub_harness", path
                found |= {alias.name for alias in node.names}
    assert found and found <= CONTRACT_NAMES


def completed(result: object, **data: str) -> dict[str, object]:
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    call = {"call_id": str(uuid4()), "tool": "request_budget_transfer", "status": "ok"}
    return {"run_id": uuid4(), "data": {**call, "result": text, **data}}


def test_submitted_requests_are_read_from_tool_results() -> None:
    first = completed({"request_id": "TRQ-000001", "status": "pending", "message": "접수됐다"})
    again = completed({"request_id": "TRQ-000001", "status": "approved"})
    second = completed({"status": "pending", "request_id": "TRQ-000002"}, tool="other_intake")
    assert submitted_requests([first, again, second]) == [
        {
            "request_id": "TRQ-000001",
            "status_at_submission": "pending",
            "tool": "request_budget_transfer",
            "run_id": str(first["run_id"]),
            "call_id": cast(dict[str, str], first["data"])["call_id"],
        },
        {
            "request_id": "TRQ-000002",
            "status_at_submission": "pending",
            "tool": "other_intake",
            "run_id": str(second["run_id"]),
            "call_id": cast(dict[str, str], second["data"])["call_id"],
        },
    ]


@pytest.mark.parametrize(
    "result",
    [
        "get_budget_status: 영업1팀",
        "",
        "[1, 2]",
        '"TRQ-000001"',
        "null",
        {"status": "pending"},
        {"request_id": "TRQ-000001"},
        {"request_id": 1, "status": "pending"},
        {"request_id": "TRQ-000001", "status": None},
        {"request_id": "", "status": "pending"},
        {"request_id": "T" * 65, "status": "pending"},
        {"request_id": "TRQ-000001", "status": "p" * 33},
        # 맨 위에 있어야 한다. 조회 도구가 돌려준 목록 안의 신청은 접수가 아니다.
        {"requests": [{"request_id": "TRQ-000001", "status": "pending"}]},
        '{"request_id": "TRQ-000001", "status": "pending"} 뒤의 글',
        '{"request_id": "TRQ-000001", "status": "pending", "n": ' + "9" * 5000 + "}",
        "[" * 100_000,
    ],
    ids=lambda value: str(value)[:40],
)
def test_other_tool_results_are_not_submitted_requests(result: object) -> None:
    assert submitted_requests([completed(result)]) == []


@pytest.mark.parametrize(
    "data",
    [
        {"call_id": "c", "tool": "t", "status": "ok"},
        {"call_id": "c", "tool": "t", "status": "ok", "result": None},
        {"call_id": "c", "tool": "t", "status": "ok", "result": {"request_id": "T"}},
        {"tool": "t", "status": "ok", "result": '{"request_id": "T", "status": "pending"}'},
        {"call_id": "c", "status": "ok", "result": '{"request_id": "T", "status": "pending"}'},
    ],
)
def test_a_malformed_event_does_not_break_the_session_view(data: dict[str, object]) -> None:
    good = completed({"request_id": "TRQ-000001", "status": "pending"})
    found = submitted_requests([{"run_id": uuid4(), "data": data}, good])
    assert [item["request_id"] for item in found] == ["TRQ-000001"]


@pytest.mark.parametrize(
    ("message", "title"),
    [
        ("예산이 왜 초과됐어?", "예산이 왜 초과됐어?"),
        ("  앞뒤\r\n\t 줄바꿈\u2028과\u3000\xa0빈칸 \n", "앞뒤 줄바꿈 과 빈칸"),
        ("제어\x00\x07\x1b[31m\x7f\x85\x9f문자", "제어 [31m 문자"),
        (" \n\x07\u2029", ""),
        ("가" * 81, "가" * 80),
        # 코드 포인트로 센다.
        ("😀" * 81, "😀" * 80),
        # 자르기 전에 빈칸을 줄이고, 자른 자리에 남은 빈칸은 뗀다.
        ("\n" * 200 + "가" * 79 + "   나", "가" * 79),
        ("<b>굵게</b>", "<b>굵게</b>"),
    ],
)
def test_title_comes_from_the_first_question(message: str, title: str) -> None:
    assert session_title(message) == title
