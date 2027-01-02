"""실패한 브라우저 시험이 화면의 그림을 남기고, 출력과 그림에 비밀을 남기지 않는지 본다.

일부러 실패하는 시험을 다른 프로세스의 pytest로 돌리고 그 출력과 남긴 그림을 뒤진다. 픽스처와
보고서의 훅은 evals/e2e/conftest.py의 것 그대로이고, 콘솔과 Keycloak만 작은 가짜 서버로 바꾼다.
구성(compose)은 쓰지 않는다. 브라우저를 쓰지 않는 도우미는 evals/tests/test_secret.py가 본다.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from aiagenthub_evals.contracts import ROOT

pytestmark = pytest.mark.stage2_only

PASSWORD = "password-canary-c41d88e07f"
COOKIE = "cookie-canary-5d1c0f7e2b9a"
CODE = "code-canary-7ab3e91f42c6"
STATE = "state-canary-90ab12cd34ef"
PAGE_KEY = "page-key-canary-31c9d2e8f0"
VALUES = {"비밀번호": PASSWORD, "쿠키": COOKIE, "코드": CODE, "state": STATE, "확인값": PAGE_KEY}
# 잘려서 일부만 찍힌 것도 찍힌 것이다.
PIECE = 12

HOOKS = ROOT / "evals/e2e/conftest.py"
CONFTEST = f"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest
from aiagenthub_evals import browser as helper
from aiagenthub_evals.secret import Secret
from aiagenthub_evals.serving import running
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route

spec = importlib.util.spec_from_file_location("e2e_conftest", {str(HOOKS)!r})
e2e = sys.modules["e2e_conftest"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e2e)
e2e.FAILURE_LOGS = Path(__file__).parent / "pictures"
helper.TIMEOUT_MS = 700

browser, people = e2e.browser, e2e.people
pytest_runtest_makereport = e2e.pytest_runtest_makereport

PASSWORD, COOKIE, CODE, STATE, PAGE_KEY = (
    Secret(os.environ.pop(name)) for name in ("PASSWORD", "COOKIE", "CODE", "STATE", "PAGE_KEY")
)
FORM = '''<form method="post"><input id="username" name="username">
<input id="password" name="password" type="password"><button id="kc-login">로그인</button></form>'''
SCREEN = '''<header><span class="person"><bdi>fin-kim</bdi></span></header><main>첫 화면</main>
<script>fetch("/me", {{headers: {{"X-Console": "%s"}}}})</script>'''


async def home(request):
    if "console_session" in request.cookies:
        return HTMLResponse(SCREEN % PAGE_KEY.reveal())
    return RedirectResponse(f"/login?state={{STATE.reveal()}}&session_code={{CODE.reveal()}}")


async def login(request):
    if request.method == "GET":
        return HTMLResponse(FORM)
    answer = RedirectResponse(
        f"/callback?code={{CODE.reveal()}}&state={{STATE.reveal()}}", status_code=303
    )
    return answer


async def callback(request):
    answer = RedirectResponse("/")
    answer.set_cookie("console_session", COOKIE.reveal(), httponly=True)
    return answer


async def leak(request):
    return HTMLResponse(f"<p>{{COOKIE.reveal()}}</p>")


class Keycloak:
    def password(self, user):
        return PASSWORD

    def passwords(self):
        return [PASSWORD]


@pytest.fixture
def stack():
    routes = [Route("/", home), Route("/login", login, methods=["GET", "POST"])]
    routes += [Route("/callback", callback), Route("/leak", leak)]
    routes += [Route("/me", lambda request: JSONResponse({{"user": "fin-kim"}}))]
    made = type("Stack", (), {{"keycloak": Keycloak(), "forget_sessions": lambda self: None}})()
    with running(Starlette(routes=routes)) as url:
        made.console_url = url
        yield made
"""

