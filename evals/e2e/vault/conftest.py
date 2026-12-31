"""금고의 종단 시험(AC-M3-28~30)이 함께 쓰는 것. 모두 단계 2의 구성에서 돈다.

기댈 답은 contracts/vault/README.md의 것이다. 금고의 포트는 호스트에 열려 있지 않아 금고에 시키는
일은 모두 금고의 컨테이너 안에서 한다. 비밀번호는 받은 자리에서 Secret으로 감싼다.
"""

import json
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest
from aiagenthub_evals.ledger import Cell
from aiagenthub_evals.logs import log_events
from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import INITIAL
from aiagenthub_evals.secret import Secret, dump_json

AGENT = "expense-agent"
LEDGER, WRITER = "expense-ledger", "expense-ledger-writer"
# 서비스가 금고에서 읽는 역할. 금고의 이름에서 -를 _로 바꾼 것이 DB의 역할이다.
VAULT_ROLES = {LEDGER: ("ledger-reader", "ledger-intake"), WRITER: ("ledger-writer",)}
AUDIT_LOG = "/openbao/logs/audit.log"
CREDENTIALS = "database/static-creds/"
FILES = ("-p", "aiagenthub-e2e", "-f", "infra/compose.e2e.yaml")
# up.sh --stage2가 새로 만드는 컨테이너. 그 로그는 옮겨 두지 않으면 사라진다.
RECREATED = (
    "gateway",
    "contract-check",
    "opa",
    "keycloak",
    "openbao",
    "runtime",
    "approvals",
    LEDGER,
    WRITER,
)

# 금고의 컨테이너 안에서 루트 토큰으로 bao를 부른다. 토큰은 파일에서 읽어 인자에 남지 않는다.
BAO = (
    "BAO_TOKEN=$(cat /run/secrets/vault-root-token) BAO_ADDR=http://127.0.0.1:8200"
    ' && export BAO_TOKEN BAO_ADDR && exec bao "$@"'
)

# DB의 역할마다 비밀번호로 접속해 본다. 비밀번호가 틀린 것과 다른 까닭의 실패를 가린다.
CONNECT = """
import json, sys, psycopg
found = {}
for name, (role, password) in json.load(sys.stdin).items():
    try:
        psycopg.connect(
            host="postgres", dbname="aiagenthub", user=role, password=password).close()
        found[name] = "connected"
    except psycopg.OperationalError as error:
        refused = "password authentication failed" in str(error)
        found[name] = "refused" if refused else "other"
print(json.dumps(found))
"""


