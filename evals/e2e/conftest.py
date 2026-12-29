"""종단 시험의 공용 도구. 시험 구성(infra/compose.e2e.yaml)을 띄우고, 시험마다 처음 상태로 되돌린다.

시험은 픽스처 `stack` 하나를 받아 쓴다. 컨테이너와 DB는 한 번 띄워 함께 쓰므로 세션 ID로 자기 것을
고른다. 바꾼 설정, 정의, 각본, 멈춘 서비스는 시험이 끝나면 되돌아간다.

개발용 구성과는 프로젝트 이름, 볼륨, 포트, 키가 다르다. `.env`는 읽지 않는다.
"""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.audit import AuditRecord, read_audit
from aiagenthub_evals.fake_model import FakeModel
from aiagenthub_evals.fake_otlp import FakeOtlp
from aiagenthub_evals.logs import count_tool_received
from aiagenthub_evals.tokens import KEY_FILE_VARIABLE

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "aiagenthub-e2e"
LOCAL = ROOT / "infra/.local/test-keys"  # contracts/common.md의 "서명 키"
AGENT_DEFS = ROOT / "infra/.local/e2e-agent-defs"
FAILURE_LOGS = ROOT / "infra/.local/e2e-logs"
AUDIT_LOG = "/var/log/agentgateway/audit.log"

# 다시 띄워도 주소가 바뀌지 않게 정해 둔다. 운영체제가 임시로 나눠 주는 범위보다 낮다.
API_PORT, POSTGRES_PORT, MODEL_PORT, MODEL_2_PORT, OTLP_PORT = 18000, 15432, 19201, 19211, 19202
# 컨테이너 안에서 본 주소
MODEL_URL = "http://fake-model:9201/v1"
MODEL_2_URL = "http://fake-model-2:9201/v1"
GATEWAY_URL = "http://gateway:9102/mcp"
LEDGER_URL = "http://expense-ledger:9101/mcp"

# 셸에서 받아들이는 변수. 내려받는 곳만이다. 나머지는 개발용 값이 섞이지 않게 지운다.
DOWNLOADS = {
    "POSTGRES_IMAGE",
    "PYTHON_IMAGE",
    "GATEWAY_BASE_IMAGE",
    "PACKAGE_INDEX_URL",
    "AGENTGATEWAY_DOWNLOAD_BASE",
    "BUILD_CA_FILE",
}

CALL_TOOL = """
import asyncio, json, sys
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

async def main(url, headers, tool, arguments):
    async with create_mcp_http_client(headers=headers) as http:
        transport = streamable_http_client(url, http_client=http)
        async with Client(transport, validate_tool_results=False) as client:
            result = await client.call_tool(tool, arguments)
            return {"is_error": bool(result.is_error), "content": result.structured_content,
                    "text": "".join(getattr(item, "text", "") for item in result.content)}

def reasons(error):
    if isinstance(error, BaseExceptionGroup):
        return "; ".join(reasons(item) for item in error.exceptions)
    return f"{type(error).__name__}: {error}"

try:
    answer = asyncio.run(asyncio.wait_for(main(**json.load(sys.stdin)), 30))
except Exception as error:
    answer = {"is_error": True, "content": None, "text": reasons(error)}
print(json.dumps(answer))
"""


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # 표시를 빠뜨린 시험이 make check에서 Docker를 띄우지 않게 여기서 붙인다.
    here = Path(__file__).parent
    for item in items:
        if item.path.is_relative_to(here):
            item.add_marker(pytest.mark.e2e)


@dataclass(frozen=True)
class DirectCall:
    """하네스를 거치지 않고 보낸 호출. call_id와 trace_id로 감사 기록을 찾는다."""

    call_id: str
    trace_id: str
    is_error: bool  # 거부됐거나, 연결되지 않았거나, 도구가 오류를 냈다
    content: dict[str, Any] | None
    text: str