# 경우마다 시험의 본문, 출력에 있어야 하는 글, 남는 그림의 수
CASES = {
    "login_fails": (
        'people.open("lead-park")',
        ["로그인하지 못했다: TimeoutError"],
        1,
    ),
    "nothing_on_the_screen": (
        'people.open("fin-kim").page.get_by_text("없는 글").wait_for()',
        ["TimeoutError", "없는 글"],
        1,
    ),
    # Chromium의 오류 화면에는 연 주소가 질의까지 들어 있다.
    "address_with_a_code": (
        'window = people.open("fin-kim")\n    '
        'window.page.goto("http://127.0.0.1:9/callback?code=" + CODE.reveal())',
        ["ERR_", "127.0.0.1:9/callback", "화면에 비밀이 있어 남기지 않았다"],
        0,
    ),
    "value_typed_into_the_page": (
        'window = people.open("fin-kim")\n    '
        'window.page.locator("#password").fill(PASSWORD.reveal())',
        ["TimeoutError", "#password"],
        1,
    ),
    "console_called_and_gone": (
        'window = people.open("fin-kim")\n    '
        'window.origin = "http://127.0.0.1:9"\n    window.call("GET", "/me")',
        ["콘솔이 GET /me에 답하지 않았다"],
        1,
    ),
    "secret_on_the_screen": (
        'window = people.open("fin-kim")\n    window.go("/leak")\n    assert window.text() == ""',
        ["AssertionError", "화면에 비밀이 있어 남기지 않았다"],
        0,
    ),
    "two_people": (
        'people.open("fin-kim"), people.open("fin-kim")\n    '
        "print(COOKIE.reveal(), PAGE_KEY.reveal())\n    assert 1 == 2",
        ["assert 1 == 2", "Captured stdout"],
        2,
    ),
}


@pytest.fixture(scope="module")
def failed(tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path]:
    """모든 경우를 한 번에 돌린 출력과 그림의 자리."""
    directory = tmp_path_factory.mktemp("failing")
    (directory / "conftest.py").write_text(CONFTEST, encoding="utf-8")
    tests = "from conftest import CODE, COOKIE, PAGE_KEY, PASSWORD\n" + "".join(
        f"\n\ndef test_{name}(people):\n    {body}\n" for name, (body, _, _) in CASES.items()
    )
    (directory / "test_failing.py").write_text(tests, encoding="utf-8")
    (directory / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    secrets = {"PASSWORD": PASSWORD, "COOKIE": COOKIE, "CODE": CODE, "STATE": STATE}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-vv", "."],
        cwd=directory,
        env=os.environ | {"CI": "true", "PAGE_KEY": PAGE_KEY} | secrets,
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = done.stdout + done.stderr
    counted = f"{len(CASES)} failed in" in output
    leaked = printed(output)
    assert leaked == []
    assert counted, f"모든 경우가 실패해야 한다\n{output[-3000:]}"
    return output, directory / "pictures"


def printed(output: str) -> list[str]:
    """출력에 조각이라도 찍힌 비밀의 이름."""
    return [
        name
        for name, value in VALUES.items()
        if any(value[at : at + PIECE] in output for at in range(len(value) - PIECE + 1))
    ]


@pytest.mark.parametrize("case", CASES)
def test_a_failure_shows_the_screen_and_no_secret(failed: tuple[str, Path], case: str) -> None:
    output, pictures = failed
    _, expected, count = CASES[case]
    parts = re.split(r"^_{3,} test_(\w+) _{3,}$", output, flags=re.M)
    section = dict(zip(parts[1::2], parts[2::2], strict=True))[case]
    assert [text for text in expected if text not in section] == []
    files = sorted(pictures.glob(f"test_{case}-*.png"))
    told = [line for line in section.splitlines() if ".png" in line]
    assert len(files) == count, told
    assert all(file.read_bytes().startswith(b"\x89PNG") for file in files)
    # 그림의 이름이 출력에 있어야 찾을 수 있다.
    assert all(file.name in section for file in files)
