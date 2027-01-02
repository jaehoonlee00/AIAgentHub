"""실패한 시험의 출력에 토큰, 비밀번호, 모델 키의 값이 남지 않는지 본다.

일부러 실패하는 시험을 다른 프로세스의 pytest로 돌리고 그 출력을 뒤진다. 종단 시험의 도우미는
evals/e2e/conftest.py의 것을 그대로 쓰고, docker compose를 부르는 스크립트만 가짜로 바꾼다.
로그인 토큰이나 비밀번호를 받는 도우미를 새로 만들면 CASES에 그것이 실패하는 경우를 더한다.
"""

import ast
import os
import re
import subprocess
import sys

import pytest
from aiagenthub_evals.contracts import ROOT
from aiagenthub_evals.secret import HIDDEN, Secret, bearer, dump_json, reveal

TOKEN = "eyJhbGciOiJFUzI1NiJ9.login-token-canary-5d1c0f7e2b.signature-canary-90ab12cd34"
MODEL_KEY = "model-key-canary-7ab3e91f42c6"
PASSWORD = "password-canary-c41d88e07f"
VALUES = {"토큰": TOKEN, "모델 키": MODEL_KEY, "비밀번호": PASSWORD}
# pytest는 긴 값의 가운데를 잘라 찍는다. 이 길이의 조각이 하나라도 있으면 찍힌 것이다.
PIECE = 12

# 받은 입력과 환경 변수를 남기지 않고 정해진 꼴로 끝나는 compose.sh
FAKE_COMPOSE = """#!/bin/sh
case "$FAKE_COMPOSE" in
  exit) echo "container is gone" >&2; exit 3 ;;
  hang) exec sleep 30 ;;
  empty) echo '{}' ;;
  binary) env; printf '\\377' ;;
esac
"""

CONFTEST = str(ROOT / "evals/e2e/conftest.py")
PRELUDE = f"""
import importlib.util
import os
import sys
from pathlib import Path

import httpx
import pytest
from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.approvals import ApprovalDesk
from aiagenthub_evals.console_tap import read_received
from aiagenthub_evals.keycloak import Keycloak, pieces_of, read_claims, with_claims_changed
from aiagenthub_evals.logs import find_secrets
from aiagenthub_evals.secret import Secret, bearer, dump_json

spec = importlib.util.spec_from_file_location("e2e_conftest", {CONFTEST!r})
e2e = sys.modules["e2e_conftest"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e2e)
e2e.ROOT = Path(__file__).parent
e2e.COMPOSE_TIMEOUT_SECONDS = 0.5

TOKEN, KEY, PASSWORD = (Secret(os.environ.pop(name)) for name in ("TOKEN", "KEY", "PASSWORD"))


def keycloak(answer=None):
    # 답이 정해진 로그인 서버. 주지 않으면 떠 있지 않다.
    made = Keycloak("http://127.0.0.1:9", PASSWORD, {{"fin-kim": PASSWORD}}, 8020)
    if answer is not None:
        reply = httpx.MockTransport(answer if callable(answer) else lambda request: answer)
        made._http = httpx.Client(base_url="http://keycloak", transport=reply)
    return made


def signing_in(form=None, token=None):
    # 로그인 화면까지는 맞게 답하고, 폼과 토큰의 답은 받은 것으로 갈음하는 서버.
    # 쿠키와 코드도 비밀이다.
    def answer(request):
        if request.url.path.endswith("/auth"):
            page = '<form id="kc-form-login" action="http://other.example/form?session_code=1">'
            cookie = {{"Set-Cookie": f"AUTH={{TOKEN.reveal()}};Version=1;Secure"}}
            signing_in.state = request.url.params["state"]
            return httpx.Response(200, text=page, headers=cookie)
        # 비밀번호는 화면이 적은 호스트로 나가지 않는다.
        assert request.url.host == "keycloak"
        if request.url.path == "/form":
            if form is not None:
                return form()
            back = f"http://localhost:8020/callback?code={{KEY.reveal()}}&state={{signing_in.state}}"
            return httpx.Response(302, headers={{"Location": back}})
        return token()

    return keycloak(answer)


def down():
    raise httpx.ConnectError(PASSWORD.reveal())


def stack(mode):
    made = object.__new__(e2e.Stack)
    made._shell = {{"PATH": os.environ["PATH"], "FAKE_COMPOSE": mode}}
    made._settings = {{"MODEL_API_KEY": KEY, "KEYCLOAK_PASSWORD": PASSWORD}}
    return made
"""