class Vault:
    """띄워 둔 금고와, 거기서 비밀번호를 읽는 원장의 두 서비스."""

    def __init__(self, stack: Any) -> None:
        self._stack = stack
        self._down = False

    # --- 금고에 시키는 것

    def password(self, role: str) -> Secret:
        """그 역할의 지금 비밀번호. 서비스가 읽는 경로를 루트 토큰으로 읽는다."""
        return Secret(self._bao("read", "-field=password", f"{CREDENTIALS}{role}").strip())

    def passwords(self) -> dict[str, Secret]:
        return {role: self.password(role) for roles in VAULT_ROLES.values() for role in roles}

    def recorded_as(self, value: Secret) -> str:
        """감사 기록에 이 값이 적히는 모습(HMAC). 값을 몰라도 같은 값인지 견줄 수 있다."""
        answer = self._bao("write", "-format=json", "sys/audit-hash/main", "-", input=value)
        return json.loads(answer)["data"]["hash"]

    def rotate(self, role: str) -> None:
        """비밀번호를 바꾼다. 되돌릴 것이 없다. 띄울 때도 금고가 이렇게 바꾼 값이다."""
        self._stack._call("vault.sh", "rotate", role, *FILES)

    def stop(self) -> None:
        """금고를 내리고 원장의 두 서비스를 다시 띄운다. 쥐고 있던 비밀번호가 사라진다.

        금고만 내리면 서비스가 앞서 읽은 비밀번호로 계속 접속한다. 실행 서비스는 금고가 없는 동안
        unhealthy라서 준비되기를 기다리지 않고, 프로세스가 떴는지를 로그로 본다.
        """
        before = {name: self._started(name) for name in VAULT_ROLES}
        self._down = True
        self._stack._run("stop", "openbao")
        self._stack._run("restart", "--no-deps", *VAULT_ROLES)
        for name, lines in before.items():
            self._stack.wait_for_event(name, "service.started", after=lines[-1])

    def start(self) -> None:
        """금고를 올린다. 문서의 명령(up.sh --stage2)이고 DB의 자료는 그대로다.

        개발 모드의 금고는 내리면 모두 잃는다. 이 명령이 다시 채우고, 비밀번호를 바꾸고, 서비스를
        새로 만든다. 사라질 로그는 옮겨 두고(tool_calls가 이어서 센다), Keycloak의 키가 새것이라
        담아 둔 로그인 토큰을 버린다.
        """
        kept = {name: self._stack.logs(name) for name in RECREATED}
        try:
            self._stack._call("up.sh", "--stage2", *FILES)
        finally:
            self._stack._old_logs |= kept  # 올리지 못했을 때 남기는 서비스 로그에도 들어가게 한다
        self._stack.keycloak._kept.clear()
        self._down = False

    def restore(self) -> None:
        if self._down:
            self.start()

    # --- 남은 것을 읽는 것

    def audit(self) -> list[dict[str, Any]]:
        """금고의 감사 기록. 금고가 내려가 있어도 읽는다."""
        return [json.loads(line) for line in self.audit_text().splitlines()]

    def audit_text(self) -> str:
        return self._stack._file("openbao", AUDIT_LOG)

    def reads(self, entries: list[dict[str, Any]]) -> dict[tuple[str, str], str]:
        """서비스가 받은 자격증명. (서비스, 역할)마다 마지막으로 받은 비밀번호의 HMAC이다."""
        return {
            (service, entry["request"]["path"].removeprefix(CREDENTIALS)): entry["response"][
                "data"
            ]["password"]
            for entry in entries
            if entry["type"] == "response"
            and not entry.get("error")
            and entry["request"]["path"].startswith(CREDENTIALS)
            and (service := entry["auth"]["display_name"].removeprefix("token-")) in VAULT_ROLES
        }

    def initial(self) -> dict[str, Secret]:
        """migrate에 준 처음 비밀번호. 로컬의 비밀 파일에 남아 있다."""
        lines = (self._stack.local / "secrets.env").read_text(encoding="utf-8").splitlines()
        given = dict(line.split("=", 1) for line in lines if not line.startswith("#"))
        names = [role for roles in VAULT_ROLES.values() for role in roles]
        return {
            role: Secret(given[f"{role.replace('-', '_').upper()}_DB_PASSWORD"]) for role in names
        }

    def connects(self, passwords: dict[str, Secret]) -> dict[str, str]:
        """역할마다 이 비밀번호로 DB에 붙는지. connected, refused(비밀번호가 틀렸다), other."""
        given = {role: [role.replace("-", "_"), value] for role, value in passwords.items()}
        command = ["exec", "-T", LEDGER, "python", "-c", CONNECT]
        return json.loads(self._stack._run(*command, stdin=dump_json(given)).stdout)

    def events(self, service: str, event: str, **fields: Any) -> list[dict[str, Any]]:
        """서비스의 지금 컨테이너가 남긴 줄. fields의 값이 같은 것만 준다.

        앞의 시험이 남긴 줄도 들어 있다. 이 시험의 것은 앞서 센 수의 뒤를 본다.
        """
        lines = log_events(self._stack._container_logs(service), event)
        return [line for line in lines if fields.items() <= line.items()]

    def containers(self) -> dict[str, tuple[str, str]]:
        """원장의 두 서비스의 컨테이너와 시작한 때. 다시 띄우면 달라진다."""
        found = {}
        for service in VAULT_ROLES:
            container = self._stack._run("ps", "--quiet", service).stdout.strip()
            command = ["docker", "inspect", "--format", "{{.State.StartedAt}}", container]
            done = subprocess.run(command, capture_output=True, text=True, check=True)
            found[service] = container, done.stdout.strip()
        return found

    # --- 원장

    def cells(self) -> dict[str, Cell]:
        return {department: self._stack.cell(department) for department in INITIAL}

    def submit(self, given: dict[str, Any]) -> str:
        """fin-kim의 신원으로 도구 경계에 직접 신청해 접수된 번호를 준다."""
        call = self._stack.request_transfer(AGENT, REQUESTER, **given)
        assert not call.is_error, call.text
        assert call.content["status"] == "pending"
        return call.content["request_id"]

    def _started(self, service: str) -> list[dict[str, Any]]:
        return self.events(service, "service.started")

    def _bao(self, *command: str, input: Secret | None = None) -> str:
        given = None if input is None else dump_json({"input": input})
        run = ["exec", "-T", "openbao", "sh", "-c", BAO, "sh", *command]
        return self._stack._run(*run, stdin=given).stdout


@pytest.fixture
def vault(stack) -> Iterator[Vault]:
    """처음의 원장에서 시작한다. 금고를 내린 채 끝난 시험 뒤에는 금고를 올린다."""
    found = Vault(stack)
    assert stack.transfer_requests() == [] and found.cells() == INITIAL
    try:
        yield found
    finally:
        found.restore()
