"""단계 2의 구성을 진짜 Keycloak과 OpenBao로 띄워 본다. Docker가 필요하다.

구성의 글만 보는 것은 test_compose.py의 stage2가 본다. 여기서는 로그인한 사람의 토큰으로 신청하고
승인하고, 금고가 비밀번호를 바꾸는 동안 이어지는지, 남의 것을 읽지 못하는지를 본다. 모델은 가짜다.

개발용으로 띄워 둔 것을 건드리지 않게 프로젝트 이름과 비밀 디렉터리를 따로 쓴다.
"""

import base64
import html
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
import pytest
from aiagenthub_evals import scenarios_m3
from aiagenthub_evals.scenarios_m3 import APPROVER, QUESTIONS, RECEIVING_OWNER, T1
from aiagenthub_evals.secret import Secret, bearer, dump_json, reveal

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "infra/tools"
REQUESTER = "fin-kim"
# 원장의 두 서비스와 금고에서 읽을 수 있는 것
VAULT_ROLES = {
    "expense-ledger": ["ledger-reader", "ledger-intake"],
    "expense-ledger-writer": ["ledger-writer"],
}
DB_ROLES = {
    "ledger_reader": "LEDGER_READER_DB_PASSWORD",
    "ledger_intake": "LEDGER_INTAKE_DB_PASSWORD",
    "ledger_writer": "LEDGER_WRITER_DB_PASSWORD",
    "ledger_rotator": "LEDGER_ROTATOR_DB_PASSWORD",
}