# 경우마다 시험의 본문과, 출력에 있어야 하는 글. 뜻한 자리에서 실패했는지를 그 글로 본다.
CASES = {
    "run_exits": (
        'stack("exit")._run("exec", stdin=dump_json({"token": TOKEN}))',
        ["def _call(", f"stdin = {HIDDEN}", "container is gone"],
    ),
    "run_times_out": (
        'stack("hang")._run("exec", stdin=dump_json({"token": TOKEN}))',
        ["def _call(", f"stdin = {HIDDEN}", "TimeoutExpired"],
    ),
    "run_gets_unreadable_output": (
        'stack("binary")._run("exec", stdin=dump_json({"token": TOKEN}))',
        ["def _call(", f"stdin = {HIDDEN}", "UnicodeDecodeError"],
    ),
    "run_cannot_start": (
        'monkeypatch.setattr(e2e, "ROOT", Path("/nonexistent"))\n    '
        'stack("exit")._run("exec", stdin=dump_json({"token": TOKEN}))',
        ["def _call(", f"stdin = {HIDDEN}", "FileNotFoundError"],
    ),
    "call_tool": (
        'stack("empty").call_tool(TOKEN, "get_budget_status", {})',
        ["def call_tool(", f"token = {HIDDEN}", "TypeError"],
    ),
    "send_arguments": (
        'stack("empty").send_arguments(TOKEN, "get_budget_status", "{}")',
        ["def send_arguments(", f"token = {HIDDEN}", "TypeError"],
    ),
    "token_with_a_newline": (
        'broken = Secret(TOKEN.reveal() + "\\n")\n    '
        'stack("empty").call_tool(broken, "get_budget_status", {})',
        ["def _call_headers(", f"token = {HIDDEN}", "ValueError"],
    ),
    # 감싸는 것을 잊은 글. 잘못 쓴 것을 막는 자리가 그 글을 찍으면 안 된다.
    "text_equals_secret": (
        'answer = {"access_token": TOKEN.reveal()}\n    assert answer["access_token"] == TOKEN',
        ["TypeError", "Secret끼리 견준다"],
    ),
    "secret_equals_text": (
        "text = PASSWORD.reveal()\n    assert PASSWORD == text",
        ["TypeError", "Secret끼리 견준다"],
    ),
    "text_inside_a_dict": (
        'assert {"key": KEY} == {"key": KEY.reveal()}',
        ["TypeError", "Secret끼리 견준다"],
    ),
    "setting_given_as_text": (
        'stack("exit")._configure("runtime", MODEL_API_KEY=KEY.reveal())',
        ["TypeError", "Secret끼리 견준다"],
    ),
    "bearer_of_text": ("bearer(TOKEN.reveal())", ["TypeError", "감싸지 않았다"]),
    # 답에서 꺼낸 토큰은 형이 Any라 감싸는 것을 잊어도 ty가 잡지 못한다.
    "call_tool_given_text": (
        'stack("empty").call_tool(TOKEN.reveal(), "get_budget_status", {})',
        ["TypeError", "감싸지 않았다"],
    ),
    "send_arguments_given_text": (
        'stack("empty").send_arguments(TOKEN.reveal(), "get_budget_status", "{}")',
        ["TypeError", "감싸지 않았다"],
    ),
    # 로그인. 비밀번호는 폼에, 쿠키와 코드는 사이의 답에, 토큰은 마지막 답에 있다.
    "login_server_is_down": (
        'keycloak().login("fin-kim")',
        ["def _browse(", "ConnectError"],
    ),
    "login_screen_has_no_form": (
        'keycloak(httpx.Response(200, text=TOKEN.reveal())).login("fin-kim")',
        ["def _code(", f"password = {HIDDEN}", f"verifier = {HIDDEN}", "폼이 없다"],
    ),
    "login_form_is_not_answered": (
        'signing_in(form=down).login("fin-kim")',
        [
            "def _browse(",
            f"'password': {HIDDEN}",
            f"cookies = {{'AUTH': {HIDDEN}}}",
            f"address = {HIDDEN}",
            "ConnectError",
        ],
    ),
    "login_is_refused": (
        "page = httpx.Response(200, text=PASSWORD.reveal())\n    "
        'signing_in(form=lambda: page).login("fin-kim")',
        ["def _browse(", f"'password': {HIDDEN}", "302로 답하지 않았다: HTTP 200"],
    ),
    "login_returns_to_another_address": (
        'there = {"Location": f"http://localhost:9/callback?code={KEY.reveal()}"}\n    '
        "moved = httpx.Response(302, headers=there)\n    "
        'signing_in(form=lambda: moved).login("fin-kim")',
        ["def _code(", f"password = {HIDDEN}", "코드가 오지 않았다"],
    ),
    "code_is_refused": (
        'answer = httpx.Response(400, json={"error": KEY.reveal()})\n    '
        'signing_in(token=lambda: answer).login("fin-kim")',
        ["def _send(", f"'code': {HIDDEN}", "HTTP 400"],
    ),
    "login_answer_is_not_json": (
        "answer = httpx.Response(200, text=TOKEN.reveal())\n    "
        'signing_in(token=lambda: answer).login("fin-kim")',
        ["def _send(", "JSONDecodeError"],
    ),
    "login_answer_has_no_token": (
        'answer = httpx.Response(200, json={"id_token": TOKEN.reveal()})\n    '
        'signing_in(token=lambda: answer).login("fin-kim")',
        ["def _token(", "KeyError"],
    ),
    # 관리자의 로그인은 비밀번호 방식이다.
    "admin_login_is_refused": (
        'answer = httpx.Response(401, json={"error": PASSWORD.reveal()})\n    '
        "keycloak(answer).foreign_token()",
        ["def _send(", f"'password': {HIDDEN}", "HTTP 401"],
    ),
    "managing_is_refused": (
        "made = keycloak(httpx.Response(403))\n    made.foreign_token = lambda: TOKEN\n    "
        'made.change("fin-kim", roles=())',
        ["def _send(", f"token = {HIDDEN}", "HTTP 403"],
    ),
    "client_secrets_answer_is_broken": (
        'made = keycloak(httpx.Response(200, json=[{"secret": PASSWORD.reveal()}]))\n    '
        "made.foreign_token = lambda: TOKEN\n    made.client_secrets()",
        ["def client_secrets(", "KeyError"],
    ),
    # 중계가 적어 둔 것에는 로그인 토큰이 그대로 있다.
    "received_is_not_json": (
        "read_received(Secret(TOKEN.reveal() + PASSWORD.reveal()))",
        ["def read_received(", f"text = {HIDDEN}", "읽을 수 없다"],
    ),
    "received_is_not_expected": (
        'line = {"to": "api", "method": "GET", "path": "/", "query": "", "headers": []}\n    '
        'line |= {"authorization": TOKEN.reveal(), "secrets": {"code": KEY.reveal()}}\n    '
        "read_received(dump_json([line]))",
        ["def read_received(", f"text = {HIDDEN}", "읽을 수 없다"],
    ),
    "ending_logins_is_refused": (
        "made = keycloak(httpx.Response(403))\n    made.foreign_token = lambda: TOKEN\n    "
        'made.end_logins("fin-kim")',
        ["def _send(", f"token = {HIDDEN}", "HTTP 403"],
    ),
    "pieces_of_text": ("pieces_of([TOKEN.reveal()])", ["AttributeError"]),
    "claims_of_a_broken_token": ("read_claims(TOKEN)", [f"token = {HIDDEN}", "JWT가 아니다"]),
    "changing_a_broken_token": (
        'with_claims_changed(TOKEN, sub="x")',
        [f"token = {HIDDEN}", "JWT가 아니다"],
    ),
    "api_is_down_after_login": (
        'ApiClient("http://127.0.0.1:9", "fin-kim", lambda user: TOKEN).start("질문")',
        ["ConnectError"],
    ),
    "desk_is_down_after_login": (
        'ApprovalDesk("http://127.0.0.1:9", lambda user: TOKEN).list("lead-park")',
        ["ConnectError"],
    ),
    "desk_command_fails": (
        'monkeypatch.setattr("sys.executable", "/nonexistent")\n    '
        'ApprovalDesk("http://127.0.0.1:9", lambda user: TOKEN).command("lead-park", "list")',
        ["FileNotFoundError"],
    ),
    "json_of_bytes": (
        'dump_json({"password": PASSWORD.reveal().encode()})',
        ["TypeError", "JSON으로 적을 수 없다: bytes"],
    ),
    "desk_is_down": (
        'desk = ApprovalDesk("http://127.0.0.1:9")\n    '
        'desk.call("GET", "/", headers={"Authorization": bearer(TOKEN)})',
        ["ConnectError"],
    ),
    "secrets_are_found": (
        'found = find_secrets({"토큰": TOKEN, "키": KEY}, {"로그": KEY, "답": TOKEN})\n    '
        "assert found == []",
        ["키: 로그", "토큰: 답"],
    ),
    "nothing_to_search": (
        'find_secrets({"비밀번호": PASSWORD}, {"로그": TOKEN, "빈 로그": ""})',
        ["비어 있는 출처가 있다: 빈 로그"],
    ),
    # 뒤지는 로그는 보통 글이고, 비밀이 섞여 있을 수 있다.
    "nothing_to_search_in_text": (
        'find_secrets({"비밀번호": PASSWORD}, {"로그": TOKEN.reveal(), "빈 로그": ""})',
        ["비어 있는 출처가 있다: 빈 로그"],
    ),
    "short_secret": (
        'find_secrets({"비밀번호": PASSWORD, "짧은 것": "k1"}, {"로그": KEY.reveal()})',
        ["너무 짧아"],
    ),
    "keys_differ": (
        "assert [bearer(KEY), bearer(TOKEN)] == [bearer(PASSWORD)]",
        ["AssertionError", HIDDEN],
    ),
}