class Stack:
    """띄워 둔 전체 구성."""

    def __init__(self) -> None:
        command = [sys.executable, str(ROOT / "infra/tools/make_secrets.py"), str(LOCAL)]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        self.private_key_file = LOCAL / "keys/tool-token.pem"
        self.model_key = f"e2e-model-key-{secrets.token_hex(12)}"

        # 구성이 읽는 이름은 .env.example에 없어도 지운다. 새 변수를 거기에 빠뜨려도 새지 않는다.
        read = "".join(
            (ROOT / name).read_text(encoding="utf-8")
            for name in ("infra/compose.yaml", "infra/compose.e2e.yaml", "infra/tools/compose.sh")
        )
        listed = (ROOT / ".env.example").read_text(encoding="utf-8")
        listed += (ROOT / "scripts/agentgateway.env").read_text(encoding="utf-8")
        ours = set(re.findall(r"^(?:# )?([A-Z][A-Z0-9_]*)=", listed, re.M))
        ours |= set(re.findall(r"\$\{(\w+)", read))
        self._shell = {
            name: value
            for name, value in os.environ.items()
            if name in DOWNLOADS or not (name in ours or name.startswith("COMPOSE_"))
        }
        self._defaults = {
            "ENV_FILE": "",
            "LOCAL_DIR": str(LOCAL),
            "API_PORT": str(API_PORT),
            "POSTGRES_PORT": str(POSTGRES_PORT),
            "E2E_FAKE_MODEL_PORT": str(MODEL_PORT),
            "E2E_FAKE_MODEL_2_PORT": str(MODEL_2_PORT),
            "E2E_FAKE_OTLP_PORT": str(OTLP_PORT),
            "E2E_AGENT_DEFS_DIR": str(AGENT_DEFS),
            "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://fake-otlp:9202/v1/traces",
            "MODEL_BASE_URL": MODEL_URL,
            "MODEL_NAME": "fake-model",
            "MODEL_API_KEY": self.model_key,
        }
        self._settings = dict(self._defaults)
        self._old_logs: dict[str, str] = {}
        self._changed = False
        self._calls_before: Counter[str] = Counter()
        self._audit_before = 0

        # 컨테이너 안에서 본 주소. set_model과 call_tool에 넣는다.
        self.model_url, self.model_2_url = MODEL_URL, MODEL_2_URL
        self.gateway_url, self.ledger_url = GATEWAY_URL, LEDGER_URL

        self.model = FakeModel(f"http://127.0.0.1:{MODEL_PORT}")
        self.model_2 = FakeModel(f"http://127.0.0.1:{MODEL_2_PORT}")
        self.otlp = FakeOtlp(f"http://127.0.0.1:{OTLP_PORT}")

    # --- 시험이 보고 부르는 것

    def api(self, user: str = "finance-01") -> ApiClient:
        return ApiClient(f"http://127.0.0.1:{API_PORT}", user)

    def tool_calls(self) -> Counter[str]:
        """이 시험이 시작된 뒤 MCP 서버가 받은 호출 수. 컨테이너를 다시 만들어도 이어서 센다."""
        return count_tool_received(self.logs("expense-ledger")) - self._calls_before

    def audit(self, session_id: str | None = None, at_least: int = 0) -> list[AuditRecord]:
        """이 시험이 시작된 뒤의 감사 기록. 응답 뒤에 쓰이므로 at_least건이 될 때까지 기다린다."""
        deadline = time.monotonic() + 15
        while True:
            records = [
                record
                for record in read_audit(self.audit_text())[self._audit_before :]
                if session_id is None or record.session_id == session_id
            ]
            if len(records) >= at_least:
                return records
            assert time.monotonic() < deadline, f"감사 기록이 {len(records)}건뿐이다"
            time.sleep(0.2)

    def audit_text(self) -> str:
        """감사 기록 파일 전부. 게이트웨이가 멈춰 있어도 읽는다."""
        archive = self._run("cp", f"gateway:{AUDIT_LOG}", "-", text=False).stdout
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            file = tar.extractfile(tar.getmembers()[0])
            assert file is not None
            return file.read().decode("utf-8")

    def logs(self, service: str) -> str:
        """서비스의 로그 전부. 설정을 바꾸느라 없앤 컨테이너의 것도 들어 있다.

        가짜 서버와 boundary-client는 로그를 남기지 않아 빈 글이다.
        find_secrets는 빈 출처를 오류로 보므로 그 넷은 따로 다룬다.
        """
        return self._old_logs.get(service, "") + self._container_logs(service)

    def services(self) -> list[str]:
        return self._run("config", "--services").stdout.split()

    def database_dump(self) -> str:
        """DB 전체를 pg_dump한 글."""
        dump = 'pg_dump --username "$POSTGRES_USER" "$POSTGRES_DB"'
        return self._run("exec", "-T", "postgres", "sh", "-c", dump).stdout

    def call_tool(
        self,
        token: str | None,
        tool: str,
        arguments: dict[str, Any],
        *,
        url: str = GATEWAY_URL,
        service: str = "boundary-client",
    ) -> DirectCall:
        """service의 컨테이너 안에서 url로 도구를 직접 부른다. token은 make_token()으로 만든다."""
        call_id, trace_id = str(uuid.uuid4()), secrets.token_hex(16)
        headers = {
            "X-Tool-Call-Id": call_id,
            "traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        # 토큰이 프로세스 목록에 남지 않게 표준 입력으로 준다.
        sent = {"url": url, "headers": headers, "tool": tool, "arguments": arguments}
        command = ["exec", "-T", service, "python", "-c", CALL_TOOL]
        answer = json.loads(self._run(*command, stdin=json.dumps(sent)).stdout)
        return DirectCall(call_id, trace_id, **answer)

    def can_connect(self, service: str, host: str, port: int) -> bool:
        """service의 컨테이너에서 host:port로 TCP 연결이 맺어지는지."""
        script = (
            f"timeout 3 bash -c 'exec 3<>/dev/tcp/{host}/{port}' 2>/dev/null && echo yes || echo no"
        )
        return self._run("exec", "-T", service, "bash", "-c", script).stdout.strip() == "yes"

    # --- 시험이 바꾸는 것. 끝나면 되돌린다

    def kill_runtime(self) -> None:
        """진입 API와 하네스의 프로세스를 SIGKILL로 죽인다."""
        self._changed = True
        self._run("kill", "--signal", "SIGKILL", "runtime")
        # kill은 신호만 보낸다. 끝날 때까지 기다리고, 이미 끝났을 때의 실패는 넘긴다.
        self._run("wait", "runtime", check=False)

    def start_runtime(self) -> None:
        self._up("runtime")

    def stop_gateway(self) -> None:
        self._changed = True
        self._run("stop", "gateway")

    def start_gateway(self) -> None:
        self._up("gateway")

    def set_model(self, base_url: str, name: str, key: str | None = None) -> None:
        """모델 설정만 바꿔 runtime을 다시 만든다. 주소는 model_url이나 model_2_url이다.

        model.base_url은 이 컴퓨터에서 본 주소라 runtime에서는 닿지 않는다.
        """
        self._configure(
            "runtime",
            MODEL_BASE_URL=base_url,
            MODEL_NAME=name,
            MODEL_API_KEY=key or self.model_key,
        )

    def use_second_model(self, name: str = "fake-model-2") -> None:
        """모델 서버를 model_2로 옮긴다."""
        self.set_model(MODEL_2_URL, name)

    def delay_tool(self, tool: str, seconds: float) -> None:
        """MCP 서버가 이 도구의 응답을 미루게 한다. tool.received는 미루기 전에 남는다."""
        self._configure("expense-ledger", TEST_DELAY_TOOL=tool, TEST_DELAY_SECONDS=str(seconds))

    def stop_delay(self) -> None:
        self._configure("expense-ledger", TEST_DELAY_TOOL="", TEST_DELAY_SECONDS="")

    def agent_def(self, agent_id: str) -> Path:
        """정의의 디렉터리. AGENTS.md와 agent.yaml을 고치면 다음 실행부터 반영된다."""
        return AGENT_DEFS / agent_id

    # --- 띄우고 되돌리는 것

    def start(self) -> None:
        self.stop()  # 앞에서 끊긴 것이 남아 있으면 지운다. 볼륨은 늘 새것이다.
        self._copy_agent_defs()
        self._run("build", "--quiet")
        self._run("up", "--detach", "--wait")

    def stop(self) -> None:
        self._run("down", "--volumes", "--remove-orphans", "--timeout", "5")

    def begin_test(self) -> None:
        self._calls_before = count_tool_received(self.logs("expense-ledger"))
        self._audit_before = len(read_audit(self.audit_text()))

    def restore(self) -> None:
        try:
            if self._changed:
                for service in ("runtime", "expense-ledger"):
                    self._configure(service, **self._defaults_of(service))
                self._up("gateway", "expense-ledger", "runtime")
                self._changed = False
        finally:
            self._copy_agent_defs()
            for fake in (self.model, self.model_2, self.otlp):
                fake.reset()

    def save_logs(self) -> None:
        shutil.rmtree(FAILURE_LOGS, ignore_errors=True)
        FAILURE_LOGS.mkdir(parents=True)
        for service in self.services():
            (FAILURE_LOGS / f"{service}.log").write_text(self.logs(service), encoding="utf-8")
        print(f"\n서비스 로그: {FAILURE_LOGS.relative_to(ROOT)}/", file=sys.stderr)

    def _defaults_of(self, service: str) -> dict[str, str]:
        prefix = {"runtime": "MODEL_", "expense-ledger": "TEST_DELAY_"}[service]
        names = [name for name in self._settings if name.startswith(prefix)]
        return {name: self._defaults.get(name, "") for name in names}

    def _configure(self, service: str, **settings: str) -> None:
        if all(self._settings.get(name, "") == value for name, value in settings.items()):
            return
        self._changed = True
        # 다시 만들면 앞선 로그가 사라진다. 더 쓰지 않게 멈춘 뒤에 옮겨 두고 컨테이너를 지운다.
        # 새 컨테이너가 뜨지 못해도 옮겨 둔 로그는 남는다.
        self._run("stop", service)
        kept = self.logs(service)
        self._run("rm", "--force", service)
        self._old_logs[service] = kept
        self._settings |= settings
        self._up(service)

    def _up(self, *services: str) -> None:
        # --no-deps가 없으면 migrate가 다시 돌고, 일부러 멈춘 서비스까지 뜬다.
        self._run("up", "--detach", "--wait", "--no-deps", *services)

    def _container_logs(self, service: str) -> str:
        command = ["logs", "--no-log-prefix", "--no-color", service]
        result = self._run(*command)
        return result.stdout + result.stderr

    def _copy_agent_defs(self) -> None:
        """두 곳의 정의를 모은다. 컨테이너에 붙어 있으므로 디렉터리 자체는 지우지 않는다."""
        AGENT_DEFS.mkdir(parents=True, exist_ok=True)
        for old in AGENT_DEFS.iterdir():
            shutil.rmtree(old) if old.is_dir() else old.unlink()
        for source in (ROOT / "packages/agent-defs", ROOT / "evals/agent-defs"):
            shutil.copytree(source, AGENT_DEFS, dirs_exist_ok=True)
        # 컨테이너의 사용자가 읽을 수 있어야 한다.
        for path in [AGENT_DEFS, *AGENT_DEFS.rglob("*")]:
            path.chmod(0o755 if path.is_dir() else 0o644)

    def _run(
        self, *args: str, stdin: str | None = None, text: bool = True, check: bool = True
    ) -> subprocess.CompletedProcess[Any]:
        files = ["-p", PROJECT, "-f", "infra/compose.e2e.yaml"]
        result = subprocess.run(
            [str(ROOT / "infra/tools/compose.sh"), *files, *args],
            env=self._shell | self._settings,
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            capture_output=True,
            text=text,
            timeout=900,
        )
        if check and result.returncode != 0:
            problem = result.stderr if text else result.stderr.decode("utf-8", "replace")
            raise RuntimeError(f"docker compose {args[0]}이(가) 실패했다\n{problem[-3000:]}")
        return result


@pytest.fixture(scope="session")
def running_stack(request: pytest.FixtureRequest) -> Iterator[Stack]:
    stack = Stack()
    os.environ[KEY_FILE_VARIABLE] = str(stack.private_key_file)
    started = False
    try:
        stack.start()
        started = True
        yield stack
    finally:
        try:
            if not started or request.session.testsfailed:
                stack.save_logs()
        finally:
            stack.stop()


@pytest.fixture
def stack(running_stack: Stack) -> Iterator[Stack]:
    """띄워 둔 전체 구성. 시험이 끝나면 처음 상태로 되돌린다."""
    running_stack.begin_test()
    try:
        yield running_stack
    finally:
        running_stack.restore()
