"""종단 시험의 공용 도구. 시험 구성(infra/compose.e2e.yaml)을 띄우고, 시험마다 처음 상태로 되돌린다.

시험은 픽스처 `stack` 하나를 받아 쓴다. 컨테이너와 DB는 한 번 띄워 함께 쓰므로 세션 ID로 자기 것을
고른다. 바꾼 설정, 에이전트 정의, 컨텍스트 패키지, 각본, 멈춘 서비스는 시험이 끝나면 되돌아간다.
전용 신청을 받은 시험 뒤에는 다음 시험이 시작할 때 원장을 처음으로 되돌린다(M3).

구성은 둘이고 E2E_STAGE가 고른다(aiagenthub_evals.parts). 단계 1에서는 요청에 적은 이름이 신원이고,
단계 2에서는 Keycloak에 로그인한 토큰이 신원이다. 시험은 어느 쪽이든 사람의 이름만 준다. 신원을 얻는
곳은 Stack._login 하나다.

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
from collections.abc import Callable, Generator, Iterator, Mapping
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
import yaml
from aiagenthub_context import load_packages
from aiagenthub_evals import ledger
from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.approvals import ApprovalDesk, ApprovalRecord, read_approval_records
from aiagenthub_evals.audit import AuditRecord, read_audit
from aiagenthub_evals.browser import Browsers
from aiagenthub_evals.console_tap import READ, Received, read_received
from aiagenthub_evals.decisions import Decision, read_decisions
from aiagenthub_evals.fake_model import FakeModel
from aiagenthub_evals.fake_otlp import FakeOtlp
from aiagenthub_evals.keycloak import Keycloak
from aiagenthub_evals.logs import count_tool_received, log_events
from aiagenthub_evals.other_site import OtherSite, other_site
from aiagenthub_evals.parts import BOTH_STAGES, STAGE1_ONLY, STAGE2_ONLY, STAGES, part_of, runs_in
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER, TRANSFER_TOOL
from aiagenthub_evals.scenarios import query as metric_query
from aiagenthub_evals.scenarios_m3 import ITEM, QUARTER, UNKNOWN_USER
from aiagenthub_evals.secret import Secret, bearer, dump_json, reveal
from aiagenthub_evals.tokens import KEY_FILE_VARIABLE, make_token, use_identities
from aiagenthub_evals.transfer_trail import Trail, trail_of
from playwright.sync_api import Browser, Error, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "aiagenthub-e2e"
# 구성마다 비밀을 두는 자리(contracts/common.md의 "서명 키")와 정책의 자료
LOCAL = {1: ROOT / "infra/.local/test-keys", 2: ROOT / "infra/.local/test-keys-stage2"}
POLICY_SOURCE = {1: "data", 2: "data-token"}
AGENT_DEFS = ROOT / "infra/.local/e2e-agent-defs"
FAILURE_LOGS = ROOT / "infra/.local/e2e-logs"
AUDIT_LOG = "/var/log/agentgateway/audit.log"
DECISION_LOG = "/var/log/contract-check/decisions.jsonl"
APPROVAL_LOG = "/var/log/approvals/approvals.jsonl"
# 쓰지 못하게 할 수 있는 기록. 서비스와 그 기록 파일이다(AC-M3-15).
RECORDS = {"contract-check": DECISION_LOG, "approvals": APPROVAL_LOG}
# 읽지 못하게 할 수 있는 기록. 처리 기록(승인 창구)이 읽는 셋이고, 값은 기록을 쓰는 쪽의 파일과
# 그때의 권한이다. 쓰는 것은 막지 않는다. 승인 창구는 판정 기록과 자기 기록을 주인으로, 감사
# 기록을 그룹으로 읽는다(infra/images/gateway.Dockerfile).
HIDDEN_RECORDS = {
    "gateway": (AUDIT_LOG, "600"),
    "contract-check": (DECISION_LOG, "200"),
    "approvals": (APPROVAL_LOG, "200"),
}
WRITER = "expense-ledger-writer"
CONTEXT_PACKAGES = ROOT / "infra/.local/e2e-context-packages"
PACKAGE = "finance-budget"
# 컨텍스트 패키지를 시작할 때 한 번 읽는 서비스
READERS = ("expense-ledger", WRITER, "contract-check", "runtime")
# 시험이 멈추거나 죽이거나 다시 띄울 수 있는 서비스. 먼저 떠야 하는 것부터 적는다.
RESTORED = (
    "postgres",
    "expense-ledger",
    WRITER,
    "opa",
    "contract-check",
    "approvals",
    "gateway",
    "runtime",
)
# 단계 2에만 있는 것
RESTORED_STAGE2 = (*RESTORED, "api-hop", "console")
# DB에 이어 두고 쓰는 서비스. DB가 돌아오면 새로 이어지게 다시 띄운다.
DATABASE_USERS = ("expense-ledger", WRITER, "runtime")
# 서비스마다 시험이 바꾸는 환경 변수의 머리. 시험이 끝나면 처음 값으로 되돌린다.
CONFIGURED = {"runtime": "MODEL_", "expense-ledger": "TEST_DELAY_", WRITER: "TEST_WRITER_"}
# 정책 엔진이 읽는 자료의 사본. 시험이 한도를 고칠 때 저장소의 것을 건드리지 않는다(AC-M3-05).
POLICY_DATA = ROOT / "infra/.local/e2e-policy-data"
POLICY_DATA_FILE = "aiagenthub/org/data.json"

# 다시 띄워도 주소가 바뀌지 않게 정해 둔다. 운영체제가 임시로 나눠 주는 범위보다 낮다.
API_PORT, POSTGRES_PORT, MODEL_PORT, MODEL_2_PORT, OTLP_PORT = 18000, 15432, 19201, 19211, 19202
APPROVALS_PORT = 18010
KEYCLOAK_PORT = 18081  # 토큰의 발급자에 들어간다
# 단계 2의 콘솔을 여는 포트. 로그인한 뒤 돌아올 주소에 들어가 영역과 로그인하는 도우미도 함께 쓴다.
CONSOLE_PORT = 18020
# 시험에만 쓰는 이름. 영역에는 정책이 아는 사람과 ops-han만 있어 단계 2에서는 띄우기 전에 더한다.
TEST_PEOPLE: dict[str, list[str]] = {
    "finance-01": [],
    "finance-02": [],
    "ops-01": ["session_operator"],
    UNKNOWN_USER: [],
    "nobody-41": [],
}
# 컨테이너 안에서 본 주소
MODEL_URL = "http://fake-model:9201/v1"
MODEL_2_URL = "http://fake-model-2:9201/v1"
GATEWAY_URL = "http://gateway:9102/mcp"
LEDGER_URL = "http://expense-ledger:9101/mcp"

# 이 구성을 고르는 docker compose의 공통 옵션
FILES = ("-p", PROJECT, "-f", "infra/compose.e2e.yaml")
# 콘솔과 서비스 사이에 요청을 적어 두는 중계를 끼울 때 덧붙이는 것
TAP_FILES = ("-f", "evals/e2e/browser/console-tap.compose.yaml")
# 클라우드 세션에 미리 깔린 Chromium. 거기서는 내려받는 곳(cdn.playwright.dev)이 막혀 있다.
PREINSTALLED_CHROMIUM = Path("/opt/pw-browsers/chromium")

# compose 명령 하나를 기다리는 시간. 이미지를 처음 만드는 때를 덮는다.
COMPOSE_TIMEOUT_SECONDS = 900

# 셸에서 받아들이는 변수. 내려받는 곳만이다. 나머지는 개발용 값이 섞이지 않게 지운다.
DOWNLOADS = {
    "POSTGRES_IMAGE",
    "PYTHON_IMAGE",
    "GATEWAY_BASE_IMAGE",
    "PACKAGE_INDEX_URL",
    "AGENTGATEWAY_DOWNLOAD_BASE",
    "OPA_BASE_IMAGE",
    "OPA_DOWNLOAD_BASE",
    "KEYCLOAK_IMAGE",
    "OPENBAO_IMAGE",
    "NODE_IMAGE",
    "NPM_REGISTRY_URL",
    "BUILD_CA_FILE",
}

# 금고의 컨테이너 안에서 루트 토큰으로 bao를 부른다. 토큰은 파일에서 읽어 인자에 남지 않는다.
BAO = (
    "BAO_TOKEN=$(cat /run/secrets/vault-root-token) BAO_ADDR=http://127.0.0.1:8200"
    ' && export BAO_TOKEN BAO_ADDR && exec bao "$@"'
)
# 금고가 비밀번호를 내주는 원장의 역할. DB의 역할은 -를 _로 바꾼 것이다.
VAULT_ROLES = ("ledger-reader", "ledger-intake", "ledger-writer")

CALL_TOOL = """
import asyncio, json, sys, time
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