@pytest.fixture(scope="module", params=[[], ["-vv"]], ids=["기본", "자세히"])
def output(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> str:
    """모든 경우를 한 번에 돌린 출력. CI에서처럼 돌린다(견준 값을 줄이지 않는다)."""
    directory = tmp_path_factory.mktemp("failing")
    script = directory / "infra/tools/compose.sh"
    script.parent.mkdir(parents=True)
    script.write_text(FAKE_COMPOSE, encoding="utf-8")
    script.chmod(0o755)
    tests = "".join(
        f"\n\ndef test_{name}(monkeypatch):\n    {body}\n" for name, (body, _) in CASES.items()
    )
    (directory / "test_failing.py").write_text(PRELUDE + tests, encoding="utf-8")
    (directory / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *request.param, "."],
        cwd=directory,
        env=os.environ | {"CI": "true", "TOKEN": TOKEN, "KEY": MODEL_KEY, "PASSWORD": PASSWORD},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert f"{len(CASES)} failed in" in done.stdout, "모든 경우가 실패해야 한다"
    return done.stdout + done.stderr


def printed(output: str) -> list[str]:
    """출력에 조각이라도 찍힌 비밀의 이름."""
    return [
        name
        for name, value in VALUES.items()
        if any(value[at : at + PIECE] in output for at in range(len(value) - PIECE + 1))
    ]


@pytest.mark.parametrize("case", CASES)
def test_failure_output_has_no_secret(output: str, case: str) -> None:
    parts = re.split(r"^_{3,} test_(\w+) _{3,}$", output, flags=re.M)
    section = dict(zip(parts[1::2], parts[2::2], strict=True))[case]
    missing = [text for text in CASES[case][1] if text not in section]
    leaked = printed(section)
    # 찍힌 값을 이 시험이 다시 찍지 않게 이름만 견준다.
    assert (missing, leaked) == ([], [])


def test_whole_output_has_no_secret(output: str) -> None:
    """경우마다의 자리 밖(끝의 요약, 표준 오류)에도 없다."""
    leaked = printed(output)
    assert leaked == []


def test_secret_shows_its_value_only_when_asked() -> None:
    secret = Secret(PASSWORD)
    assert {repr(secret), str(secret), repr([secret])} == {HIDDEN, f"[{HIDDEN}]"}
    with pytest.raises(TypeError):
        f"Bearer {secret}"  # noqa: B018
    assert reveal(secret) == secret.reveal() == reveal(PASSWORD) == PASSWORD
    assert secret == Secret(PASSWORD) and secret != Secret(TOKEN)
    assert len({secret, Secret(PASSWORD)}) == 1
    # 글과 견주면 늘 다르다고 답하지 않고 실패한다.
    with pytest.raises(TypeError):
        _ = secret != PASSWORD


def test_secrets_are_sent_as_they_are() -> None:
    assert bearer(Secret(TOKEN)) == Secret(f"Bearer {TOKEN}")
    assert dump_json({"headers": [["Authorization", Secret("x")]]}) == Secret(
        '{"headers": [["Authorization", "x"]]}'
    )
    with pytest.raises(TypeError, match="object"):
        dump_json({"x": object()})
    for broken in ("", "a b", "a\n", "토큰"):
        with pytest.raises(ValueError, match="헤더"):
            bearer(Secret(broken))


# 단언 안에서 바로 부르면 실패할 때 인자나 돌려준 값이 찍히는 것
NOT_IN_ASSERT = {"find_secrets", "reveal"}


def called_in_asserts(source: str) -> list[int]:
    """단언 안에서 NOT_IN_ASSERT를 부른 줄."""
    return sorted(
        call.lineno
        for statement in ast.walk(ast.parse(source))
        if isinstance(statement, ast.Assert)
        for call in ast.walk(statement)
        if isinstance(call, ast.Call)
        and getattr(call.func, "attr", getattr(call.func, "id", None)) in NOT_IN_ASSERT
    )


def test_end_to_end_tests_do_not_assert_on_secrets_directly() -> None:
    assert called_in_asserts("assert logs.find_secrets(a, b) == []\nassert not f(x.reveal())") == [
        1,
        2,
    ]
    files = sorted((ROOT / "evals/e2e").rglob("*.py"))
    found = {str(file.relative_to(ROOT)): called_in_asserts(file.read_text()) for file in files}
    assert len(found) > 40
    assert {file: lines for file, lines in found.items() if lines} == {}