def http(
    method: str,
    url: str,
    headers: dict[str, str | Secret] | None = None,
    body: bytes | Secret | None = None,
) -> tuple[int, Any]:
    """상태와 JSON 본문. 셸의 프록시 설정을 쓰지 않는다. 비밀은 Secret으로 받아 보낼 때만 꺼낸다."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, method=method)
    for name, value in (headers or {}).items():
        request.add_header(name, reveal(value))
    request.data = body.reveal().encode() if isinstance(body, Secret) else body
    try:
        with opener.open(request, timeout=60) as response:
            status, text = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    if text.startswith(b"event:") or text.startswith(b"id:"):
        return status, None
    return status, json.loads(text or b"null")


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


class Stack:
    def __init__(self, local: Path) -> None:
        self.name = f"aiagenthub-test-{secrets.token_hex(4)}"
        self.local = local
        self.make_secrets()
        self.env = {k: v for k, v in os.environ.items() if k not in self.secrets}
        # 토큰의 발급자에 포트가 들어가므로 Keycloak의 것은 먼저 정한다.
        self.keycloak = f"http://127.0.0.1:{free_port()}"
        self.env |= {
            # 스크립트마다 -p를 주지 않아도 이 프로젝트를 본다.
            "COMPOSE_PROJECT_NAME": self.name,
            "LOCAL_DIR": str(local),
            "ENV_FILE": "",
            "MODEL_BASE_URL": "http://fake-model:9201/v1",
            "MODEL_NAME": "fake",
            "MODEL_API_KEY": "model-key-for-test",
            "KEYCLOAK_PORT": self.keycloak.rsplit(":", 1)[1],
            # 콘솔을 여는 포트이고 로그인한 뒤 돌아올 주소의 포트다. 기본값이 아닌 것을 준다.
            "CONSOLE_PORT": str(free_port()),
        }
        self.env |= dict.fromkeys(("POSTGRES_PORT", "API_PORT", "APPROVALS_PORT"), "0")

    @property
    def secrets(self) -> dict[str, str]:
        lines = (self.local / "secrets.env").read_text(encoding="utf-8").splitlines()
        return dict(line.split("=", 1) for line in lines if not line.startswith("#"))

    def make_secrets(self) -> None:
        command = [sys.executable, TOOLS / "make_secrets.py", "--stage2", self.local]
        subprocess.run(command, check=True, capture_output=True)

    def call(
        self, *command: str, text: str | Secret | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            command,
            cwd=ROOT,
            env=self.env,
            input=reveal(text or ""),
            capture_output=True,
            text=True,
        )

    def tool(self, name: str, *args: str) -> str:
        result = self.call(str(TOOLS / name), *args)
        # up.sh는 까닭을 적은 뒤에 서비스의 로그를 이어 낸다. 까닭이 잘리지 않게 앞을 함께 보인다.
        reason = result.stderr.split("띄우지 못했다")[0]
        assert result.returncode == 0, f"{reason[-1500:]}\n…\n{result.stderr[-3000:]}"
        return result.stdout

    def compose(
        self, *args: str, text: str | Secret | None = None
    ) -> subprocess.CompletedProcess[str]:
        return self.call(str(TOOLS / "stage2.sh"), *args, text=text)

    def run(self, *args: str, text: str | Secret | None = None) -> str:
        result = self.compose(*args, text=text)
        assert result.returncode == 0, result.stderr[-3000:]
        return result.stdout

    def up(self) -> None:
        self.tool("up.sh", "--stage2", "-f", "evals/demo/fake-model.yaml")

    def url(self, service: str, port: int) -> str:
        return f"http://{self.run('port', service, str(port)).strip()}"

    def vault(self, *command: str) -> Any:
        """루트 토큰으로 금고를 읽는다. 금고의 컨테이너 안에서 한다."""
        script = (
            "BAO_TOKEN=$(cat /run/secrets/vault-root-token) BAO_ADDR=http://127.0.0.1:8200"
            ' exec bao "$@"'
        )
        return json.loads(
            self.run("exec", "-T", "openbao", "sh", "-c", script, "sh", *command) or "null"
        )

    def token(self, client: str, user: str) -> str:
        """infra/tools/login.py로 받은 로그인 토큰의 파일. 5분만 살아 쓸 때마다 새로 받는다."""
        file = self.local / f"{user}.{client}"
        command = [sys.executable, str(TOOLS / "login.py"), client, user, str(file)]
        options = ["--url", self.keycloak, "--local-dir", str(self.local)]
        result = self.call(*command, *options)
        assert result.returncode == 0, result.stderr
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
        printed = file.read_text(encoding="ascii").strip() in result.stdout + result.stderr
        assert not printed
        return str(file)

    def login(self, client: str, user: str) -> dict[str, str | Secret]:
        """로그인한 사람의 요청 헤더"""
        token = Secret(Path(self.token(client, user)).read_text(encoding="ascii").strip())
        return {"Authorization": bearer(token), "Content-Type": "application/json"}

    def script(self, *names: str) -> None:
        """가짜 모델의 대본을 바꾼다. 포트가 없어 컨테이너 안에서 부른다."""
        code = (
            "import sys, httpx;"
            "httpx.put('http://127.0.0.1:9201/_test/script', content=sys.stdin.read())"
            ".raise_for_status()"
        )
        given = json.dumps(scenarios_m3.conversation(*names))
        options = ["-f", "evals/demo/fake-model.yaml", "exec", "-T", "fake-model"]
        self.run(*options, "python", "-c", code, text=given)

    def ask(self, user: str, *names: str) -> str:
        """로그인한 사람이 물은 세션. 실행이 끝날 때까지 이벤트를 읽는다."""
        self.script(*names)
        api, headers = self.url("runtime", 8000), self.login("chat", user)
        session = ""
        for name in names:
            body = json.dumps({"message": QUESTIONS[name]}).encode()
            path = f"/v1/sessions/{session}/messages" if session else "/v1/sessions"
            status, answer = http("POST", api + path, headers, body)
            assert status in (201, 202), answer
            session = session or answer["session_id"]
            assert http("GET", f"{api}/v1/sessions/{session}/events", headers)[0] == 200
        return session

    def request(self) -> str:
        """fin-kim이 T1을 신청한다. 접수된 신청의 번호를 원장에서 읽는다."""
        before = {row["request_id"] for row in self.requests()}
        self.ask(REQUESTER, "신청")
        new = [row for row in self.requests() if row["request_id"] not in before]
        assert len(new) == 1, new
        # 신청한 사람은 토큰의 이름이다.
        assert (new[0]["requested_by"], new[0]["status"]) == (REQUESTER, "pending")
        return new[0]["request_id"]

    def sql(self, query: str) -> list[dict[str, Any]]:
        command = ["psql", "-U", "aiagenthub", "-d", "aiagenthub", "-AtXc"]
        wrapped = f"SELECT coalesce(json_agg(r), '[]') FROM ({query}) r"
        return json.loads(self.run("exec", "-T", "postgres", *command, wrapped))

    def requests(self) -> list[dict[str, Any]]:
        return self.sql(
            "SELECT request_id::text, requested_by, status FROM ledger.transfer_requests"
        )

    def decide(self, user: str, *command: str, client: str = "desk") -> tuple[int, str]:
        """승인권자의 명령줄. 로그인 토큰의 파일을 준다."""
        cli = [sys.executable, "-m", "aiagenthub_approvals.cli"]
        options = ["--url", self.url("approvals", 8010), "--token-file", self.token(client, user)]
        result = self.call(*cli, *options, "--json", *command)
        return result.returncode, result.stdout + result.stderr

    def execute(self) -> None:
        """신청부터 실행까지 한 번."""
        code, output = self.decide(APPROVER, "approve", self.request())
        assert code == 0, output
        assert json.loads(output)["status"] == "executed"

    def events(self, service: str, name: str) -> list[dict[str, Any]]:
        lines = self.run("logs", "--no-log-prefix", "--no-color", service).splitlines()
        found = [json.loads(line) for line in lines if line.startswith("{")]
        return [line for line in found if line.get("event") == name]


class Console:
    """콘솔을 거쳐 일하는 한 사람. 브라우저 대신 쿠키를 잇고 이동을 따라간다.

    Keycloak의 쿠키에는 Secure가 붙어 httpx의 쿠키 상자로는 평문 HTTP에 실리지 않는다. login.py처럼
    이름과 값만 호스트마다 잇는다. 콘솔은 localhost, Keycloak은 127.0.0.1이라 섞이지 않는다.
    """

    # 이 시험이 콘솔에서 받은 비밀 전부. 남은 기록에서 찾을 때 쓴다.
    issued: dict[str, Secret] = {}

    def __init__(self, stack: Stack, user: str) -> None:
        self.origin = f"http://localhost:{stack.env['CONSOLE_PORT']}"
        self._keycloak = stack.keycloak
        self._cookies: dict[str, dict[str, Secret]] = {}
        self._http = httpx.Client(trust_env=False, timeout=60)
        self._user = user
        self._page_key: Secret | None = None
        passwords = json.loads((stack.local / "keycloak/user-passwords.json").read_bytes())
        self._login(Secret(passwords[user]))
        status, me = self._json("GET", "/me")
        assert status == 200 and me.get("user") == user
        self._page_key = Secret(me["page_key"])
        self._remember("page_key", self._page_key)

    def _remember(self, name: str, value: Secret) -> None:
        self.issued[f"{self._user}의 {name} {len(self.issued)}"] = value

    def _send(
        self, method: str, url: Secret, form: dict[str, str | Secret] | None = None, **headers: str
    ) -> tuple[int, Secret, Secret]:
        """상태, 본문, 옮겨 갈 주소. 주소에 코드가 실려 감싼다."""
        host = urlsplit(url.reveal()).netloc
        jar = self._cookies.setdefault(host, {})
        if jar:
            headers["Cookie"] = "; ".join(f"{k}={v.reveal()}" for k, v in jar.items())
        data = None if form is None else {name: reveal(value) for name, value in form.items()}
        reply = self._http.request(method, url.reveal(), data=data, headers=headers)
        for line in reply.headers.get_list("set-cookie"):
            name, _, value = line.split(";")[0].partition("=")
            jar.pop(name, None)
            if value.strip('"'):
                jar[name] = Secret(value)
                if host in self.origin:
                    self._remember(name, jar[name])
        location = reply.headers.get("location", "")
        for name in ("code", "state"):
            for value in parse_qs(urlsplit(location).query).get(name, []):
                self._remember(name, Secret(value))
        return reply.status_code, Secret(reply.text), Secret(urljoin(url.reveal(), location))

    def _login(self, password: Secret) -> None:
        # 콘솔이 Keycloak의 로그인 화면으로 보낸다.
        status, _, address = self._send("GET", Secret(f"{self.origin}/login?next=/approvals"))
        assert status == 303
        status, page, _ = self._send("GET", address)
        found = re.search(r'<form id="kc-form-login"[^>]*action="([^"]+)"', page.reveal())
        assert status == 200 and found
        action = urlsplit(html.unescape(found[1]))
        form = {"username": self._user, "password": password}
        target = Secret(f"{self._keycloak}{action.path}?{action.query}")
        status, _, address = self._send("POST", target, form)
        # 첫째 코드로 콘솔에, 둘째 로그인은 묻지 않고 Keycloak을 거쳐 다시 콘솔로 온다.
        hops = []
        while status in (302, 303) and len(hops) < 6:
            hops.append(urlsplit(address.reveal()).path.rpartition("/")[2])
            if hops[-1] == "approvals":
                break
            status, _, address = self._send("GET", address)
        assert hops == ["callback", "auth", "callback", "approvals"]

    def _json(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        session = self._cookies[urlsplit(self.origin).netloc]["console_session"]
        headers = {"Cookie": f"console_session={session.reveal()}", "Origin": self.origin}
        if self._page_key:
            headers["X-Console"] = self._page_key.reveal()
        reply = self._http.request(method, f"{self.origin}{path}", json=body, headers=headers)
        if reply.headers.get("content-type", "").startswith("text/event-stream"):
            return reply.status_code, None
        return reply.status_code, reply.json()

    def get(self, path: str) -> Any:
        status, answer = self._json("GET", path)
        assert status == 200, (path, status)
        return answer

    def post(self, path: str, body: Any = None) -> Any:
        status, answer = self._json("POST", path, body)
        assert status in (200, 201, 202), (path, status, answer.get("code"))
        return answer

    def request(self, stack: Stack) -> str:
        """T1을 신청하고 접수된 번호를 준다."""
        stack.script("신청")
        before = {row["request_id"] for row in stack.requests()}
        session = self.post("/api/v1/sessions", {"message": QUESTIONS["신청"]})["session_id"]
        self.get(f"/api/v1/sessions/{session}/events")  # 실행이 끝나면 닫힌다
        assert self.get(f"/api/v1/sessions/{session}")["status"] == "completed"
        [new] = [row for row in stack.requests() if row["request_id"] not in before]
        assert (new["requested_by"], new["status"]) == (self._user, "pending")
        return new["request_id"]

    def trail(self, request_id: str) -> dict[str, Any]:
        return self.get(f"/desk/v1/transfer-requests/{request_id}/trail")


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    stack = Stack(tmp_path_factory.mktemp("stage2") / "local")
    try:
        stack.up()
        yield stack
    finally:
        down = ["-f", "evals/demo/fake-model.yaml", "down", "--volumes", "--timeout", "1"]
        stack.compose(*down)


# --- 로그인 서버


@pytest.fixture(scope="module")
def admin(stack: Stack) -> dict[str, Any]:
    """띄운 Keycloak의 관리 API가 돌려주는 영역, 클라이언트, 프로필. 파일의 글이 아니다."""
    password = Secret((stack.local / "keycloak/admin-password").read_text(encoding="ascii"))
    form = "grant_type=password&client_id=admin-cli&username=admin&password="
    url = f"{stack.keycloak}/realms/master/protocol/openid-connect/token"
    status, answer = http("POST", url, body=Secret(form + password.reveal()))
    assert status == 200
    headers: dict[str, str | Secret] = {"Authorization": bearer(Secret(answer["access_token"]))}

    def read(path: str) -> Any:
        status, content = http("GET", f"{stack.keycloak}/admin/realms/aiagenthub{path}", headers)
        assert status == 200, path
        return content

    names = ("clients", "users/profile", "users?briefRepresentation=false")
    return {"realm": read(""), **{name.split("?")[0]: read(f"/{name}") for name in names}}


def test_running_realm_keeps_the_names_and_limits_the_tokens(
    stack: Stack, admin: dict[str, Any]
) -> None:
    realm = admin["realm"]
    assert realm["registrationAllowed"] is realm["editUsernameAllowed"] is False
    assert realm["resetPasswordAllowed"] is False
    # 300이면 가끔 맞는 토큰이 거부된다. Keycloak은 iat와 exp의 시각을 따로 읽어, 그 사이에 초가
    # 넘어가면 exp - iat가 설정보다 1 크다. 받는 쪽은 300까지만 받는다.
    assert realm["accessTokenLifespan"] < 300
    # 막기는 켜 두되 영영 잠그지 않는다. 이름을 아는 사람이 남을 잠글 수 있다.
    assert realm["bruteForceProtected"] is True and realm["permanentLockout"] is False

    clients = {client["clientId"]: client for client in admin["clients"]}
    assert {"aiagenthub-chat", "aiagenthub-desk"} <= clients.keys()
    for name in ("aiagenthub", "aiagenthub-chat", "aiagenthub-desk"):
        assert clients[name]["fullScopeAllowed"] is False, name
    # 로그인은 콘솔의 주소로 돌아오는 인가 코드와 PKCE뿐이다(contracts/identity/README.md의 표).
    callback = f"http://localhost:{stack.env['CONSOLE_PORT']}/callback"
    for name in ("aiagenthub-chat", "aiagenthub-desk"):
        client = clients[name]
        assert client["enabled"] is client["publicClient"] is client["standardFlowEnabled"] is True
        assert client["redirectUris"] == [callback] and client["webOrigins"] == [], name
        assert client["attributes"]["pkce.code.challenge.method"] == "S256", name
    for name in ("aiagenthub", "admin-cli"):
        assert clients[name]["standardFlowEnabled"] is False, name
    # Keycloak이 스스로 만드는 것까지 어느 클라이언트에도 비밀번호 방식이 없다.
    for client in clients.values():
        assert client["directAccessGrantsEnabled"] is False, client["clientId"]
        assert client["implicitFlowEnabled"] is False, client["clientId"]
    # 관리 화면은 master 영역의 것을 쓴다.
    assert clients["security-admin-console"]["enabled"] is False
    assert (realm["ssoSessionIdleTimeout"], realm["ssoSessionMaxLifespan"]) == (1800, 36000)
    assert realm["revokeRefreshToken"] is False
    # 토큰의 수명을 클라이언트가 늘리지 않는다.
    for client in clients.values():
        assert not client.get("serviceAccountsEnabled"), client["clientId"]
        assert "access.token.lifespan" not in client.get("attributes", {}), client["clientId"]

    # 책임지는 부서는 관리자만 고친다. 사용자가 고칠 수 있으면 스스로 승인권자가 된다.
    profile = {item["name"]: item for item in admin["users/profile"]["attributes"]}
    assert profile["owns"]["permissions"]["edit"] == ["admin"]
    assert profile["username"]["permissions"]["edit"] == ["admin"]


@pytest.mark.parametrize("client", ["aiagenthub-chat", "aiagenthub-desk", "admin-cli"])
def test_password_alone_does_not_get_a_token(stack: Stack, client: str) -> None:
    """맞는 비밀번호를 토큰 발급 주소에 바로 넣어도 거절된다."""
    passwords = json.loads((stack.local / "keycloak/user-passwords.json").read_bytes())
    form = f"grant_type=password&client_id={client}&username={REQUESTER}&password="
    url = f"{stack.keycloak}/realms/aiagenthub/protocol/openid-connect/token"
    # 답은 단언에 넣지 않는다. 방식이 켜져 있으면 토큰이 들어 있다.
    status, answer = http("POST", url, body=Secret(form + passwords[REQUESTER]))
    error = answer.get("error")
    assert (status, error) == (400, "unauthorized_client")


def test_login_screen_needs_pkce_and_the_exact_address(stack: Stack) -> None:
    callback = f"http://localhost:{stack.env['CONSOLE_PORT']}/callback"
    url = f"{stack.keycloak}/realms/aiagenthub/protocol/openid-connect/auth"
    pkce = {"code_challenge": "x" * 43, "code_challenge_method": "S256"}

    def ask(client: str, back: str, more: dict[str, str]) -> tuple[int, str]:
        query = {"response_type": "code", "scope": "openid", "client_id": client}
        query |= {"redirect_uri": back}
        answer = httpx.get(url, params=query | more, trust_env=False)
        return answer.status_code, answer.headers.get("location", "")

    for client in ("aiagenthub-chat", "aiagenthub-desk"):
        assert ask(client, callback, pkce) == (200, "")
        status, location = ask(client, callback, {})
        assert status == 302 and location.startswith(f"{callback}?error=invalid_request"), location
        for back in (
            "http://localhost:9/callback",
            callback.replace("localhost", "127.0.0.1"),
            f"{callback}/more",
        ):
            assert ask(client, back, pkce) == (400, ""), back


def test_login_command_says_only_why_it_failed(stack: Stack, tmp_path: Path) -> None:
    """틀린 비밀번호와 다른 포트. 토큰 파일을 만들지 않고 비밀번호와 Keycloak의 답을 내지 않는다."""
    wrong = f"wrong-{secrets.token_hex(12)}"
    (tmp_path / "keycloak").mkdir()
    (tmp_path / "keycloak/user-passwords.json").write_text(json.dumps({"staff-jung": wrong}))
    file = tmp_path / "token"
    command = [sys.executable, str(TOOLS / "login.py"), "chat", "staff-jung", str(file)]
    command += ["--url", stack.keycloak, "--local-dir", str(tmp_path)]
    result = stack.call(*command)
    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr == "로그인하지 못했다(HTTP 200)\n"
    result = stack.call("env", "CONSOLE_PORT=9", *command)
    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr.startswith("로그인 화면을 받지 못했다(HTTP 400)")
    assert len(result.stderr.splitlines()) == 1 and not file.exists()


def test_realm_has_the_people_of_the_stage1_policy(stack: Stack, admin: dict[str, Any]) -> None:
    """이름, 역할, 부서가 단계 1의 정책 자료와 같다. 운영자만 단계 2에서 더한다."""
    text = (ROOT / "packages/policy/data/aiagenthub/org/data.json").read_text(encoding="utf-8")
    org = json.loads(text)
    owns = {name: user["owns"] for name, user in org["users"].items() if user.get("owns")}
    found = {user["username"]: user for user in admin["users"]}
    assert found.keys() == org["users"].keys() | {"ops-han"}
    assert {
        name: user["attributes"]["owns"]
        for name, user in found.items()
        if user.get("attributes", {}).get("owns")
    } == owns
    # 역할은 로그인 토큰에 실린 것으로 견준다. 토큰은 단언에 넣지 않는다.
    roles = {name: sorted(user["roles"]) for name, user in org["users"].items()}
    roles["ops-han"] = ["session_operator"]
    carried = {}
    for name in roles:
        payload = Path(stack.token("chat", name)).read_text(encoding="ascii").split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        carried[name] = sorted(claims.get("aiagenthub_roles", []))
    assert carried == roles


def test_login_token_does_not_open_the_account_api(stack: Stack) -> None:
    """두 로그인의 토큰은 계정 API의 것이 아니다. 자기 부서를 적는 요청이 닿지 못한다.

    부서를 관리자만 고치는 것은 영역의 설정을 읽는 위의 시험이 본다.
    """
    for client in ("chat", "desk"):
        headers = stack.login(client, "staff-jung")
        body = json.dumps({"username": "lead-park", "attributes": {"owns": ["영업2팀"]}}).encode()
        status, _ = http("POST", f"{stack.keycloak}/realms/aiagenthub/account", headers, body)
        assert status in (400, 401, 403), status
    # 책임지는 부서가 있으면 목록이 나온다.
    code, output = stack.decide("staff-jung", "list")
    assert code == 1 and "not_budget_owner" in output, output


# --- 금고


def test_vault_rotates_every_role_within_a_day(stack: Stack) -> None:
    listed = stack.vault("list", "-format=json", "database/static-roles")
    assert sorted(listed) == ["ledger-intake", "ledger-reader", "ledger-writer"]
    for name in listed:
        role = stack.vault("read", "-format=json", f"database/static-roles/{name}")["data"]
        assert 0 < role["rotation_period"] <= 24 * 3600
        assert role["username"] == name.replace("-", "_")
    connection = stack.vault("read", "-format=json", "database/config/ledger")["data"]
    details = connection["connection_details"]
    assert details["password_authentication"] == "scram-sha-256"
    assert details["username"] == "ledger_rotator"
    assert sorted(connection["allowed_roles"]) == sorted(listed)


# 서비스의 자리에서 자기 토큰으로 금고를 읽는다. 상태만 낸다.
READ_VAULT = """
import json, os, sys, urllib.error, urllib.request
token = open(os.environ["VAULT_TOKEN_FILE"]).read().strip()
found = {}
for path in sys.argv[1:]:
    request = urllib.request.Request(
        f"{os.environ['VAULT_ADDR']}/v1/{path}", headers={"X-Vault-Token": token})
    try:
        found[path] = urllib.request.urlopen(request, timeout=5).status
    except urllib.error.HTTPError as error:
        found[path] = error.code