async def main(url, headers, tool, arguments):
    async with create_mcp_http_client(headers=headers) as http:
        transport = streamable_http_client(url, http_client=http)
        async with Client(transport, validate_tool_results=False) as client:
            started = time.perf_counter()
            result = await client.call_tool(tool, arguments)
            seconds = time.perf_counter() - started
            return {"seconds": seconds, "is_error": bool(result.is_error),
                    "content": result.structured_content,
                    "text": "".join(getattr(item, "text", "") for item in result.content)}

def reasons(error):
    if isinstance(error, BaseExceptionGroup):
        return "; ".join(reasons(item) for item in error.exceptions)
    return f"{type(error).__name__}: {error}"

try:
    answer = asyncio.run(asyncio.wait_for(main(**json.load(sys.stdin)), 30))
except Exception as error:
    answer = {"seconds": None, "is_error": True, "content": None, "text": reasons(error)}
print(json.dumps(answer))
"""

# MCP 클라이언트가 만들지 못하는 요청. 옛 방식으로 세션을 열고 tools/call의 본문을 글 그대로 싣는다.
SEND_BODY = """
import json, sys
import httpx

given = json.load(sys.stdin)
version = "2025-06-18"
headers = given["headers"] | {
    "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
opening = {"protocolVersion": version, "capabilities": {},
           "clientInfo": {"name": "e2e", "version": "1"}}
with httpx.Client(trust_env=False, timeout=30) as http:
    def post(content):
        return http.post(given["url"], headers=headers, content=content)
    opened = post(json.dumps(
        {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": opening}))
    opened.raise_for_status()
    headers |= {"Mcp-Session-Id": opened.headers["mcp-session-id"],
                "MCP-Protocol-Version": version}
    post(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})).raise_for_status()
    answer = post(given["body"].encode())
print(json.dumps({"status": answer.status_code, "body": answer.text}))
"""


# 정책 엔진에 물어 판정에 쓴 자료의 방식을 읽는다. 승인 창구의 자리에서 부른다.
ASK_POLICY = """
import json, os, urllib.request
body = json.dumps({"input": {"rule": "list", "subject": {"id": "nobody"}}}).encode()
url = "http://opa:8181/v1/data/aiagenthub/transfer/list"
sent = urllib.request.Request(url, body, {"Content-Type": "application/json"})
print(json.load(urllib.request.urlopen(sent, timeout=5))["result"].get("identity_source"))
"""


def chosen_stage() -> str:
    return os.environ.get("E2E_STAGE") or "1"


def pytest_configure(config: pytest.Config) -> None:
    for name, meaning in (
        (STAGE1_ONLY, "단계 1의 구성에서만 도는 종단 시험"),
        (STAGE2_ONLY, "단계 2의 구성(로그인과 금고)에서만 도는 종단 시험"),
        (BOTH_STAGES, "make e2e가 두 구성에서 모두 돌리는 종단 시험"),
    ):
        config.addinivalue_line("markers", f"{name}: {meaning}")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # 표시를 빠뜨린 시험이 make check에서 Docker를 띄우지 않게 여기서 붙인다.
    here = Path(__file__).parent
    ours = [item for item in items if item.path.is_relative_to(here)]
    for item in ours:
        item.add_marker(pytest.mark.e2e)
    try:
        mine = [i for i in ours if runs_in({m.name for m in i.iter_markers()}, chosen_stage())]
        if part := os.environ.get("E2E_PART"):
            mine, _ = part_of(mine, part)
    except ValueError as error:
        raise pytest.UsageError(str(error)) from None
    kept = set(mine)
    others = [item for item in ours if item not in kept]
    config.hook.pytest_deselected(items=others)
    left_out = set(others)
    items[:] = [item for item in items if item not in left_out]


@dataclass(frozen=True)
class DirectCall:
    """하네스를 거치지 않고 보낸 호출. call_id와 trace_id로 감사 기록을 찾는다."""

    call_id: str
    trace_id: str
    is_error: bool  # 거부됐거나, 연결되지 않았거나, 도구가 오류를 냈다
    content: dict[str, Any] | None
    text: str
    seconds: float | None  # tools/call을 보내고 답을 받기까지. 연결을 여는 시간은 들지 않는다


@dataclass(frozen=True)
class RawCall:
    """본문을 글 그대로 보낸 호출의 HTTP 응답."""

    call_id: str
    trace_id: str
    status: int
    body: str

    @property
    def result(self) -> dict[str, Any]:
        """JSON-RPC의 result. isError와 structuredContent가 여기에 있다."""
        lines = [
            line.removeprefix("data:") for line in self.body.split("\n") if line.startswith("data:")
        ]
        messages = [json.loads(line) for line in lines if line.strip()] or [json.loads(self.body)]
        [answer] = [message for message in messages if "result" in message]
        return answer["result"]

    @property
    def text(self) -> str:
        """결과에 든 글. 경계가 거부한 호출이면 거부의 글이다. DirectCall.text와 같은 자리다."""
        content = self.result.get("content") or []
        return "".join(item.get("text", "") for item in content if isinstance(item, dict))


class Stack:
    """띄워 둔 전체 구성. stage가 2면 Keycloak의 로그인과 OpenBao의 금고를 붙인 구성이다."""

    stage = 1
    vault_roles = VAULT_ROLES

    def __init__(self, stage: int = 1) -> None:
        self.stage = stage
        self.local = LOCAL[stage]
        command = [sys.executable, str(ROOT / "infra/tools/make_secrets.py")]
        command += [*(["--stage2"] if stage == 2 else []), str(self.local)]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        self.private_key_file = self.local / "keys/tool-token.pem"
        self.model_key = Secret(f"e2e-model-key-{secrets.token_hex(12)}")

        # 구성이 읽는 이름은 .env.example에 없어도 지운다. 새 변수를 거기에 빠뜨려도 새지 않는다.
        read = "".join(
            (ROOT / name).read_text(encoding="utf-8")
            for name in (
                "infra/compose.yaml",
                "infra/compose.stage2.yaml",
                "infra/compose.e2e.yaml",
                "infra/tools/compose.sh",
            )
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
        self._defaults: dict[str, str | Secret] = {
            "ENV_FILE": "",
            "LOCAL_DIR": str(self.local),
            "KEYCLOAK_PORT": str(KEYCLOAK_PORT),
            "CONSOLE_PORT": str(CONSOLE_PORT),
            "API_PORT": str(API_PORT),
            "POSTGRES_PORT": str(POSTGRES_PORT),
            "E2E_FAKE_MODEL_PORT": str(MODEL_PORT),
            "E2E_FAKE_MODEL_2_PORT": str(MODEL_2_PORT),
            "E2E_FAKE_OTLP_PORT": str(OTLP_PORT),
            "E2E_APPROVALS_PORT": str(APPROVALS_PORT),
            "E2E_AGENT_DEFS_DIR": str(AGENT_DEFS),
            "CONTEXT_PACKAGES_DIR": str(CONTEXT_PACKAGES),
            "E2E_POLICY_DATA_DIR": str(POLICY_DATA),
            "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://fake-otlp:9202/v1/traces",
            "MODEL_BASE_URL": MODEL_URL,
            "MODEL_NAME": "fake-model",
            "MODEL_API_KEY": self.model_key,
        }
        self._settings = dict(self._defaults)
        self._old_logs: dict[str, str] = {}
        self._changed = False
        self._database_stopped = False
        self._policy_changed = False
        self._calls_before: Counter[str] = Counter()
        self._audit_before = 0
        self._decisions_before = 0
        self._approvals_before = 0
        self._transfers_received = 0
        self._blocked: set[str] = set()
        self._hidden: dict[str, str] = {}  # 읽지 못하게 한 기록의 처음 권한
        self._tapped = False
        self.restored = RESTORED_STAGE2 if stage == 2 else RESTORED
        # 금고가 이 구성에서 내준 비밀번호와 서비스 토큰 전부. 바뀌기 전의 것도 들어 있다.
        self.vault_passwords_issued: list[Secret] = []
        self.vault_tokens_issued: list[Secret] = []

        # 컨테이너 안에서 본 주소. set_model과 call_tool에 넣는다.
        self.model_url, self.model_2_url = MODEL_URL, MODEL_2_URL
        self.gateway_url, self.ledger_url = GATEWAY_URL, LEDGER_URL
        self.api_url = f"http://127.0.0.1:{API_PORT}"  # 이 컴퓨터에서 본 진입 API
        self.console_url = f"http://localhost:{CONSOLE_PORT}"  # 단계 2에만 떠 있다

        self.model = FakeModel(f"http://127.0.0.1:{MODEL_PORT}")
        self.model_2 = FakeModel(f"http://127.0.0.1:{MODEL_2_PORT}")
        self.otlp = FakeOtlp(f"http://127.0.0.1:{OTLP_PORT}")
        # 승인 창구. 승인권자의 이름은 부를 때마다 준다: stack.desk.approve("lead-park", 번호)
        self._keycloak = self._prepare_people() if stage == 2 else None
        self.desk = ApprovalDesk(f"http://127.0.0.1:{APPROVALS_PORT}", self._login("desk"))
        # 직접 보내는 도구 토큰의 역할과 부서도 같은 로그인에서 온다.
        use_identities(None if self._keycloak is None else self._keycloak.claims)

    # --- 시험이 보고 부르는 것

    def api(
        self,
        user: str | None = "finance-01",
        headers: Mapping[str, str | Secret] | None = None,
    ) -> ApiClient:
        """user의 신원으로 부르는 진입 API. None이면 신원을 싣지 않는다. headers는 더 싣는다."""
        return ApiClient(self.api_url, user, self._login("chat"), headers)

    @property
    def keycloak(self) -> Keycloak:
        """로그인 서버. 단계 2에만 있다. change()로 바꾼 사용자는 시험이 끝나면 되돌아간다."""
        assert self._keycloak is not None, "단계 1의 구성에는 로그인 서버가 없다"
        return self._keycloak

    @property
    def operator(self) -> str:
        """남의 세션을 재개하는 운영자. 단계 2에서는 PRD의 ops-han이다."""
        return "ops-han" if self.stage == 2 else "ops-01"

    def reason_for_unknown(self, reason: str) -> str:
        """정책의 자료에 없는 UNKNOWN_USER가 거부되는 사유. reason은 역할이 없는 사람의 것이다.

        단계 2의 자료에는 사람의 목록이 없다. 로그인했으면 역할과 부서가 없는 사람일 뿐이다.
        """
        return reason if self.stage == 2 else "not_permitted"

    @property
    def no_identity(self) -> tuple[int, str]:
        """로그인 토큰이 아닌 토큰(도구 토큰)을 승인 창구에 냈을 때의 상태와 code."""
        return 401, "invalid_token" if self.stage == 2 else "missing_identity"

    def policy_source(self) -> str:
        """띄운 정책 엔진이 역할과 부서를 읽는 곳. token이나 policy_data다."""
        return self._run("exec", "-T", "approvals", "python", "-c", ASK_POLICY).stdout.strip()

    def sessions(self) -> list[dict[str, Any]]:
        """저장된 대화 전부(app.sessions의 줄). 만든 순서다. created_by가 만든 사람이다."""
        return json.loads(
            self._psql(
                "SELECT coalesce(jsonb_agg(s ORDER BY created_at), '[]') FROM app.sessions s"
            )
        )

    def runs(self, session_id: str | None = None) -> list[dict[str, Any]]:
        """저장된 실행(app.runs의 줄). 시작한 순서다. session_id를 주면 그 대화의 것만.

        subject가 질문한 사람, requested_by가 실행을 요청한 사람이다.
        """
        rows = json.loads(
            self._psql("SELECT coalesce(jsonb_agg(r ORDER BY started_at), '[]') FROM app.runs r")
        )
        return [row for row in rows if session_id is None or row["session_id"] == session_id]

    def forget_sessions(self) -> None:
        """대화를 모두 지운다. 목록에 앞의 시험의 것이 남지 않는다. 도는 실행이 없을 때만 부른다."""
        assert all(run["status"] != "running" for run in self.runs()), "도는 실행이 있다"
        self._psql("TRUNCATE app.sessions, app.runs, app.events")

    def received(self, to: str | None = None) -> list[Received]:
        """tap_console() 뒤에 콘솔이 서비스로 넘긴 요청. to는 api, desk, keycloak 가운데 하나다."""
        assert self._tapped, "tap_console()을 먼저 부른다"
        command = ("exec", "-T", "console-tap", "python", "-c", READ)
        found = read_received(Secret(self._run(*TAP_FILES, *command).stdout))
        return [received for received in found if to is None or received.to == to]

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
        return self._file("gateway", AUDIT_LOG)

    def decisions(self, session_id: str | None = None) -> list[Decision]:
        """이 시험이 시작된 뒤의 판정 기록. 감사 기록과 달리 답하기 전에 쓰이므로 기다리지 않는다.

        감사 기록과는 decisions_of(record.call_id, ...)로 잇는다.
        """
        return [
            decision
            for decision in read_decisions(self.decision_text())[self._decisions_before :]
            if session_id is None or decision.session_id == session_id
        ]

    def decision_text(self) -> str:
        """판정 기록 파일 전부. 검사 서비스가 멈춰 있어도 읽는다."""
        return self._file("contract-check", self._record_path("contract-check"))

    def context_packages(self) -> list[dict[str, Any]]:
        """app.context_packages의 줄. version, package_id, content, recorded_at.

        시험마다 비우지 않는다. 앞의 시험이 남긴 판도 들어 있다.
        """
        query = (
            "SELECT coalesce(jsonb_agg(p ORDER BY recorded_at), '[]') FROM app.context_packages p"
        )
        return json.loads(self._psql(query))

    # --- 원장과 신청(M3). 모두 저장소에서 바로 읽는다. 도구 호출과 감사 기록을 남기지 않는다

    def cell(
        self, department: str, expense_item: str = ITEM, quarter: str = QUARTER
    ) -> ledger.Cell:
        """원장의 한 칸의 지금 값. 편성(allocated), 집행, 약정과 가용 잔액(available).

        기본은 국내출장비 2026-Q4다. PRD 4.6절의 값과 견준다. 없는 칸이면 LookupError다.
        """
        scope = {"department": department, "expense_item": expense_item, "quarter": quarter}
        return ledger.read_cell(self._psql(ledger.CELL_QUERY, **scope))

    def transfer_requests(self, session_id: str | None = None) -> list[dict[str, Any]]:
        """신청 줄(ledger.transfer_requests). 접수한 순서다. session_id를 주면 그 세션의 것만.

        열 그대로에 applied(전용의 줄이 있는가)를 더했다. 시험이 시작할 때는 비어 있다.
        """
        rows = ledger.read_rows(self._psql(ledger.REQUESTS_QUERY))
        return [row for row in rows if session_id is None or row["session_id"] == session_id]

    def transfer_request(self, request_id: str) -> dict[str, Any]:
        """신청 번호의 신청 줄. 없으면 LookupError다."""
        found = [row for row in self.transfer_requests() if row["request_id"] == request_id]
        if not found:
            raise LookupError(f"그런 신청이 없다: {request_id}")
        return found[0]

    def executions(self, request_id: str | None = None) -> int:
        """실행 횟수. 원장에 반영된 전용(ledger.transfers의 줄)의 수다.

        request_id를 주면 그 신청의 것만 센다. DB가 신청 하나에 줄 하나만 받으므로 0이나 1이다.
        """
        rows = ledger.read_rows(self._psql(ledger.TRANSFERS_QUERY))
        return sum(request_id is None or row["request_id"] == request_id for row in rows)

    def reset_ledger(self) -> None:
        """신청과 전용을 모두 지워 처음의 원장으로 되돌린다(contracts/db/README.md의 명령).

        전용 신청을 받은 시험 뒤에는 다음 시험이 시작할 때 저절로 불린다. 시험 가운데에서 처음의
        원장이 다시 필요할 때 직접 부른다.
        """
        reset = ["python", "-m", "aiagenthub_db.reset_transfers"]
        self._run("run", "--rm", "--no-deps", "-T", "migrate", *reset)

    def metric(self, name: str = "잔액", **scope: Any) -> int:
        """시맨틱 조회 도구로 읽은 지표의 값. 기본은 영업본부 2026년 하반기 출장비의 가용 잔액이다.

        여러 칸의 합은 이것으로 본다(본부 안의 전용으로 바뀌지 않는 19,150,000). scope는
        scenarios.query의 인자다. 게이트웨이를 거치므로 감사 기록과 tool_calls()에 한 건씩 남는다.
        """
        asked = metric_query(name, **scope)
        # 시험용 에이전트에게는 이 도구가 허용돼 있지 않아 시연 에이전트의 신원으로 묻는다.
        answer = self.call_tool(make_token(), asked["tool"], asked["arguments"])
        assert not answer.is_error and answer.content is not None, answer.text
        return answer.content["value"]

    def approval_records(self, request_id: str | None = None) -> list[ApprovalRecord]:
        """이 시험이 시작된 뒤의 승인 창구의 기록. request_id를 주면 그 신청의 것만.

        attempt는 실행 서비스를 부르기 전에 쓰이므로 승인 창구가 답한 뒤에는 기다리지 않아도 있다.
        """
        records = read_approval_records(self.approval_text())[self._approvals_before :]
        return [r for r in records if request_id is None or r.request_id == request_id]

    def approval_text(self) -> str:
        """승인 창구의 기록 파일 전부. 승인 창구가 멈췄거나 기록을 막아 둔 동안에도 읽는다."""
        return self._file("approvals", self._record_path("approvals"))

    def trail(self, request_id: str) -> Trail:
        """신청 번호로 기록 넷과 스팬을 잇는다. trail.problems()가 비어 있으면 빠진 데가 없다.

        감사 기록은 응답 뒤에 쓰이므로 그 신청의 줄이 나타날 때까지 기다린다. 스팬은 이 시험에서
        하네스가 보낸 것만 있다. 직접 보낸 신청(request_transfer)에는 스팬이 없다.
        """
        request = self.transfer_request(request_id)
        deadline = time.monotonic() + 15
        while True:
            audit = read_audit(self.audit_text())
            if any(record.call_id == request["call_id"] for record in audit):
                break
            if time.monotonic() > deadline:
                break  # 없는 채로 돌려준다. problems()가 알린다.
            time.sleep(0.2)
        return trail_of(
            request,
            audit=audit,
            decisions=read_decisions(self.decision_text()),
            approvals=read_approval_records(self.approval_text()),
            spans=self.otlp.spans(request["session_id"]),
        )

    def recall_package(self, version: str) -> str:
        """판으로 그때의 패키지 내용을 되찾는다. contracts/db/README.md의 명령을 그대로 부른다.

        그 판이 없거나 내용이 판과 다르면 RuntimeError다.
        """
        command = ["python", "-m", "aiagenthub_db.context_package", version]
        # 내용의 SHA-256이 판이므로 줄 바꿈이 바뀌지 않게 바이트로 받는다.
        return self._run("exec", "-T", "runtime", *command, text=False).stdout.decode("utf-8")

    def bao(self, *command: str, stdin: Secret | None = None) -> str:
        """금고의 명령을 부른 출력. 비밀이 들어 있을 수 있어 받은 자리에서 감싼다."""
        return self._run(
            "exec", "-T", "openbao", "sh", "-c", BAO, "sh", *command, stdin=stdin
        ).stdout

    def vault_password(self, role: str) -> Secret:
        """원장의 역할의 지금 비밀번호. 서비스가 읽는 경로를 루트 토큰으로 읽는다."""
        return Secret(self.bao("read", "-field=password", f"database/static-creds/{role}").strip())

    def rotate_password(self, role: str) -> None:
        """비밀번호를 바꾼다. 되돌릴 것이 없다. 띄울 때도 금고가 이렇게 바꾼 값이다."""
        self._call("vault.sh", "rotate", role, *FILES)
        self.vault_passwords_issued.append(self.vault_password(role))

    def remember_vault(self) -> None:
        """금고를 새로 준비한 뒤에 부른다. 그때 내준 비밀번호와 서비스 토큰을 적어 둔다."""
        self.vault_passwords_issued += [self.vault_password(role) for role in VAULT_ROLES]
        for path in sorted((self.local / "vault").glob("*.token")):
            self.vault_tokens_issued.append(Secret(path.read_text(encoding="ascii").strip()))

    def environment(self, service: str) -> Secret:
        """서비스의 컨테이너에 준 환경 변수. 비밀을 찾을 때 쓴다. 값이 그대로 들어 있다."""
        return Secret(self._run("exec", "-T", service, "env").stdout)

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
        token: Secret | None,
        tool: str,
        arguments: dict[str, Any],
        *,
        url: str = GATEWAY_URL,
        service: str = "boundary-client",
        step_id: str | None = None,
        repeated: Mapping[str, str] | None = None,
    ) -> DirectCall:
        """service의 컨테이너 안에서 url로 도구를 직접 부른다. token은 make_token()으로 만든다.

        Secret으로 감싸지 않은 토큰은 받지 않는다. 토큰을 꺼낸 자리의 형이 Any이면 감싸는 것을
        잊어도 ty가 잡지 못한다. 그때 받은 글을 찍지 않게 자기 프레임을 숨긴다.

        step_id는 접수 키(X-Tool-Step-Id)다. 주지 않으면 호출마다 새 값이다. 같은 단계의 재호출을
        만들려면 같은 세션의 토큰과 같은 step_id로 두 번 부른다.
        repeated의 헤더는 이미 있는 것을 덮지 않고 뒤에 한 번 더 싣는다.
        """
        __tracebackhide__ = _unwrapped(token)
        call_id, trace_id, headers = self._call_headers(token, step_id)
        lines = [*headers.items(), *(repeated or {}).items()]
        # 토큰이 프로세스 목록에 남지 않게 표준 입력으로 준다.
        sent = {"url": url, "headers": lines, "tool": tool, "arguments": arguments}
        command = ["exec", "-T", service, "python", "-c", CALL_TOOL]
        answer = json.loads(self._run(*command, stdin=dump_json(sent)).stdout)
        return DirectCall(call_id, trace_id, **answer)

    def request_transfer(
        self,
        agent: str = "expense-tester",
        user: str = REQUESTER,
        *,
        session_id: str | None = None,
        step_id: str | None = None,
        **changes: Any,
    ) -> DirectCall:
        """agent와 user의 신원으로 게이트웨이에 전용 신청을 직접 보낸다.

        바꾸지 않으면 AC-M2-10의 (가)다. 한두 항목만 바꿔 다른 경우를 만든다.
        user는 정책이 신청을 받아 주는 사람이다(packages/policy/data의 재무 담당). 다른 사람이면
        정책이 거부한다. 통과하면 신청 줄 하나가 접수된다(M3). 원장의 값은 바뀌지 않는다.
        session_id와 step_id를 둘 다 같게 주어 다시 부르면 같은 단계의 재호출이다. 있던 신청의
        번호가 돌아오고 줄은 늘지 않는다. 주지 않으면 부를 때마다 새 세션의 새 신청이다.
        """
        token = make_token(agent=agent, user=user, session_id=session_id)
        return self.call_tool(token, TRANSFER_TOOL, {**TRANSFER, **changes}, step_id=step_id)

    def send_arguments(self, token: Secret, tool: str, arguments: str) -> RawCall:
        """도구 입력을 JSON의 글 그대로 게이트웨이에 보낸다. 같은 키가 두 번 든 입력에 쓴다.

        MCP 서버가 어느 값으로 실행했는지는 전용 신청으로는 볼 수 없다. 받은 값이 결과에 드러나는
        조회 도구에 같은 꼴을 보내 result로 본다.
        """
        __tracebackhide__ = _unwrapped(token)
        call_id, trace_id, headers = self._call_headers(token)
        head = '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": '
        body = f'{head}{{"name": {json.dumps(tool)}, "arguments": {arguments}}}}}'
        sent = {"url": GATEWAY_URL, "headers": headers, "body": body}
        command = ["exec", "-T", "boundary-client", "python", "-c", SEND_BODY]
        answer = json.loads(self._run(*command, stdin=dump_json(sent)).stdout)
        return RawCall(call_id, trace_id, **answer)

    def can_connect(self, service: str, host: str, port: int) -> bool:
        """service의 컨테이너에서 host:port로 TCP 연결이 맺어지는지."""
        script = (
            f"timeout 3 bash -c 'exec 3<>/dev/tcp/{host}/{port}' 2>/dev/null && echo yes || echo no"
        )
        return self._run("exec", "-T", service, "bash", "-c", script).stdout.strip() == "yes"

    def address(self, service: str, network: str = "tools") -> str:
        """서비스의 컨테이너가 그 네트워크에서 받은 주소."""
        container = self._run("ps", "--quiet", service).stdout.strip()
        assert container, f"{service}의 컨테이너가 떠 있지 않다"
        inspected = subprocess.run(
            ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(inspected.stdout)[f"{PROJECT}_{network}"]["IPAddress"]

    # --- 시험이 바꾸는 것. 끝나면 되돌린다

    def swap_addresses(self) -> None:
        """원장 MCP 서버와 검사 서비스가 tools 네트워크에서 서로의 주소를 받게 다시 띄운다.

        Docker는 멈춘 컨테이너의 주소를 내놓고, 뜨는 컨테이너에 비어 있는 가장 낮은 주소를 준다.
        둘을 멈추고 높은 주소를 쓰던 쪽부터 띄우면 맞바뀐다. 여러 서비스를 한꺼번에 다시 띄울 때
        (reload_context) 뜨는 순서에 따라 저절로 나는 일을 일부러 만드는 것이다.
        바뀐 주소는 되돌리지 않는다. 이름으로 찾는 쪽에는 다를 것이 없다.
        """
        pair = ("expense-ledger", "contract-check")
        before = {service: self.address(service) for service in pair}
        self._changed = True
        self._run("stop", *pair)
        for service in sorted(pair, key=lambda service: _address_order(before[service]))[::-1]:
            # compose start는 기대는 migrate까지 다시 돌린다. 단계 2에서는 금고가 바꾼 DB의
            # 비밀번호가 처음 값으로 되돌아가 원장이 모두 멈춘다.
            self._up(service)
        after = {service: self.address(service) for service in pair}
        swapped = {
            "expense-ledger": before["contract-check"],
            "contract-check": before["expense-ledger"],
        }
        assert after == swapped, f"주소가 맞바뀌지 않았다: {before} -> {after}"

    def kill_runtime(self) -> None:
        """진입 API와 하네스의 프로세스를 SIGKILL로 죽인다."""
        self.kill_service("runtime")

    def kill_service(self, service: str) -> None:
        """되돌릴 수 있는(restored) 서비스를 SIGKILL로 죽인다. start_service로 다시 띄운다.

        죽일 때는 잠들어 기다리지 않고 wait_for_event로 잡는다.
        """
        assert service in self.restored, f"되돌리지 못하는 서비스다: {service}"
        self._changed = True
        if service == "postgres":
            self._database_stopped = True
        self._run("kill", "--signal", "SIGKILL", service)
        # kill은 신호만 보낸다. 끝날 때까지 기다리고, 이미 끝났을 때의 실패는 넘긴다.
        self._run("wait", service, check=False)

    def wait_for_event(
        self,
        service: str,
        event: str,
        seconds: float = 30,
        *,
        after: dict[str, Any] | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        """서비스의 지금 컨테이너가 이 이벤트의 로그를 남길 때까지 기다려 그 줄을 준다.

        fields를 주면 그 값이 같은 줄만 본다. 예: wait_for_event(WRITER, "test_pause.waiting",
        point="before_commit"). 컨테이너를 다시 만들면(pause_writer, 설정을 바꾼 것) 로그가
        비지만, kill_service 뒤의 start_service는 같은 컨테이너라 죽기 전의 줄이 남아 있다.
        같은 이벤트를 다시 기다릴 때는 앞서 받은 줄을 after로 준다. 그 줄 뒤의 것만 본다.
        """
        deadline = time.monotonic() + seconds
        while True:
            lines = log_events(self._container_logs(service), event)
            if after is not None:
                assert after in lines, f"{service}의 로그에 after의 줄이 없다"
                lines = lines[lines.index(after) + 1 :]
            for line in lines:
                if all(line.get(name) == value for name, value in fields.items()):
                    return line
            assert time.monotonic() < deadline, f"{service}가 {event}를 남기지 않았다"
            time.sleep(0.1)

    def pause_writer(self, point: str, seconds: float = 60) -> None:
        """실행 서비스가 point에 닿으면 seconds초를 멈추게 하고 다시 만든다.

        point는 before_execute, before_commit, after_commit 가운데 하나다
        (contracts/approvals/README.md의 "실행 서비스"). 닿으면 test_pause.waiting을 남긴다.
        멈춘 동안 승인 창구는 15초 뒤 503 execution_unknown으로 답하므로 승인은 다른 스레드에서
        보낸다. 멈춤을 푼 채로 다시 띄우려면 resume_writer()다. 시험이 끝나면 저절로 풀린다.
        """
        settings = {"TEST_WRITER_PAUSE": point, "TEST_WRITER_PAUSE_SECONDS": str(seconds)}
        self._configure(WRITER, **settings)

    def resume_writer(self) -> None:
        """멈춤을 끄고 실행 서비스를 다시 만든다. 죽어 있었으면 여기서 뜬다.

        다시 뜬 실행 서비스는 approved로 남은 실행을 스스로 마친다.
        """
        self._configure(WRITER, TEST_WRITER_PAUSE="", TEST_WRITER_PAUSE_SECONDS="")
        self._up(WRITER)

    def block_records(self, service: str) -> None:
        """서비스가 자기 기록을 쓰지 못하게 한다. contract-check(판정 기록)나 approvals다.

        두 서비스는 줄을 쓸 때마다 파일을 연다. 파일을 옆으로 옮기고 그 이름의 디렉터리를 만들면
        여는 데서 실패한다. 컨테이너를 다시 띄우지 않는다. 그동안에도 decision_text()와
        approval_text()는 옮겨 둔 파일을 읽는다. unblock_records로 되돌리고, 시험이 끝나면 풀린다.
        막아 둔 채로 그 서비스를 멈추거나 죽이지 않는다. 기록 파일을 열지 못하면 다시 뜨지 않는다.
        그 서비스가 요청을 처리하는 동안에는 막거나 풀지 않는다. 옮기는 사이에 쓰인 줄은 새 파일로
        가서 기록이 갈린다. 풀 때 그런 파일이 있으면 덮지 않고 실패한다.
        """
        path = RECORDS[service]
        assert service not in self._blocked, f"{service}의 기록은 이미 막혀 있다"
        self._changed = True
        self._run("exec", "-T", service, "sh", "-c", f"mv {path} {path}.kept && mkdir {path}")
        self._blocked.add(service)

    def unblock_records(self, service: str) -> None:
        """막아 둔 기록을 다시 쓸 수 있게 한다. 앞서 쓴 줄은 그대로 있다."""
        path = RECORDS[service]
        assert service in self._blocked, f"{service}의 기록은 막혀 있지 않다"
        restore = f"rmdir {path} && ln {path}.kept {path} && rm {path}.kept"
        self._run("exec", "-T", service, "sh", "-c", restore)
        self._blocked.discard(service)

    def hide_records(self, service: str) -> None:
        """처리 기록이 이 기록을 읽지 못하게 한다. gateway(감사), contract-check(판정), approvals다.

        파일의 권한만 바꾼다. 쓰는 것은 그대로 되고 시험의 도우미(trail 등)도 그대로 읽는다.
        시험이 끝나면 풀린다. block_records(쓰지 못하게)와 같은 서비스에 함께 쓰지 않는다.
        """
        path, mode = HIDDEN_RECORDS[service]
        assert service not in self._hidden, f"{service}의 기록은 이미 읽지 못한다"
        before = self._run("exec", "-T", service, "stat", "-c", "%a", path).stdout.strip()
        self._hidden[service] = before
        self._run("exec", "-T", service, "chmod", mode, path)

    def show_records(self, service: str) -> None:
        """hide_records로 막은 기록을 다시 읽을 수 있게 한다."""
        path, _ = HIDDEN_RECORDS[service]
        self._run("exec", "-T", service, "chmod", self._hidden[service], path)
        del self._hidden[service]

    def tap_console(self) -> None:
        """콘솔과 그 뒤의 서비스 사이에 중계를 끼워, 콘솔이 넘긴 요청을 received()로 읽게 한다.

        콘솔을 새로 만들므로 로그인이 모두 풀린다. 로그인하기 전에 부른다. 시험이 끝나면 빠진다.
        서비스를 내리면 콘솔은 닿지 못한 것이 아니라 502를 받으므로, 그런 시험에는 쓰지 않는다.
        """
        assert not self._tapped, "중계를 이미 끼웠다"
        self._changed = True
        self._remove("console")
        self._tapped = True
        self._up("console-tap", "console")

    def _untap_console(self) -> None:
        self._remove("console")  # 다시 띄우는 것은 restore()의 마지막이다
        self._run(*TAP_FILES, "rm", "--force", "--stop", "console-tap")
        self._tapped = False

    def start_runtime(self) -> None:
        self._up("runtime")

    def stop_gateway(self) -> None:
        self.stop_service("gateway")

    def start_gateway(self) -> None:
        self._up("gateway")

    def stop_service(self, service: str) -> None:
        """되돌릴 수 있는(restored) 서비스 하나를 멈춘다. 파일로 남는 기록은 멈춘 뒤에도 읽는다."""
        assert service in self.restored, f"되돌리지 못하는 서비스다: {service}"
        self._changed = True
        if service == "postgres":
            self._database_stopped = True
        self._run("stop", service)

    def start_service(self, service: str) -> None:
        """멈춘 서비스를 다시 띄운다. 준비될 때까지 기다린다.

        postgres면 DB를 쓰는 expense-ledger, expense-ledger-writer, runtime도 다시 띄운다.
        돌던 실행은 중단된다. 일부러 멈춰 둔 것도 뜨고, 그때 있는 패키지를 새로 읽는다.
        """
        if service == "postgres":
            self._start_database()
        else:
            self._up(service)

    def start_failure(self, service: str) -> str:
        """서비스를 다시 띄우려 해서 뜨지 않는 것을 확인하고, 그때 남긴 로그를 준다.

        뜨면 AssertionError다. 틀린 패키지로 검사 서비스를 띄울 때 쓴다.
        """
        self.stop_service(service)
        before = self._container_streams(service)
        try:
            self._up(service)
        except RuntimeError:
            listed = self._run("ps", "--all", "--format", "json", service).stdout
            state = json.loads(listed)
            # 느려서 준비되지 못한 것과 스스로 끝난 것을 가린다.
            if state["State"] != "exited" or state["ExitCode"] == 0:
                raise
            after = self._container_streams(service)
            return "".join(new[len(old) :] for old, new in zip(before, after, strict=True))
        raise AssertionError(f"{service}이(가) 떴다")

    def set_model(self, base_url: str, name: str, key: Secret | None = None) -> None:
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

    def package_file(self) -> Path:
        """컨텍스트 패키지의 사본. 고친 뒤에 reload_context()를 불러야 서비스가 읽는다.

        파일을 그대로 고칠 때(틀린 패키지 만들기) 쓴다. 정의를 바꿀 때는 edit_package()가 쉽다.
        """
        return CONTEXT_PACKAGES / PACKAGE / "package.yaml"

    def edit_package(self, change: Callable[[dict[str, Any]], None], *services: str) -> str:
        """패키지의 사본을 고치고 그것을 읽는 서비스를 다시 띄운다. 새 판을 돌려준다.

        change는 패키지의 내용을 받아 그 자리에서 고친다. services를 주면 그 서비스만 다시 띄워
        판이 어긋난 상태를 만든다. 저장소의 packages/context/는 바뀌지 않는다.
        """
        path = self.package_file()
        content = yaml.safe_load(path.read_text(encoding="utf-8"))
        before = self.package_version()
        change(content)
        path.write_text(
            yaml.dump(content, Dumper=_PlainDumper, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        after = self.package_version()
        assert after != before, "패키지가 바뀌지 않았다"
        self.reload_context(*services)
        return after

    def reload_context(self, *services: str) -> None:
        """패키지를 읽는 서비스(기본은 넷 모두)를 다시 띄우고, 지금 파일의 판을 읽었는지 본다.

        넷은 하네스, 원장 MCP 서버, 검사 서비스, 실행 서비스다(docs/architecture/m3.md 4절).
        """
        services = services or READERS
        assert set(services) <= set(READERS), "패키지를 읽지 않는 서비스가 있다"
        self._changed = True
        self._run("restart", "--no-deps", *services)
        self._up(*services)
        version = self.package_version()
        read = self.context_versions()
        assert {read[service] for service in services} == {version}, "읽은 판이 파일과 다르다"

    def edit_policy_data(self, change: Callable[[dict[str, Any]], None]) -> None:
        """정책 엔진이 읽는 자료의 사본을 고치고 정책 엔진을 다시 띄운다. 시험 뒤에 되돌아간다.

        정책 엔진은 자료를 시작할 때 한 번 읽는다. 검사 서비스는 물을 때마다 정책 엔진에 가므로
        다시 띄우지 않는다. 정책의 글(.rego)과 서비스의 코드는 그대로다.
        """
        path = POLICY_DATA / POLICY_DATA_FILE
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._policy_changed = True
        self._restart_policy()

    def use_policy_data(self, name: str) -> None:
        """packages/policy/의 다른 자료(data, data-token)로 바꿔 정책 엔진을 다시 띄운다.

        신원의 방식과 짝이 어긋난 구성을 만든다(ADR-T120-01). 시험 뒤에 되돌아간다.
        """
        self._policy_changed = True
        _refill(POLICY_DATA, ROOT / "packages/policy" / name)
        self._restart_policy()

    def package_version(self) -> str:
        """지금 사본의 판. 서비스가 읽은 판은 context_versions()다."""
        return load_packages(CONTEXT_PACKAGES)[PACKAGE].version

    def context_versions(self) -> dict[str, str]:
        """서비스마다 마지막으로 시작할 때 읽은 패키지의 판."""
        return {
            service: log_events(self._container_logs(service), "context.loaded")[-1]["version"]
            for service in READERS
        }

    # --- 띄우고 되돌리는 것

    def start(self) -> None:
        self.stop()  # 앞에서 끊긴 것이 남아 있으면 지운다. 볼륨은 늘 새것이다.
        self._copy_agent_defs()
        self._copy_context_packages()
        self._copy_policy_data()
        if self.stage == 2:
            # 금고의 준비와 띄우는 차례가 여기에 있다. up만으로는 원장의 두 서비스가 뜨지 않는다.
            self._call("up.sh", "--stage2", *FILES)
            self.remember_vault()
        else:
            self._run("build", "--quiet")
            self._run("up", "--detach", "--wait")
        # 짝이 어긋난 자료로 돌면 신청과 승인이 모두 닫힌 채로 시험이 돈다(ADR-T120-01).
        expected = "token" if self.stage == 2 else "policy_data"
        assert self.policy_source() == expected, "신원의 방식과 정책의 자료가 짝이 아니다"

    def stop(self) -> None:
        self._run("down", "--volumes", "--remove-orphans", "--timeout", "5")

    def begin_test(self) -> None:
        self._calls_before = count_tool_received(self.logs("expense-ledger"))
        # 신청은 접수 도구로만 생긴다. 앞의 시험에서 그 도구가 호출을 받았으면 원장을 되돌린다.
        # 시험마다 DB를 읽지 않으려고 이미 읽은 로그로 가린다.
        if self._calls_before[TRANSFER_TOOL] != self._transfers_received:
            self.reset_ledger()
            self._transfers_received = self._calls_before[TRANSFER_TOOL]
        self._approvals_before = len(read_approval_records(self.approval_text()))
        self._audit_before = len(read_audit(self.audit_text()))
        self._decisions_before = len(read_decisions(self.decision_text()))

    def restore(self) -> None:
        try:
            if self._keycloak is not None:
                self._keycloak.restore()
            # 아래에서 다시 띄우는 서비스가 원본을 읽게 먼저 되돌린다.
            self._copy_context_packages()
            if self._policy_changed:
                self._copy_policy_data()
                self._changed = True
            if self._changed:
                if self._database_stopped:
                    self._start_database()
                for service in CONFIGURED:
                    self._configure(service, **self._defaults_of(service))
                if self._tapped:
                    self._untap_console()
                self._up(*self.restored)
                for service in sorted(self._blocked):
                    self.unblock_records(service)
                if self._policy_changed:
                    self._restart_policy()
                    self._policy_changed = False
                # 고친 패키지로 떠 있는 서비스. 시험이 직접 다시 띄운 것도 여기서 드러난다.
                version = self.package_version()
                read = self.context_versions()
                if stale := [service for service in READERS if read[service] != version]:
                    self.reload_context(*stale)
                self._changed = False
            for service in list(self._hidden):
                self.show_records(service)
        finally:
            self._copy_agent_defs()
            for fake in (self.model, self.model_2, self.otlp):
                fake.reset()

    def save_logs(self) -> None:
        # 두 구성을 잇달아 돌리므로 이름을 달리한다. 비우는 것은 scripts/e2e.sh다.
        FAILURE_LOGS.mkdir(parents=True, exist_ok=True)
        prefix = "stage2-" if self.stage == 2 else ""
        for service in self.services():
            (FAILURE_LOGS / f"{prefix}{service}.log").write_text(
                self.logs(service), encoding="utf-8"
            )
        print(f"\n서비스 로그: {FAILURE_LOGS.relative_to(ROOT)}/", file=sys.stderr)

    def _login(self, client: Literal["chat", "desk"]) -> Callable[[str], Secret] | None:
        """사람의 이름으로 신원을 얻는 곳. 단계 1에서는 이름이 곧 신원이라 없다."""
        keycloak = self._keycloak
        return None if keycloak is None else lambda user: keycloak.token(user, client)

    def _prepare_people(self) -> Keycloak:
        """영역의 파일에 시험용 이름을 더한다. 부를 때마다 make_secrets.py가 새로 만든다."""
        directory = self.local / "keycloak"
        path = directory / "realm.json"
        realm = json.loads(path.read_text(encoding="utf-8"))
        given = json.loads((directory / "user-passwords.json").read_text(encoding="utf-8"))
        passwords = {name: Secret(value) for name, value in given.items()}
        for name, roles in TEST_PEOPLE.items():
            passwords[name] = Secret(secrets.token_urlsafe(24))
            credential = {"type": "password", "value": passwords[name], "temporary": False}
            person = {"username": name, "enabled": True, "credentials": [credential]}
            realm["users"].append(person | {"clientRoles": {"aiagenthub": roles}})
        path.write_text(dump_json(realm).reveal(), encoding="utf-8")  # 주인과 권한은 그대로다
        admin = Secret((directory / "admin-password").read_text(encoding="ascii"))
        return Keycloak(f"http://127.0.0.1:{KEYCLOAK_PORT}", admin, passwords, CONSOLE_PORT)

    def _defaults_of(self, service: str) -> dict[str, str | Secret]:
        prefix = CONFIGURED[service]
        names = [name for name in self._settings if name.startswith(prefix)]
        return {name: self._defaults.get(name, "") for name in names}

    def _configure(self, service: str, **settings: str | Secret) -> None:
        if all(self._settings.get(name, "") == value for name, value in settings.items()):
            return
        self._changed = True
        self._remove(service)
        self._settings |= settings
        self._up(service)

    def _remove(self, service: str) -> None:
        """다시 만들 컨테이너를 지운다.

        지우면 앞선 로그가 사라진다. 더 쓰지 않게 멈춘 뒤에 옮겨 두고 지운다. 새 컨테이너가 뜨지
        못해도 옮겨 둔 로그는 남는다.
        """
        self._run("stop", service)
        kept = self.logs(service)
        self._run("rm", "--force", service)
        self._old_logs[service] = kept

    def _start_database(self) -> None:
        """DB를 띄우고, 새로 이어지게 DB를 쓰는 서비스를 다시 띄운다.

        연결 풀은 실패할수록 간격을 늘려 다시 시도한다. DB가 돌아온 뒤에도 다음 시도까지 조회가
        검사 서비스의 4초를 넘길 수 있고, healthcheck는 포트만 봐서 이것을 모른다.
        """
        self._up("postgres")
        self._run("restart", "--no-deps", *DATABASE_USERS)
        self._up(*DATABASE_USERS)
        self._database_stopped = False

    def _up(self, *services: str) -> None:
        # --no-deps가 없으면 migrate가 다시 돌고, 일부러 멈춘 서비스까지 뜬다.
        # 중계를 끼운 동안 콘솔을 다시 띄워도 중계를 거치게 한다.
        files = TAP_FILES if self._tapped else ()
        self._run(*files, "up", "--detach", "--wait", "--no-deps", *services)

    def _container_logs(self, service: str) -> str:
        return "".join(self._container_streams(service))

    def _container_streams(self, service: str) -> tuple[str, str]:
        """지금 컨테이너의 표준 출력과 표준 오류"""
        result = self._run("logs", "--no-log-prefix", "--no-color", service)
        return result.stdout, result.stderr

    def _call_headers(
        self, token: Secret | None, step_id: str | None = None
    ) -> tuple[str, str, dict[str, str | Secret]]:
        """직접 보내는 호출의 call_id, trace_id, 헤더

        접수 키(X-Tool-Step-Id)는 주지 않으면 호출마다 새로 만든다. 하네스라면 도구 단계마다 새
        값이다. 그래서 직접 보낸 전용 신청은 입력이 같아도 하나하나가 새 신청이다.
        """
        __tracebackhide__ = _unwrapped(token)
        call_id, trace_id = str(uuid.uuid4()), secrets.token_hex(16)
        headers: dict[str, str | Secret] = {
            "X-Tool-Call-Id": call_id,
            "X-Tool-Step-Id": step_id or str(uuid.uuid4()),
            "traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01",
        }
        if token is not None:
            headers["Authorization"] = bearer(token)
        return call_id, trace_id, headers

    def _record_path(self, service: str) -> str:
        """서비스의 기록 파일이 지금 있는 자리. 막아 둔 동안에는 옮겨 둔 파일이다."""
        return RECORDS[service] + (".kept" if service in self._blocked else "")

    def _psql(self, query: str, **variables: str) -> str:
        """관리 역할로 문장 하나를 돌린 출력. variables는 문장의 :'이름' 자리에 글로 들어간다."""
        psql = 'psql -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" "$@" "$POSTGRES_DB"'
        given = [part for name, value in variables.items() for part in ("-v", f"{name}={value}")]
        command = ["exec", "-T", "postgres", "sh", "-c", psql, "sh", *given]
        return self._run(*command, stdin=query).stdout

    def _file(self, service: str, path: str) -> str:
        """컨테이너의 파일 하나. 멈춘 컨테이너에서도 읽는다."""
        archive = self._run("cp", f"{service}:{path}", "-", text=False).stdout
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            file = tar.extractfile(tar.getmembers()[0])
            assert file is not None
            return file.read().decode("utf-8")

    def _copy_agent_defs(self) -> None:
        """두 곳의 정의를 모은다."""
        _refill(AGENT_DEFS, ROOT / "packages/agent-defs", ROOT / "evals/agent-defs")

    def _copy_policy_data(self) -> None:
        _refill(POLICY_DATA, ROOT / "packages/policy" / POLICY_SOURCE[self.stage])

    def _restart_policy(self) -> None:
        self._run("restart", "--no-deps", "opa")
        self._up("opa")

    def _copy_context_packages(self) -> None:
        _refill(CONTEXT_PACKAGES, ROOT / "packages/context")

    def _run(
        self,
        *args: str,
        stdin: str | Secret | None = None,
        text: bool = True,
        check: bool = True,
    ) -> subprocess.CompletedProcess[Any]:
        """docker compose를 부른다. 비밀이 든 표준 입력은 Secret으로 준다(dump_json).

        args는 프로세스 목록과 실패한 시험의 출력에 남으므로 비밀을 넣지 않는다.
        """
        script = "stage2.sh" if self.stage == 2 else "compose.sh"
        return self._call(script, *FILES, *args, stdin=stdin, text=text, check=check)

    def _call(
        self,
        script: str,
        *args: str,
        stdin: str | Secret | None = None,
        text: bool = True,
        check: bool = True,
    ) -> subprocess.CompletedProcess[Any]:
        """infra/tools/의 스크립트를 이 구성의 설정으로 부른다."""
        name = " ".join([script, *(arg for arg in args if arg not in FILES)][:2])
        try:
            result = subprocess.run(
                [str(ROOT / "infra/tools" / script), *args],
                env=self._shell | {name: reveal(v) for name, v in self._settings.items()},
                input=None if stdin is None else reveal(stdin),
                stdin=subprocess.DEVNULL if stdin is None else None,
                capture_output=True,
                text=text,
                timeout=COMPOSE_TIMEOUT_SECONDS,
            )
        except Exception as error:
            # subprocess의 프레임은 꺼낸 환경 변수와 표준 입력, 받은 출력을 인자로 갖고 있다.
            # 잇지 않고 여기서 새로 낸다. 잇거나 그대로 두면 pytest가 그 인자를 찍는다.
            problem = f"{type(error).__name__} {getattr(error, 'strerror', None) or ''}".strip()
            raise RuntimeError(f"{name}을(를) 마치지 못했다: {problem}") from None
        if check and result.returncode != 0:
            problem = result.stderr if text else result.stderr.decode("utf-8", "replace")
            raise RuntimeError(f"{name}이(가) 실패했다\n{problem[-3000:]}")
        return result


class _PlainDumper(yaml.SafeDumper):
    """같은 값을 두 번 써도 앵커와 별칭을 만들지 않는다. 패키지를 읽는 쪽이 받지 않는다."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _unwrapped(token: object) -> bool:
    """Secret으로 감싸지 않은 토큰인가. bearer()가 그것을 거부한다."""
    return token is not None and not isinstance(token, Secret)


def _address_order(address: str) -> tuple[int, ...]:
    """주소를 수로 견준다. 글자로 견주면 10이 9보다 앞선다."""
    return tuple(int(part) for part in address.split("."))


def _refill(directory: Path, *sources: Path) -> None:
    """디렉터리를 비우고 sources의 사본으로 채운다.

    컨테이너에 붙어 있으므로 디렉터리 자체는 지우지 않는다.
    """
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.iterdir():
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    for source in sources:
        shutil.copytree(source, directory, dirs_exist_ok=True)
    # 컨테이너의 사용자가 읽을 수 있어야 한다.
    for path in [directory, *directory.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)


@pytest.fixture(scope="session")
def running_stack(request: pytest.FixtureRequest) -> Iterator[Stack]:
    stack = Stack(STAGES[chosen_stage()])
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


# --- 브라우저. 단계 2에서만 쓴다


def chromium() -> str | None:
    """띄울 Chromium. E2E_CHROMIUM, 미리 깔린 것, playwright가 받은 것(None)의 차례다."""
    if given := os.environ.get("E2E_CHROMIUM"):
        return given
    return str(PREINSTALLED_CHROMIUM) if PREINSTALLED_CHROMIUM.exists() else None


# 파일마다 닫는다. 열려 있는 동안에는 같은 프로세스에서 asyncio.run이 돌지 않는다.
@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            opened = playwright.chromium.launch(executable_path=chromium())
        except Error as error:
            pytest.fail(
                "Chromium을 띄우지 못했다. "
                "`uv run playwright install --only-shell chromium`으로 받거나 "
                f"E2E_CHROMIUM에 실행 파일을 준다.\n{error.message}"
            )
        yield opened
        opened.close()


@pytest.fixture
def people(stack: Stack, browser: Browser) -> Iterator[Browsers]:
    """사람마다 따로인 브라우저를 여는 도구. 저장된 대화를 비우고 시작한다.

    people.open("fin-kim")이 로그인한 창(aiagenthub_evals.browser.Window)이다.
    """
    stack.forget_sessions()
    opened = Browsers(browser, stack.console_url, stack.keycloak)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def elsewhere() -> Iterator[OtherSite]:
    """콘솔과 출처가 다른 페이지를 여는 서버."""
    with other_site() as site:
        yield site


class ScrubbedFailure:
    """비밀을 지운 실패의 글. 끝의 요약에는 첫 오류 줄만 나온다."""

    def __init__(self, text: str) -> None:
        self._text = text
        errors = [line[1:].strip() for line in text.splitlines() if line.startswith("E  ")]
        self.reprcrash = SimpleNamespace(message=errors[0] if errors else "실패")

    def toterminal(self, writer: Any) -> None:
        writer.line(self._text)

    def __str__(self) -> str:
        return self._text


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item,
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """브라우저 시험이 실패하면 화면의 그림을 남기고, 출력에서 비밀을 지운다.

    playwright의 오류 글에는 연 주소의 코드와 보낸 쿠키가 적힌다. 저장소가 공개라 출력도 공개된다.
    """
    report = yield
    opened = getattr(item, "funcargs", {}).get("people")
    if not isinstance(opened, Browsers) or not report.failed:
        return report
    pictures = opened.keep_pictures(FAILURE_LOGS, item.name) if report.when == "call" else []
    # 그림을 남긴 뒤의 것까지 본다. 남길 때 쿠키를 한 번 더 읽는다.
    report.longrepr = ScrubbedFailure(opened.scrub(report.longreprtext))  # ty: ignore[invalid-assignment]
    report.sections = [(title, opened.scrub(text)) for title, text in report.sections]
    if pictures:
        report.sections.append(("화면의 그림(infra/.local/e2e-logs/)", "\n".join(pictures)))
    return report
