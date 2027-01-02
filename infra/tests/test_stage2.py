"""단계 2의 구성을 진짜 Keycloak과 OpenBao로 띄워 본다. Docker가 필요하다.

구성의 글만 보는 것은 test_compose.py의 stage2가 본다. 여기서는 로그인한 사람의 토큰으로 신청하고
승인하고, 금고가 비밀번호를 바꾸는 동안 이어지는지, 남의 것을 읽지 못하는지를 본다. 모델은 가짜다.

개발용으로 띄워 둔 것을 건드리지 않게 프로젝트 이름과 비밀 디렉터리를 따로 쓴다.
"""

import base64
import json
import os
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
            # 로그인한 뒤 돌아올 주소의 포트. 기본값이 아닌 것을 주고, 아무것도 띄우지 않는다.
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
    known = known_secrets(stack)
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