print(json.dumps(found))
"""


@pytest.mark.parametrize("service", VAULT_ROLES)
def test_each_token_opens_only_its_own_roles(stack: Stack, service: str) -> None:
    every = [role for roles in VAULT_ROLES.values() for role in roles]
    paths = {f"database/static-creds/{role}": role in VAULT_ROLES[service] for role in every}
    paths |= {"database/config/ledger": False, "sys/policies/acl": False, "sys/mounts": False}
    command = ["exec", "-T", service, "python", "-c", READ_VAULT, *paths]
    assert json.loads(stack.run(*command)) == {
        path: 200 if allowed else 403 for path, allowed in paths.items()
    }


def test_initial_database_passwords_no_longer_work(stack: Stack) -> None:
    """secrets.env의 원장 비밀번호로는 DB에 붙지 못한다. 금고만 아는 값으로 바뀌었다."""
    script = (
        "import json, sys, psycopg\n"
        "found = {}\n"
        "for role, password in json.load(sys.stdin).items():\n"
        "    try:\n"
        "        psycopg.connect(host='postgres', dbname='aiagenthub', user=role,"
        " password=password).close()\n"
        "        found[role] = 'connected'\n"
        "    except psycopg.OperationalError as error:\n"
        "        refused = 'password authentication failed' in str(error)\n"
        "        found[role] = 'refused' if refused else 'other'\n"
        "print(json.dumps(found))\n"
    )
    names = {**DB_ROLES, "runtime": "RUNTIME_DB_PASSWORD"}
    given = dump_json({role: Secret(stack.secrets[name]) for role, name in names.items()})
    command = ["exec", "-T", "expense-ledger", "python", "-c", script]
    found = json.loads(stack.run(*command, text=given))
    # runtime의 비밀번호는 금고에 넣지 않는다. 같은 방법으로 붙으므로 거부가 비밀번호 때문임을 안다.
    assert found == {**dict.fromkeys(DB_ROLES, "refused"), "runtime": "connected"}


def test_only_the_ledger_services_know_the_vault(stack: Stack) -> None:
    def resolves(service: str, name: str) -> bool:
        script = f"getent hosts {name} >/dev/null && echo yes || echo no"
        return stack.run("exec", "-T", service, "sh", "-c", script).strip() == "yes"

    services = ("runtime", "gateway", "contract-check", "approvals")
    assert {name for name in (*services, *VAULT_ROLES) if resolves(name, "openbao")} == set(
        VAULT_ROLES
    )
    assert {name for name in (*services, *VAULT_ROLES) if resolves(name, "keycloak")} == {
        "runtime",
        "approvals",
    }
    # 새 길로 하네스가 승인 쪽에, 원장 MCP 서버가 실행 서비스에 닿지 않는다.
    assert not resolves("runtime", "approvals")
    assert not resolves("expense-ledger", "expense-ledger-writer")
    # 금고의 포트는 호스트에 없다.
    container = stack.run("ps", "--quiet", "openbao").strip()
    [inspected] = json.loads(stack.call("docker", "inspect", container).stdout)
    assert not inspected["HostConfig"]["PortBindings"]
    # 이미지가 여는 포트의 이름만 있고 호스트의 자리는 비어 있다.
    assert not any(inspected["NetworkSettings"]["Ports"].values())


# --- 사람


def test_name_without_a_login_token_is_refused(stack: Stack) -> None:
    before = stack.requests()
    body = json.dumps({"message": QUESTIONS["신청"]}).encode()
    named: dict[str, str | Secret] = {"X-User-Id": REQUESTER, "Content-Type": "application/json"}
    api, desk = stack.url("runtime", 8000), stack.url("approvals", 8010)
    assert http("POST", f"{api}/v1/sessions", named, body)[0] == 401
    assert http("GET", f"{desk}/v1/transfer-requests", {"X-User-Id": APPROVER})[0] == 401
    # 한쪽에 로그인한 토큰을 다른 쪽이 받지 않는다. 채팅이 쥔 토큰으로 승인하지 못한다.
    assert http("GET", f"{desk}/v1/transfer-requests", stack.login("chat", APPROVER))[0] == 401
    assert http("POST", f"{api}/v1/sessions", stack.login("desk", REQUESTER), body)[0] == 401
    assert stack.requests() == before


def test_login_tokens_carry_a_transfer_through_a_rotation(stack: Stack) -> None:
    """fin-kim의 토큰으로 신청하고 lead-park의 토큰으로 승인하면 실행된다. 교체 뒤에도 된다."""
    request = stack.request()
    code, output = stack.decide(RECEIVING_OWNER, "approve", request)
    assert code == 1 and "not_permitted" in output
    code, output = stack.decide(APPROVER, "approve", request)
    assert code == 0, output
    assert (json.loads(output)["status"], json.loads(output)["applied"]) == ("executed", True)

    reads = len(stack.events("expense-ledger-writer", "credentials.read"))
    stack.tool("vault.sh", "rotate", "ledger-writer")
    stack.execute()
    # 교체 뒤에 새 비밀번호를 금고에서 다시 읽었다. 다시 띄우지 않았다.
    assert len(stack.events("expense-ledger-writer", "credentials.read")) > reads
    assert len(stack.events("expense-ledger-writer", "service.started")) == 1
    executed = [row for row in stack.requests() if row["status"] == "executed"]
    assert len(executed) == 2 and T1["amount"] == 500_000


def test_audit_log_says_who_read_what_without_the_values(stack: Stack) -> None:
    log = stack.run("exec", "-T", "openbao", "cat", "/openbao/logs/audit.log")
    entries = [json.loads(line) for line in log.splitlines()]
    readers = {
        (entry["auth"]["display_name"], entry["request"]["path"])
        for entry in entries
        if entry["type"] == "response"
        and entry["request"]["path"].startswith("database/static-creds/")
        and not entry.get("error")
        and "expense-ledger" in entry["auth"]["display_name"]
    }
    assert readers == {
        (f"token-{service}", f"database/static-creds/{role}")
        for service, roles in VAULT_ROLES.items()
        for role in roles
    }
    leaked = [name for name, value in known_secrets(stack).items() if value.reveal() in log]
    assert leaked == []


# --- 콘솔


def test_console_carries_a_question_an_approval_and_the_trail(stack: Stack) -> None:
    """콘솔만 거쳐 묻고 승인한다. 처리 기록은 진짜 게이트웨이와 검사 서비스가 쓴 파일에서 온다."""
    asker, owner = Console(stack, REQUESTER), Console(stack, APPROVER)
    request_id = asker.request(stack)
    waiting = asker.trail(request_id)
    assert [waiting[step]["state"] for step in ("decision", "execution")] == ["not_yet", "not_yet"]

    listed = owner.get("/desk/v1/transfer-requests?status=pending")
    assert request_id in {row["request_id"] for row in listed["requests"]}
    approved = owner.post(f"/desk/v1/transfer-requests/{request_id}/approve")
    assert (approved["status"], approved["applied"]) == ("executed", True)

    for person in (asker, owner):
        trail = person.trail(request_id)
        assert trail["request"]["request_id"] == request_id
        assert (trail["judgement"]["state"], trail["judgement"]["outcome"]) == ("found", "pass")
        call = trail["tool_call"]
        assert (call["state"], call["allowed"], call["outcome"]) == ("found", True, "success")
        assert trail["decision"]["state"] == "found"
        assert trail["execution"]["state"] == "executed"
    assert stack.events("approvals", "trail.unreadable") == []
    # 신청한 사람은 콘솔을 거쳐도 승인하지 못한다.
    status, _ = asker._json("POST", f"/desk/v1/transfer-requests/{asker.request(stack)}/approve")
    assert status == 403


TRY_TO_CONNECT = """
import json, socket, sys
found = {}
for name, port in json.loads(sys.argv[1]):
    try:
        socket.create_connection((name, port), 2).close()
        found[f"{name}:{port}"] = True
    except OSError:
        found[f"{name}:{port}"] = False
print(json.dumps(found))
"""


def test_agent_side_cannot_reach_the_console(stack: Stack) -> None:
    """runtime에서 콘솔과 승인 창구의 이름과 주소마다 연결해 본다."""

    def reached(source: str, targets: list[tuple[str, int]]) -> dict[str, bool]:
        command = ["python", "-c", TRY_TO_CONNECT, json.dumps(targets)]
        return json.loads(stack.run("exec", "-T", source, *command))

    def addresses(service: str) -> dict[str, str]:
        container = stack.run("ps", "--quiet", service).strip()
        [inspected] = json.loads(stack.call("docker", "inspect", container).stdout)
        networks = inspected["NetworkSettings"]["Networks"]
        return {n.removeprefix(f"{stack.name}_"): v["IPAddress"] for n, v in networks.items()}

    console, desk = addresses("console"), addresses("approvals")
    networks = {"console-hop", "console-approval", "identity-console", "console-port"}
    assert console.keys() == networks and "console-approval" in desk
    targets = [(address, 8020) for address in console.values()]
    targets += [(address, 8010) for address in desk.values()]
    names = [("console", 8020), ("approvals", 8010)]
    # 게이트웨이의 이미지에는 파이썬이 없다. 붙는 네트워크는 test_compose.py가 본다.
    for source in ("runtime", "contract-check", "expense-ledger"):
        found = reached(source, targets + names)
        assert len(found) == len(targets) + 2 and not any(found.values()), (source, found)
    # 같은 방법으로 정해 둔 길은 이어진다.
    assert reached("runtime", [("api-hop", 8000)]) == {"api-hop:8000": True}
    assert reached("api-hop", [("console", 8020), ("runtime", 8000), ("approvals", 8010)]) == {
        "console:8020": True,
        "runtime:8000": True,
        "approvals:8010": False,
    }
    assert reached("console", [("approvals", 8010), ("runtime", 8000), ("postgres", 5432)]) == {
        "approvals:8010": True,
        "runtime:8000": False,
        "postgres:5432": False,
    }


def test_console_has_no_secret_and_no_volume(stack: Stack) -> None:
    for service in ("console", "api-hop"):
        environment = Secret(stack.run("exec", "-T", service, "env"))
        names = {line.partition("=")[0] for line in environment.reveal().splitlines()}
        known = re.compile("PASSWORD|SECRET|TOKEN|KEY|CREDENTIAL|DATABASE|AUTH|MODEL")
        # GPG_KEY는 파이썬 공식 이미지가 넣는 공개 키의 지문이다.
        assert {name for name in names if known.search(name)} == {"GPG_KEY"}
        values = {**known_secrets(stack), **{k: Secret(v) for k, v in stack.secrets.items()}}
        long = {name: value for name, value in values.items() if len(value.reveal()) >= 20}
        leaked = [n for n, value in long.items() if value.reveal() in environment.reveal()]
        assert leaked == []
        container = stack.run("ps", "--quiet", service).strip()
        [inspected] = json.loads(stack.call("docker", "inspect", container).stdout)
        assert inspected["Mounts"] == []
        assert inspected["HostConfig"]["ReadonlyRootfs"] is True
        assert inspected["Config"]["User"] == "10001:10001"
        # 도는 이미지에 Node와 npm이 없다.
        tools = "command -v node npm || echo none"
        assert stack.run("exec", "-T", service, "sh", "-c", tools).strip() == "none"


def test_only_the_approval_desk_reads_the_audit_log(stack: Stack) -> None:
    """볼륨을 잘못 붙여도 그룹이 없으면 읽지 못하고, 그룹이 있어도 쓰지 못한다."""
    # 쓸 수 있게 붙여, 막는 것이 마운트가 아니라 권한임을 본다.
    mount = ["-v", f"{stack.name}_gateway-audit:/audit"]
    image = ["--entrypoint", "sh", "aiagenthub-python:local", "-c"]
    script = (
        "head -c 1 /audit/audit.log >/dev/null 2>&1 && echo read;"
        " (: >>/audit/audit.log) 2>/dev/null && echo append;"
        " (: >/audit/new) 2>/dev/null && echo create; true"
    )
    base = ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL"]
    for options, expected in (
        (["--user", "10001:10001"], []),
        # 정책 엔진의 번호. 처음에 읽는 그룹으로 적었던 것이다.
        (["--user", "10003:10003"], []),
        (["--user", "10001:10001", "--group-add", "10004"], ["read"]),
    ):
        result = stack.call(*base, *options, *mount, *image, script)
        assert (result.returncode, result.stdout.split()) == (0, expected), options
    # 승인 창구에서는 두 기록을 읽기만 한다. 권한이 있는 판정 기록도 마운트가 막는다.
    script = (
        'for f in "$TRAIL_AUDIT_LOG_PATH" "$TRAIL_DECISION_LOG_PATH"; do'
        ' head -c 1 "$f" >/dev/null 2>&1 && echo read;'
        ' (: >>"$f") 2>/dev/null && echo append; rm -f "$f" 2>/dev/null && echo removed; done; true'
    )
    assert stack.run("exec", "-T", "approvals", "sh", "-c", script).split() == ["read", "read"]


def test_old_audit_volume_is_moved_by_the_written_command(stack: Stack) -> None:
    """M4 전에 만든 볼륨(700, 그룹 10002)의 권한을 infra/README.md의 명령으로 옮긴다."""
    place = "/var/log/agentgateway"

    def as_writer(group: str, script: str) -> str:
        user = ["--user", f"10002:{group}", "--entrypoint", "sh"]
        return stack.run("run", "--rm", "--no-deps", "-T", *user, "gateway", "-c", script)

    owner = Console(stack, APPROVER)
    request_id = stack.request()
    try:
        as_writer("10002", f"chgrp 10002 {place} && chmod 700 {place}")
        old = owner.trail(request_id)
        # 못 읽는 단계만 "찾지 못함"이고 나머지와 승인은 그대로다.
        assert old["tool_call"] == {"state": "not_found"}
        assert old["judgement"]["state"] == "found"
        assert stack.events("approvals", "trail.unreadable")[-1]["source"] == "audit"
        approve = f"/desk/v1/transfer-requests/{request_id}/approve"
        assert owner.post(approve)["status"] == "executed"
    finally:
        move = f"chgrp 10004 {place} && chmod 750 {place}"
        as_writer("10004", move)
    written = (ROOT / "infra/README.md").read_text(encoding="utf-8")
    command = f"run --rm --no-deps --user 10002:10004 --entrypoint sh gateway -c '{move}'"
    assert f"infra/tools/stage2.sh {command}" in written
    # 아무것도 다시 띄우지 않아도 읽힌다. 게이트웨이는 이어 쓴다.
    assert owner.trail(request_id)["tool_call"]["state"] == "found"
    assert owner.trail(stack.request())["tool_call"]["state"] == "found"


def test_rest_works_without_the_console(stack: Stack) -> None:
    stack.run("stop", "console", "api-hop")
    try:
        stack.execute()
        for service in ("runtime", "approvals", "keycloak"):
            container = stack.run("ps", "--quiet", service).strip()
            health = ["docker", "inspect", "--format", "{{.State.Health.Status}}", container]
            assert stack.call(*health).stdout.strip() == "healthy"
    finally:
        stack.run("up", "--detach", "--wait", "--no-deps", "console", "api-hop")
    # 로그인은 메모리에만 있었다. 다시 로그인하면 된다.
    assert isinstance(Console(stack, APPROVER).get("/desk/v1/transfer-requests")["requests"], list)


def known_secrets(stack: Stack) -> dict[str, Secret]:
    """이 구성이 아는 비밀. 어느 로그에도, 컨테이너의 설정에도 없어야 하는 것."""
    files = [stack.local / "keycloak/admin-password", *(stack.local / "vault").iterdir()]
    files += [path for path in stack.local.iterdir() if path.suffix in (".chat", ".desk")]
    found = {path.name: path.read_text(encoding="ascii").strip() for path in files}
    # 로그인 토큰의 조각도 본다. 둘째 조각에 클레임이, 셋째에 서명이 있다.
    for name, value in list(found.items()):
        for number, part in enumerate(value.split(".")):
            if len(part) > 60:
                found[f"{name}의 조각 {number}"] = part
    passwords = json.loads((stack.local / "keycloak/user-passwords.json").read_bytes())
    found |= {f"{user}의 비밀번호": value for user, value in passwords.items()}
    assert {"root-token", "expense-ledger.token", "expense-ledger-writer.token"} <= found.keys()
    short = [name for name, value in found.items() if len(value) < 20]
    assert short == []
    return {name: Secret(value) for name, value in found.items()}


def test_secrets_are_not_in_logs_or_container_settings(stack: Stack) -> None:
    # 토큰을 적어도 하나씩 쓴 뒤의 로그를 본다. 이 시험만 골라 돌려도 그렇다.
    stack.login("chat", REQUESTER)
    stack.decide(APPROVER, "list")
    Console(stack, APPROVER).get("/desk/v1/transfer-requests")
    ids = stack.run("ps", "--all", "--quiet").split()
    places = {
        "로그": stack.run("-f", "evals/demo/fake-model.yaml", "logs", "--no-color"),
        "컨테이너의 설정": stack.call("docker", "inspect", *ids).stdout,
        "프로세스의 인자": "".join(
            stack.call("docker", "top", name, "-eo", "pid,args").stdout for name in ids
        ),
    }
    seen = ["bao server" in places["프로세스의 인자"], "keycloak" in places["컨테이너의 설정"]]
    assert seen == [True, True]
    known = known_secrets(stack) | Console.issued
    # 콘솔에서 받은 세션, 확인값, 코드, state가 모두 들어 있다.
    kinds = {name.split()[1] for name in Console.issued}
    assert kinds == {"console_login", "console_session", "page_key", "code", "state"}
    leaked = [
        (place, name)
        for place, text in places.items()
        for name, value in known.items()
        if value.reveal() in text
    ]
    assert leaked == []
    # 원장의 DB 비밀번호는 처음 값도 서비스에 없다. migrate만 받는다.
    initial = {name: Secret(stack.secrets[name]) for name in DB_ROLES.values()}
    for service in VAULT_ROLES:
        environment = Secret(stack.run("exec", "-T", service, "env"))
        names = {line.partition("=")[0] for line in environment.reveal().splitlines()}
        wrong = [name for name in names if "PASSWORD" in name or name.endswith("DATABASE_URL")]
        assert wrong == []
        leaked = [name for name, value in initial.items() if value.reveal() in environment.reveal()]
        assert leaked == []


# --- 끊기, 다시 띄우기. 구성을 크게 바꾸므로 맨 뒤에 둔다


def test_cut_service_stops_and_up_brings_it_back(stack: Stack) -> None:
    request = stack.request()
    stack.tool("vault.sh", "cut", "expense-ledger-writer")
    code, output = stack.decide(APPROVER, "approve", request)
    assert code == 1 and "credentials_unavailable" in output, output
    assert [row for row in stack.requests() if row["request_id"] == request][0]["status"] == (
        "pending"
    )
    # 다른 서비스는 그대로다.
    stack.request()
    # 상태 확인이 실패로 굳은 뒤에 불러도 다시 뜬다.
    container = stack.run("ps", "--quiet", "expense-ledger-writer").strip()
    health = ["docker", "inspect", "--format", "{{.State.Health.Status}}", container]
    deadline = time.monotonic() + 420
    while stack.call(*health).stdout.strip() != "unhealthy":
        assert time.monotonic() < deadline
        time.sleep(2)
    stack.make_secrets()
    stack.up()
    code, output = stack.decide(APPROVER, "approve", request)
    assert code == 0, output


def test_new_tool_key_replaces_every_copy(stack: Stack) -> None:
    before = stack.secrets["TOOL_TOKEN_KEY_ID"]
    up = [str(TOOLS / "up.sh"), "--stage2", "-f", "evals/demo/fake-model.yaml"]
    stack.tool("new_tool_key.sh", "--stage2", *up)
    after = stack.secrets["TOOL_TOKEN_KEY_ID"]
    assert after != before
    for service, path in (
        ("gateway", "/etc/agentgateway/jwks.json"),
        ("expense-ledger", "/etc/expense-ledger/jwks.json"),
    ):
        keys = json.loads(stack.run("exec", "-T", service, "cat", path))["keys"]
        assert [key["kid"] for key in keys] == [after], service
    stack.execute()
