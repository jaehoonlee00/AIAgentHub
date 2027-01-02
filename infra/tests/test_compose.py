"""Compose 구성의 변수, 포트, 네트워크 분리를 확인한다. Docker가 필요하다.

구성을 보는 시험은 넷을 모두 본다. 플랫폼만(base), Langfuse를 합친 것(langfuse), 종단 시험(e2e),
로그인과 금고를 붙인 단계 2(stage2). 단계 2를 띄워 보는 시험은 test_stage2.py에 있다.
네트워크를 실제로 띄워 보는 시험은 Langfuse를 합친 전체로 한다.

개발용으로 띄워 둔 것을 건드리지 않게 프로젝트 이름과 비밀 디렉터리를 따로 쓴다.
"""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "infra/tools/compose.sh"
MODEL_KEY = "model-key-for-test"
IMAGE = "aiagenthub-python:local"
CONSOLE_IMAGE = "aiagenthub-console:local"
# 감사 기록의 디렉터리를 읽는 그룹(contracts/approvals/README.md의 "기록 파일을 읽는 권한")
AUDIT_READERS = "10004"

# docs/architecture/m1.md 5절의 표와 루프백 포트용 네트워크
NETWORKS = {
    "edge": {"runtime"},
    "boundary": {"runtime", "gateway"},
    "tools": {"gateway", "expense-ledger", "contract-check"},
    # 정책 엔진에 묻는 길(M3). 묻는 쪽마다 따로 둔다(ADR-T095-01).
    "policy": {"opa", "contract-check"},
    "policy-approval": {"opa", "approvals"},
    # 승인과 실행의 길(M3). contracts/common.md의 "프로세스와 네트워크"
    "approval": {"approvals", "expense-ledger-writer"},
    "ledger-write": {"expense-ledger-writer", "postgres"},
    "approvals-port": {"approvals"},
    "db-runtime": {"runtime", "postgres"},
    "db-ledger": {"expense-ledger", "postgres", "migrate"},
    "observe": {"runtime"},
    "postgres-port": {"postgres"},
}
NOT_INTERNAL = {"edge", "postgres-port", "approvals-port", "langfuse-ui", "fake-otlp-port"}
NOT_INTERNAL |= {"identity-port", "console-port"}

# 합칠 때 더 붙는 것. 여기에 없는 것이 플랫폼의 네트워크에 붙으면 실패한다.
LANGFUSE = {"web", "worker", "postgres", "clickhouse", "valkey", "seaweedfs"}
ADDED = {
    "base": {},
    "langfuse": {
        "observe": {"langfuse-web"},
        "langfuse-ui": {"langfuse-web"},
        "langfuse-backend": {f"langfuse-{name}" for name in LANGFUSE},
    },
    "e2e": {
        "edge": {"fake-model", "fake-model-2"},
        "boundary": {"boundary-client"},
        "observe": {"fake-otlp"},
        "fake-otlp-port": {"fake-otlp"},
    },
    # contracts/common.md의 "단계 2에서 더하는 것". 묻는 쪽마다 길이 따로다.
    "stage2": {
        "identity-api": {"keycloak", "runtime"},
        "identity-approval": {"keycloak", "approvals"},
        "identity-port": {"keycloak"},
        "vault-ledger": {"openbao", "expense-ledger"},
        "vault-writer": {"openbao", "expense-ledger-writer"},
        "vault-db": {"openbao", "postgres"},
        # 콘솔(M4). docs/architecture/m4.md 1절의 표
        "console-port": {"console"},
        "console-hop": {"console", "api-hop"},
        "console-api": {"api-hop", "runtime"},
        "console-approval": {"console", "approvals"},
        "identity-console": {"console", "keycloak"},
    },
}
FULL = NETWORKS.keys() | ADDED["langfuse"].keys()
PORTS = {
    "postgres": [("127.0.0.1", 5432)],
    "runtime": [("127.0.0.1", 8000)],
    "approvals": [("127.0.0.1", 8010)],
}
ADDED_PORTS = {
    "base": {},
    "langfuse": {"langfuse-web": [("127.0.0.1", 3000)]},
    "e2e": {
        "fake-model": [("127.0.0.1", 9201)],
        "fake-model-2": [("127.0.0.1", 9201)],
        "fake-otlp": [("127.0.0.1", 9202)],
    },
    # 금고의 포트는 열지 않는다.
    "stage2": {"keycloak": [("127.0.0.1", 8080)], "console": [("127.0.0.1", 8020)]},
}

# 컨텍스트 패키지를 읽는 서비스
READERS = ("runtime", "expense-ledger", "expense-ledger-writer", "contract-check")
# 그 가운데 계산에 쓸 패키지를 이름으로 받는 서비스
NAMED = {"expense-ledger", "expense-ledger-writer"}

# contracts/common.md 표의 "쓰는 곳"
USERS = {
    "runtime": {"진입 API", "하네스"},
    # M1과 M2의 표는 "MCP 서버", M3의 표는 "원장 MCP 서버"라고 적는다.
    "expense-ledger": {"MCP 서버", "원장 MCP 서버"},
    "gateway": {"게이트웨이"},
    "contract-check": {"검사 서비스"},
    "approvals": {"승인 창구"},
    "expense-ledger-writer": {"실행 서비스"},
    "migrate": {"`migrate`"},
}
STAGE2_USERS = USERS | {"console": {"콘솔의 서버"}}


# 금고의 토큰으로 자격증명을 읽는 서비스
VAULT_READERS = ("expense-ledger", "expense-ledger-writer")


class Project:
    def __init__(self, local: Path) -> None:
        self.name = f"aiagenthub-test-{secrets.token_hex(4)}"
        self.local = local
        lines = (local / "secrets.env").read_text(encoding="utf-8").splitlines()
        self.secrets = dict(line.split("=", 1) for line in lines if not line.startswith("#"))
        # 셸의 환경 변수는 만들어 둔 비밀보다 앞서므로 같은 이름을 뺀다. 포트는 빈 것을 고르게 한다.
        self.env = {k: v for k, v in os.environ.items() if k not in self.secrets}
        self.env |= {"LOCAL_DIR": str(local), "MODEL_API_KEY": MODEL_KEY}
        self.env |= dict.fromkeys(("POSTGRES_PORT", "API_PORT", "APPROVALS_PORT"), "0")
        self.env |= {"LANGFUSE_PORT": "0", "E2E_APPROVALS_PORT": "0", "KEYCLOAK_PORT": "18081"}
        self.env |= {"CONSOLE_PORT": "18021"}
        # 개발용 .env의 값이 섞이지 않게 한다. 여기에는 부르지 않는 주소를 준다.
        self.env |= {"ENV_FILE": "", "MODEL_BASE_URL": "http://127.0.0.1:9/v1", "MODEL_NAME": "m"}
        self.env |= {"LANGFUSE_LOCAL_DIR": str(local / "langfuse")}
        self.env |= {f"E2E_FAKE_{name}_PORT": "0" for name in ("MODEL", "MODEL_2", "OTLP")}
        self.env |= {"E2E_AGENT_DEFS_DIR": str(ROOT / "evals/agent-defs")}
        # 기본값으로 뜨는 것을 본다.
        for name in ("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", "AGENT_HUMAN_TEXT_TOOLS"):
            self.env.pop(name, None)
        # 셸에 남은 값이 붙일 패키지를 바꾸지 않게 지운다. 바꾸는 길은 따로 시험한다.
        self.env.pop("CONTEXT_PACKAGES_DIR", None)
        otlp = str(local / "langfuse/otlp.env")
        self.options = {
            "base": [],
            "langfuse": ["--env-file", otlp, "-f", "infra/langfuse/compose.yaml"],
            "e2e": ["-f", "infra/compose.e2e.yaml"],
            "stage2": ["-f", "infra/compose.stage2.yaml"],
        }

    def compose(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        command = [str(COMPOSE), "-p", self.name, *args]
        return subprocess.run(command, env=self.env | env, capture_output=True, text=True)

    def up(self, *options: str, **env: str) -> subprocess.CompletedProcess[str]:
        """make up이 비밀을 만든 뒤에 하는 일."""
        command = [str(ROOT / "infra/tools/up.sh"), "-p", self.name, *options]
        return subprocess.run(command, env=self.env | env, capture_output=True, text=True)

    def config(self, kind: str) -> dict[str, Any]:
        return json.loads(self.run(*self.options[kind], "config", "--format", "json"))

    def run(self, *args: str) -> str:
        result = self.compose(*args)
        assert result.returncode == 0, result.stderr[-3000:]
        return result.stdout


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    local = tmp_path_factory.mktemp("compose") / "local"
    # 단계 2의 비밀은 단계 1의 것에 더하기만 한다. 다른 구성은 더한 것을 읽지 않는다.
    make = [sys.executable, ROOT / "infra/tools/make_secrets.py", "--stage2", local]
    subprocess.run(make, check=True)
    langfuse = [sys.executable, ROOT / "infra/langfuse/make_secrets.py", local / "langfuse"]
    subprocess.run(langfuse, check=True)
    return Project(local)


@pytest.fixture(scope="module", params=["base", "langfuse", "e2e", "stage2"])
def kind(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture(scope="module")
def config(project: Project, kind: str) -> dict[str, Any]:
    return project.config(kind)


@pytest.fixture(scope="module")
def images(project: Project) -> None:
    project.run("build", "--quiet")


# --- docker compose config의 결과


def test_each_secret_reaches_only_its_users(
    project: Project, kind: str, config: dict[str, Any]
) -> None:
    owners = {
        project.secrets["POSTGRES_PASSWORD"]: {"postgres", "migrate"},
        project.secrets["RUNTIME_DB_PASSWORD"]: {"runtime", "migrate"},
        project.secrets["LEDGER_READER_DB_PASSWORD"]: {"expense-ledger", "migrate"},
        # 신청 줄을 넣는 역할은 접수 도구가 든 원장 MCP 서버만 쓴다.
        project.secrets["LEDGER_INTAKE_DB_PASSWORD"]: {"expense-ledger", "migrate"},
        # 결정과 실행을 적는 역할은 실행 서비스만 쓴다. migrate는 역할을 만든다.
        project.secrets["LEDGER_WRITER_DB_PASSWORD"]: {"expense-ledger-writer", "migrate"},
        project.secrets["SESSION_KEY"]: {"gateway"},
        MODEL_KEY: {"runtime"},
        "tool-token.pem": {"runtime"},
        # 공개 키. 원장 MCP 서버는 넘겨받은 도구 토큰을 스스로 다시 검증한다(ADR-T083-02).
        "jwks.json": {"gateway", "expense-ledger"},
    }
    if kind == "langfuse":
        otlp = (project.local / "langfuse/otlp.env").read_text(encoding="utf-8")
        owners |= {line.split("=", 1)[1]: {"runtime"} for line in otlp.splitlines()}
    if kind == "stage2":
        # 원장의 세 비밀번호는 migrate만 받는다. 서비스는 금고에서 읽는다(AC-M3-28).
        for name in ("READER", "INTAKE", "WRITER", "ROTATOR"):
            owners[project.secrets[f"LEDGER_{name}_DB_PASSWORD"]] = {"migrate"}
        owners |= {
            "keycloak/admin-password": {"keycloak"},
            "keycloak/realm.json": {"keycloak"},
            "vault/root-token": {"openbao"},
            **{f"vault/{name}.token": {name} for name in VAULT_READERS},
        }
        # 붙이지 않는 파일과, 파일로만 넘기는 값
        owners["user-passwords.json"] = set()
        for path in ("keycloak/admin-password", "vault/root-token"):
            owners[(project.local / path).read_text(encoding="ascii")] = set()
        passwords = json.loads((project.local / "keycloak/user-passwords.json").read_bytes())
        owners |= dict.fromkeys(passwords.values(), set())
    services = {name: json.dumps(service) for name, service in config["services"].items()}
    for value, expected in owners.items():
        assert {name for name, text in services.items() if value in text} == expected
    # 쓰기 역할의 접속 주소를 받는 서비스는 하나다. 아래 셋은 DB의 주소도 모른다.
    given = {
        name: (service.get("environment") or {}).keys()
        for name, service in config["services"].items()
    }
    writers = {name for name, names in given.items() if "LEDGER_WRITER_DATABASE_URL" in names}
    assert writers == (set() if kind == "stage2" else {"expense-ledger-writer"})
    if kind == "stage2":
        for name in VAULT_READERS:
            assert not [key for key in given[name] if key.endswith("DATABASE_URL")]
            assert "PASSWORD" not in services[name]
            target = config["services"][name]["environment"]["LEDGER_DATABASE_TARGET"]
            assert target == "postgresql://postgres:5432/aiagenthub"
    for name in ("approvals", "contract-check", "opa"):
        assert "postgresql://" not in services[name] and "PASSWORD" not in services[name]


def test_services_get_only_the_variables_in_the_contract(kind: str, config: dict[str, Any]) -> None:
    contract = (ROOT / "contracts/common.md").read_text(encoding="utf-8")
    # M1의 표와 M2, M3, M4에서 더한 표
    tables = [part.split("\n\n")[0] for part in contract.split("| 변수 | 쓰는 곳 |")[1:]]
    assert len(tables) == 4
    rows = [row.split("|")[1:3] for table in tables for row in table.splitlines()[2:]]
    for service, users in (STAGE2_USERS if kind == "stage2" else USERS).items():
        allowed = {
            name
            for names, used_by in rows
            if users & {user.strip() for user in used_by.split(",")}
            for name in re.findall(r"`(\w+)`", names)
        }
        assert allowed
        given = config["services"][service]["environment"].keys()
        assert given <= allowed
        # 계약의 표에 있어도 시험에서만 쓰는 것이다.
        if kind != "e2e":
            assert not {name for name in given if name.startswith("TEST_")}
        # 처리 기록이 읽을 파일은 로그인이 있는 구성에만 준다.
        trail = {name for name in given if name.startswith("TRAIL_")}
        wanted = {"TRAIL_AUDIT_LOG_PATH", "TRAIL_DECISION_LOG_PATH"}
        assert trail == (wanted if (kind, service) == ("stage2", "approvals") else set())
    # 정책 엔진은 변수를 받지 않는다(contracts/common.md의 "OPA에는 환경 변수로 주는 값이 없다").
    assert not config["services"]["opa"].get("environment")
    # 빈 글로 넘기면 하네스가 뜨지 않는다. 값을 주지 않은 구성에는 기본값이 간다.
    runtime = config["services"]["runtime"]["environment"]
    assert runtime["AGENT_HUMAN_TEXT_TOOLS"] == "get_transfer_requests"
    assert runtime["AGENT_MAX_TOOL_CALLS_PER_RESPONSE"] == "10"
    assert "env_file" not in config["services"]["opa"]


def test_identity_and_credentials_modes_are_written_down(kind: str, config: dict[str, Any]) -> None:
    # 두 변수에는 기본값이 없다. 빠지면 서비스가 뜨지 않는다(contracts/common.md).
    # 단계 2의 구성에 header나 env가 하나라도 남으면 실패한다.
    identity, source = ("oidc", "vault") if kind == "stage2" else ("header", "env")
    modes = {
        (name, variable): service["environment"][variable]
        for name, service in config["services"].items()
        for variable in ("IDENTITY_MODE", "LEDGER_CREDENTIALS_SOURCE")
        if variable in (service.get("environment") or {})
    }
    assert modes == {
        ("runtime", "IDENTITY_MODE"): identity,
        ("approvals", "IDENTITY_MODE"): identity,
        ("expense-ledger", "LEDGER_CREDENTIALS_SOURCE"): source,
        ("expense-ledger-writer", "LEDGER_CREDENTIALS_SOURCE"): source,
    }
    # 정책의 자료도 같은 스위치다. 어긋나면 신청, 승인, 목록이 모두 닫힌다.
    [data] = [
        volume["source"]
        for volume in config["services"]["opa"]["volumes"]
        if volume["target"] == "/policy/data"
    ]
    name = "data-token" if kind == "stage2" else "data"
    assert data == str(ROOT / "packages/policy" / name)
    content = json.loads((Path(data) / "aiagenthub/org/data.json").read_text(encoding="utf-8"))
    assert content["identity_source"] == ("token" if kind == "stage2" else "policy_data")


def test_ports_are_open_only_on_loopback(kind: str, config: dict[str, Any]) -> None:
    ports = {
        name: [(port["host_ip"], port["target"]) for port in service.get("ports", [])]
        for name, service in config["services"].items()
    }
    opened = {name: found for name, found in ports.items() if found}
    assert opened == PORTS | ADDED_PORTS[kind]


def test_networks_match_the_architecture(kind: str, config: dict[str, Any]) -> None:
    attached: dict[str, set[str]] = {name: set() for name in config["networks"]}
    for name, service in config["services"].items():
        assert "network_mode" not in service
        for network in service["networks"]:
            attached[network].add(name)
    added = ADDED[kind]
    assert attached == {
        name: NETWORKS.get(name, set()) | added.get(name, set()) for name in NETWORKS | added
    }
    internal = {name for name, network in config["networks"].items() if network.get("internal")}
    assert internal == attached.keys() - NOT_INTERNAL
    # 포트를 열려고 둔 네트워크로는 바깥과 연결을 맺지 못하게 주소 변환을 꺼 둔다.
    for name in attached.keys() & NOT_INTERNAL - {"edge"}:
        assert config["networks"][name]["driver_opts"] == {
            "com.docker.network.bridge.enable_ip_masquerade": "false"
        }


def test_mounts_and_privileges(project: Project, kind: str, config: dict[str, Any]) -> None:
    mounts = {}
    for name, service in config["services"].items():
        assert not service.get("privileged") and "cap_add" not in service
        assert "no-new-privileges:true" in service["security_opt"]
        if name != "postgres" and not name.startswith("langfuse-"):
            assert service["cap_drop"] == ["ALL"]
            # Keycloak의 개발 모드는 뜰 때 자기 디렉터리를 고친다.
            assert service.get("read_only") or name == "keycloak"
        for volume in service.get("volumes", []):
            if volume["type"] == "bind":
                assert volume["read_only"], (name, volume)
                mounts[name, volume["target"]] = volume["source"]
    # 시험용 허용 규칙과 정의는 종단 시험의 구성에만 붙는다.
    e2e = kind == "e2e"
    assert mounts["gateway", "/etc/agentgateway/config.yaml"] == str(
        ROOT / "services/gateway" / ("config.test.yaml" if e2e else "config.yaml")
    )
    assert mounts["runtime", "/app/packages/agent-defs"] == (
        project.env["E2E_AGENT_DEFS_DIR"] if e2e else str(ROOT / "packages/agent-defs")
    )
    assert mounts["runtime", "/app/contracts"] == str(ROOT / "contracts")
    # 컨텍스트 패키지는 읽는 서비스에만 붙는다(위에서 읽기 전용임을 봤다).
    for name in READERS:
        assert mounts[name, "/app/packages/context"] == str(ROOT / "packages/context")
        environment = config["services"][name]["environment"]
        assert environment["CONTEXT_PACKAGES_DIR"] == "/app/packages/context"
    for name in NAMED:
        assert config["services"][name]["environment"]["CONTEXT_PACKAGE"] == "finance-budget"
    # 검사 서비스는 게이트웨이와 같은 설정 파일을 같은 자리에서 읽는다.
    # 다르면 둘이 다른 규칙을 든다.
    assert (
        mounts["contract-check", "/etc/agentgateway/config.yaml"]
        == mounts["gateway", "/etc/agentgateway/config.yaml"]
    )
    assert config["services"]["contract-check"]["environment"] == {
        "CONTEXT_PACKAGES_DIR": "/app/packages/context",
        "CONTRACT_CHECK_GATEWAY_CONFIG": "/etc/agentgateway/config.yaml",
        "CONTRACT_LOOKUP_URL": "http://expense-ledger:9101/mcp",
        "CONTRACT_DECISION_LOG_PATH": "/var/log/contract-check/decisions.jsonl",
        "POLICY_URL": "http://opa:8181",
        "CONTROLS_FILE": "/etc/contract-check/controls.yaml",
    }
    # 통제 선언은 검사 서비스에만 붙는다. 정책 엔진에는 붙이지 않는다(자료로 읽혀 판정이 틀어진다).
    controls = str(ROOT / "packages/policy/controls.yaml")
    assert mounts["contract-check", "/etc/contract-check/controls.yaml"] == controls
    assert {place for place, source in mounts.items() if source == controls} == {
        ("contract-check", "/etc/contract-check/controls.yaml")
    }
    # 정책 엔진에는 정책 둘과 자료만 붙는다. packages/policy 전체도, 다른 것도 붙지 않는다.
    stage2 = kind == "stage2"
    assert {target: source for (name, target), source in mounts.items() if name == "opa"} == {
        "/policy/transfer.rego": str(ROOT / "packages/policy/transfer.rego"),
        "/policy/authz.rego": str(ROOT / "packages/policy/authz.rego"),
        "/policy/data": str(ROOT / "packages/policy" / ("data-token" if stage2 else "data")),
    }
    assert "volume" not in {v["type"] for v in config["services"]["opa"]["volumes"]}
    # 원장 MCP 서버는 게이트웨이와 같은 공개 키 파일을 읽는다. 개인 키는 runtime에만 있다.
    assert (
        mounts["expense-ledger", "/etc/expense-ledger/jwks.json"]
        == (mounts["gateway", "/etc/agentgateway/jwks.json"])
    )
    ledger = config["services"]["expense-ledger"]["environment"]
    assert ledger["TOOL_TOKEN_JWKS_FILE"] == "/etc/expense-ledger/jwks.json"
    added = {
        ("keycloak", "/opt/keycloak/data/import/aiagenthub-realm.json"): "keycloak/realm.json",
        ("keycloak", "/run/secrets/keycloak-admin"): "keycloak/admin-password",
        ("openbao", "/run/secrets/vault-root-token"): "vault/root-token",
        **{(name, "/run/secrets/vault-token"): f"vault/{name}.token" for name in VAULT_READERS},
    }
    for place, source in added.items():
        assert mounts.get(place) == (str(project.local / source) if stage2 else None), place
    if stage2:
        audit = str(ROOT / "infra/openbao/audit.hcl")
        assert mounts["openbao", "/etc/openbao/audit.hcl"] == audit
    assert len(mounts) == (16 + len(added) + 1 if stage2 else 16)
    # 기록이 남는 볼륨은 쓰는 서비스에만 붙는다. 다른 컨테이너가 기록을 고치거나 지우지 못한다.
    named = {
        (name, volume["source"]): volume["target"]
        for name, service in config["services"].items()
        if not name.startswith("langfuse-")
        for volume in service.get("volumes", [])
        if volume["type"] == "volume"
    }
    assert named == {
        ("postgres", "postgres-data"): "/var/lib/postgresql",
        ("gateway", "gateway-audit"): "/var/log/agentgateway",
        ("contract-check", "contract-decisions"): "/var/log/contract-check",
        ("approvals", "approval-records"): "/var/log/approvals",
    } | (
        {
            ("openbao", "vault-audit"): "/openbao/logs",
            ("approvals", "gateway-audit"): "/var/log/trail/audit",
            ("approvals", "contract-decisions"): "/var/log/trail/decisions",
        }
        if stage2
        else {}
    )
    environment = config["services"]["approvals"]["environment"]
    assert environment["APPROVAL_LOG_PATH"].startswith("/var/log/approvals/")
    # 승인 창구는 남의 기록을 읽기만 한다. 감사 기록을 읽는 그룹은 승인 창구에만 있다.
    read_only = {
        (name, volume["source"])
        for name, service in config["services"].items()
        for volume in service.get("volumes", [])
        if volume["type"] == "volume" and volume.get("read_only")
    }
    trail = {("approvals", "gateway-audit"), ("approvals", "contract-decisions")}
    assert read_only == (trail if stage2 else set())
    groups = {name: s["group_add"] for name, s in config["services"].items() if "group_add" in s}
    assert groups == ({"approvals": [AUDIT_READERS]} if stage2 else {})
    if stage2:
        # 쓰는 쪽이 적는 파일과 같은 이름을 읽는다.
        for name, writer, mine, theirs in (
            ("gateway-audit", "gateway", "TRAIL_AUDIT_LOG_PATH", "AUDIT_LOG_PATH"),
            (
                "contract-decisions",
                "contract-check",
                "TRAIL_DECISION_LOG_PATH",
                "CONTRACT_DECISION_LOG_PATH",
            ),
        ):
            written = Path(config["services"][writer]["environment"][theirs])
            assert str(written.parent) == named[writer, name]
            assert environment[mine] == f"{named['approvals', name]}/{written.name}"


def test_group_that_reads_the_audit_log_is_nobody_elses(config: dict[str, Any]) -> None:
    """읽는 그룹의 번호를 다른 컨테이너의 사용자나 그룹이 쓰면 그 컨테이너에도 열린 것이 된다."""
    used = []
    for file in sorted((ROOT / "infra/images").glob("*.Dockerfile")):
        text = file.read_text(encoding="utf-8")
        used += [
            part for user in re.findall(r"^USER (\S+)", text, re.M) for part in user.split(":")
        ]
    for service in config["services"].values():
        used += str(service.get("user", "")).split(":")
    assert "10003" in used and AUDIT_READERS not in used
    gateway = (ROOT / "infra/images/gateway.Dockerfile").read_text(encoding="utf-8")
    assert f"install -d -m 750 -o 10002 -g {AUDIT_READERS} /var/log/agentgateway" in gateway


def test_stage2_shares_no_volume_with_stage1(project: Project) -> None:
    """단계 1의 DB에는 인증되지 않은 이름의 세션과 신청이 남아 있다. 이어 쓰면 남의 것이 된다."""

    def names(tool: str) -> tuple[str, set[str]]:
        # 프로젝트 이름을 주지 않고 부른다. make up과 make up-stage2가 쓰는 이름이다.
        command = [str(ROOT / "infra/tools" / tool), "config", "--format", "json"]
        env = {k: v for k, v in project.env.items() if k != "COMPOSE_PROJECT_NAME"}
        result = subprocess.run(command, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr[-3000:]
        config = json.loads(result.stdout)
        return config["name"], {volume["name"] for volume in config["volumes"].values()}

    first, second = names("compose.sh"), names("stage2.sh")
    assert first[0] != second[0]
    assert len(first[1]) == 4 and len(second[1]) == 5
    assert not first[1] & second[1]


def test_stage2_images_are_the_reviewed_ones(project: Project) -> None:
    """라이선스를 본 판이다(ADR-0016). 다른 판을 쓰려면 다시 본다."""
    services = project.config("stage2")["services"]
    images = {name: services[name]["image"] for name in ("keycloak", "openbao")}
    assert images == {
        "keycloak": "keycloak/keycloak:26.8.4",
        "openbao": "openbao/openbao:2.7.4",
    }
    assert not [name for name in images if "build" in services[name]]


def test_issuer_is_the_address_people_log_in_at(project: Project) -> None:
    """Keycloak이 적는 발급자와 두 서비스가 견주는 발급자가 같다. 포트를 바꿔도 따라간다."""
    services = project.config("stage2")["services"]
    address = f"http://127.0.0.1:{project.env['KEYCLOAK_PORT']}"
    assert f"--hostname={address}" in services["keycloak"]["command"]
    for name in ("runtime", "approvals"):
        environment = services[name]["environment"]
        assert environment["OIDC_ISSUER"] == f"{address}/realms/aiagenthub"
        assert environment["OIDC_JWKS_URL"].startswith("http://keycloak:8080/realms/aiagenthub/")


def test_logins_return_to_the_port_of_the_console(project: Project) -> None:
    """돌아올 주소의 포트는 구성의 변수 하나에서 온다. 영역의 파일에는 포트를 적지 않는다."""
    keycloak = project.config("stage2")["services"]["keycloak"]
    assert keycloak["environment"]["CONSOLE_PORT"] == "18021"
    default = project.compose(
        *project.options["stage2"], "config", "--format", "json", CONSOLE_PORT=""
    )
    assert default.returncode == 0, default.stderr[-3000:]
    services = json.loads(default.stdout)["services"]
    assert services["keycloak"]["environment"]["CONSOLE_PORT"] == "8020"
    realm = json.loads((ROOT / "infra/keycloak/realm.json").read_text(encoding="utf-8"))
    places = {client["clientId"]: client.get("redirectUris") for client in realm["clients"]}
    assert {name: place for name, place in places.items() if place} == dict.fromkeys(
        ("aiagenthub-chat", "aiagenthub-desk"), ["http://localhost:${CONSOLE_PORT}/callback"]
    )


def test_console_is_given_addresses_and_no_secret(project: Project) -> None:
    services = project.config("stage2")["services"]
    console, hop = services["console"], services["api-hop"]
    keycloak = f"http://127.0.0.1:{project.env['KEYCLOAK_PORT']}"
    # 브라우저가 여는 주소, 여는 포트, 로그인한 뒤 돌아올 주소가 같은 변수에서 온다.
    assert console["environment"] == {
        "CONSOLE_ORIGIN": "http://localhost:18021",
        "OIDC_ISSUER": f"{keycloak}/realms/aiagenthub",
        "OIDC_BACKCHANNEL_URL": "http://keycloak:8080/realms/aiagenthub",
        "CONSOLE_API_URL": "http://api-hop:8000",
        "CONSOLE_APPROVALS_URL": "http://approvals:8010",
    }
    assert [port["published"] for port in console["ports"]] == ["18021"]
    assert not hop.get("environment")
    assert hop["command"][-2:] == ["--target", "runtime:8000"]
    for service in (console, hop):
        assert not {"volumes", "secrets", "configs", "env_file", "user"} & service.keys()
    # 콘솔이 내려가도 나머지는 돈다. 기다리는 것도, 콘솔을 기다리는 것도 없다.
    waiting = {
        name
        for name, service in services.items()
        for other in service.get("depends_on", {})
        if {name, other} & {"console", "api-hop"}
    }
    assert waiting == set()
    # 넘긴 승인의 답을 35초까지 기다린 뒤에 끝난다(contracts/console/README.md의 "설정").
    assert console["stop_grace_period"] == "45s"


def test_console_image_is_built_once_with_the_node_of_the_screen(project: Project) -> None:
    services = project.config("stage2")["services"]
    sharing = {name for name, s in services.items() if s["image"] == CONSOLE_IMAGE}
    assert sharing == {"console", "api-hop"}
    assert {name for name in sharing if "build" in services[name]} == {"console"}
    assert {services[name]["pull_policy"] for name in sharing} == {"never"}
    node = (ROOT / "apps/console/web/.node-version").read_text(encoding="ascii").strip()
    args = services["console"]["build"]["args"]
    assert args["NODE_IMAGE"].startswith(f"node:{node}-")
    # 이미지의 파일에 적은 기본값도 같다.
    text = (ROOT / "infra/images/console.Dockerfile").read_text(encoding="utf-8")
    for name, value in args.items():
        assert f"ARG {name}={value}\n" in text, name


def test_shared_image_is_built_by_one_service(config: dict[str, Any]) -> None:
    # 여럿이 만들면 바뀐 것이 없어도 이미지 ID가 달라진다(infra/compose.yaml).
    # 라벨이 겨루는 것은 여러 번 만들어야 드러나므로 구성에서 본다.
    services = config["services"]
    sharing = {name for name, service in services.items() if service.get("image") == IMAGE}
    assert sharing == {*READERS, "approvals", "migrate"}
    assert {name for name in sharing if "build" in services[name]} == {"runtime"}
    # 만들지 않은 이미지를 바깥에서 찾지 않는다.
    assert {services[name]["pull_policy"] for name in sharing} == {"never"}


def test_evaluation_overlay_only_replaces_the_mounted_sources(
    project: Project, tmp_path: Path
) -> None:
    # evals/real_model/stack.py가 덧붙이는 구성. 서비스의 이름이나 컨테이너 안의 경로가
    # infra/compose.yaml과 어긋나면 바뀌는 대신 더해져 아래의 견줌이 다르다.
    definitions, packages = tmp_path / "agent-defs", tmp_path / "packages"
    given = {"EVAL_AGENT_DEFS_DIR": str(definitions), "CONTEXT_PACKAGES_DIR": str(packages)}
    overlay = ["-f", "evals/real_model/compose.eval.yaml"]
    result = project.compose(*overlay, "config", "--format", "json", **given)
    assert result.returncode == 0, result.stderr[-3000:]

    def mounts(services: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
        return {
            (name, volume["target"]): volume
            for name, service in services.items()
            for volume in service.pop("volumes", [])
        }

    evaluation, base = json.loads(result.stdout), project.config("base")
    seen, expected = mounts(evaluation["services"]), mounts(base["services"])
    rules = str(ROOT / "services/gateway/config.test.yaml")
    replaced = {
        ("gateway", "/etc/agentgateway/config.yaml"): rules,
        ("contract-check", "/etc/agentgateway/config.yaml"): rules,
        ("runtime", "/app/packages/agent-defs"): str(definitions),
    } | {(name, "/app/packages/context"): str(packages) for name in READERS}
    for place, source in replaced.items():
        assert expected[place]["read_only"] is True
        expected[place]["source"] = source
    assert seen == expected
    # 붙이는 파일 말고는 개발용 구성과 같다.
    assert evaluation == base


def test_gateway_waits_for_the_check_service(config: dict[str, Any]) -> None:
    # 검사 서비스 없이 뜬 게이트웨이는 모든 도구 호출을 막는다. 띄우는 순서로 그 틈을 줄인다.
    assert config["services"]["gateway"]["depends_on"]["contract-check"]["condition"] == (
        "service_healthy"
    )
    # 검사 서비스는 원장 MCP 서버와 DB를 기다리지 않는다(docs/architecture/m2.md 4절).
    # 기다리는 것은 정책 엔진 하나다(M3).
    assert config["services"]["contract-check"]["depends_on"].keys() == {"opa"}
    assert config["services"]["contract-check"]["depends_on"]["opa"]["condition"] == (
        "service_healthy"
    )
    assert "depends_on" not in config["services"]["opa"]


def test_deciding_services_wait_for_nothing_and_stop_slowly(config: dict[str, Any]) -> None:
    services = config["services"]
    # 띄우는 순서에 기대지 않는다. 닿지 못하는 동안의 요청은 503이다(contracts/common.md).
    assert "depends_on" not in services["approvals"]
    # 멈추라는 신호 뒤에 하던 결정을 20초까지 기다린다. 25초보다 길게 준다.
    for name in ("approvals", "expense-ledger-writer"):
        assert services[name]["stop_grace_period"] == "30s"


def test_policy_engine_is_the_pinned_one_and_runs_as_the_contract_says(
    config: dict[str, Any],
) -> None:
    opa = config["services"]["opa"]
    # 버전과 해시는 통합 시험이 받는 실행 파일(scripts/opa.env)과 같다.
    pinned = dict(
        line.split("=", 1)
        for line in (ROOT / "scripts/opa.env").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    args = opa["build"]["args"]
    for name in ("OPA_VERSION", "OPA_SHA256_LINUX_AMD64", "OPA_SHA256_LINUX_ARM64"):
        assert args[name] == pinned[name], name
    # contracts/policy/README.md의 "OPA를 띄우는 방법"에 적힌 명령이다.
    contract = (ROOT / "contracts/policy/README.md").read_text(encoding="utf-8")
    command = "opa " + " ".join(opa["command"])
    assert f"`{command}`" in contract
    assert "--skip-version-check" in opa["command"] and "--watch" not in opa["command"]
    assert "--authorization=basic" in opa["command"]
    # 넘기는 경로는 셋뿐이다. 디렉터리 전체(.)를 넘기지 않는다.
    assert opa["command"][-3:] == ["transfer.rego", "authz.rego", "data"]
    assert "ports" not in opa and opa["read_only"] and opa["cap_drop"] == ["ALL"]


def test_policy_data_can_be_replaced_only_in_the_e2e_composition(
    project: Project, tmp_path: Path
) -> None:
    """종단 시험은 한도를 바꾼 자료를 붙인다(AC-M3-05). 개발용 구성은 저장소의 자료만 읽는다."""
    given = {"E2E_POLICY_DATA_DIR": str(tmp_path), "POLICY_DATA_DIR": str(tmp_path)}

    def data(*options: str) -> dict[str, Any]:
        result = project.compose(*options, "config", "--format", "json", **given)
        assert result.returncode == 0, result.stderr[-3000:]
        volumes = json.loads(result.stdout)["services"]["opa"]["volumes"]
        [mount] = [volume for volume in volumes if volume["target"] == "/policy/data"]
        assert len(volumes) == 3
        return mount

    replaced = data(*project.options["e2e"])
    assert (replaced["source"], replaced["read_only"]) == (str(tmp_path), True)
    assert replaced["bind"]["create_host_path"] is False
    assert data()["source"] == str(ROOT / "packages/policy/data")


def test_context_packages_come_from_the_named_directory(project: Project, tmp_path: Path) -> None:
    # 종단 시험이 고친 패키지로 다시 띄울 때 쓰는 길이다. 컨테이너 안의 경로는 바뀌지 않는다.
    given = {"CONTEXT_PACKAGES_DIR": str(tmp_path)}
    result = project.compose(*project.options["e2e"], "config", "--format", "json", **given)
    assert result.returncode == 0, result.stderr[-3000:]
    services = json.loads(result.stdout)["services"]
    for name in READERS:
        volumes = services[name]["volumes"]
        sources = {v["target"]: (v["source"], v.get("read_only")) for v in volumes}
        assert sources["/app/packages/context"] == (str(tmp_path), True)
        assert services[name]["environment"]["CONTEXT_PACKAGES_DIR"] == "/app/packages/context"
    # 디렉터리가 없으면 Docker가 빈 디렉터리를 만들어 붙이지 않고 멈춘다.
    for name in READERS:
        mount = next(v for v in services[name]["volumes"] if v["target"] == "/app/packages/context")
        assert mount["bind"]["create_host_path"] is False


@pytest.mark.parametrize("name", ["SESSION_KEY", "POSTGRES_PASSWORD", "RUNTIME_UID"])
def test_missing_secret_stops_compose(project: Project, name: str) -> None:
    result = project.compose("config", "--quiet", **{name: ""})
    assert result.returncode != 0
    assert name in result.stderr


def test_missing_model_settings_do_not_stop_compose(project: Project) -> None:
    empty = dict.fromkeys(("MODEL_BASE_URL", "MODEL_NAME", "MODEL_API_KEY"), "")
    assert project.compose("config", "--quiet", **empty).returncode == 0


# --- 실제로 띄운 네트워크

PORT = 9000
LISTEN = f"""
import socket, time
server = socket.create_server(("0.0.0.0", {PORT}))
while True:
    server.accept()[0].close()
"""
CONNECT = """
import json, socket, sys
from concurrent.futures import ThreadPoolExecutor
def reachable(target):
    try:
        socket.create_connection(target, 2).close()
        return True
    except OSError:
        return False
targets = json.loads(sys.argv[1])
with ThreadPoolExecutor(32) as pool:
    print(json.dumps(list(pool.map(reachable, targets))))
"""


def docker(*args: str) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[-3000:]
    return result.stdout


class Places:
    """서비스 자리의 임시 컨테이너와, 네트워크마다 그것에만 붙인 `only-` 컨테이너."""

    def __init__(self, name: str, config: dict[str, Any], directory: Path) -> None:
        networks = {
            n: {k: v for k, v in (c or {}).items() if k != "name"}
            for n, c in config["networks"].items()
        }
        members = {name: list(service["networks"]) for name, service in config["services"].items()}
        members |= {f"only-{network}": [network] for network in networks}
        place = {"image": IMAGE, "command": ["python", "-c", LISTEN], "init": True}
        services = {name: place | {"networks": attached} for name, attached in members.items()}
        self.members = members
        self.name = name
        self.file = directory / "places.json"
        self.file.write_text(json.dumps({"services": services, "networks": networks}))

    def compose(self, *args: str) -> str:
        return docker("compose", "-p", self.name, "-f", str(self.file), *args)

    def start(self) -> None:
        self.compose("up", "--detach", "--wait")
        self.addresses = {}
        for place in self.members:
            inspected = json.loads(docker("inspect", self.container(place)))[0]
            for network, settings in inspected["NetworkSettings"]["Networks"].items():
                short = network.removeprefix(f"{self.name}_")
                self.addresses[place, short] = settings["IPAddress"]

    def container(self, place: str) -> str:
        return f"{self.name}-{place}-1"

    def reachable(self, source: str, targets: list[tuple[str, int]]) -> list[bool]:
        return json.loads(
            docker("exec", self.container(source), "python", "-c", CONNECT, json.dumps(targets))
        )


@pytest.fixture(scope="module")
def places(images: None, project: Project, tmp_path_factory: Any) -> Iterator[Places]:
    name = f"aiagenthub-test-{secrets.token_hex(4)}"
    places = Places(name, project.config("langfuse"), tmp_path_factory.mktemp("places"))
    try:
        places.start()
        yield places
    finally:
        places.compose("down", "--volumes", "--timeout", "1")


def test_runtime_cannot_reach_the_ledger_but_reaches_the_gateway(places: Places) -> None:
    ledger = [
        (address, PORT)
        for (place, _), address in places.addresses.items()
        if place == "expense-ledger"
    ]
    assert len(ledger) == 2
    assert places.reachable("runtime", ledger) == [False, False]
    assert places.reachable("runtime", [("expense-ledger", PORT), ("gateway", PORT)]) == [
        False,
        True,
    ]
    assert places.reachable("gateway", [("expense-ledger", PORT)]) == [True]


def test_runtime_cannot_reach_the_check_service(places: Places) -> None:
    # 검사 서비스는 부르는 쪽을 확인하지 않는다.
    # 하네스의 자리에서 닿으면 신원을 지어내 판정을 묻고
    # 판정 기록을 쓰게 할 수 있다. 이름으로도 주소로도 닿지 않아야 한다.
    check = [
        (address, PORT)
        for (place, _), address in places.addresses.items()
        if place == "contract-check"
    ]
    # tools와 policy의 주소 둘이다. 승인 창구가 붙는 policy-approval에는 없다.
    assert len(check) == 2
    assert places.reachable("runtime", [*check, ("contract-check", PORT)]) == [False] * 3
    assert places.reachable("gateway", [("contract-check", PORT)]) == [True]
    assert places.reachable("contract-check", [("expense-ledger", PORT)]) == [True]
    # 검사 서비스의 자리에서는 DB와 하네스에 닿지 않는다.
    assert places.reachable("contract-check", [("postgres", PORT), ("runtime", PORT)]) == [
        False,
        False,
    ]


def test_only_the_asking_services_reach_the_policy_engine(places: Places) -> None:
    # 정책 엔진은 부르는 쪽을 확인하지 않는다. 하네스나 게이트웨이, 원장 MCP 서버의 자리에서 닿으면
    # 누가 무엇을 할 수 있는지를 마음대로 물어볼 수 있다. 이름으로도 주소로도 닿지 않아야 한다.
    opa = [(address, PORT) for (place, _), address in places.addresses.items() if place == "opa"]
    assert len(opa) == 2
    outside = ("runtime", "gateway", "expense-ledger", "expense-ledger-writer", "postgres")
    for place in (*outside, "migrate"):
        assert places.reachable(place, [*opa, ("opa", PORT)]) == [False] * 3, place
    for place in ("contract-check", "approvals"):
        assert places.reachable(place, [("opa", PORT)]) == [True], place
    # 정책 엔진의 자리에서는 묻는 서비스 말고 어디에도 닿지 않는다.
    assert places.reachable("opa", [(name, PORT) for name in outside]) == [False] * len(outside)


def test_agent_side_cannot_reach_the_approval_side(places: Places) -> None:
    # 승인 창구는 요청에 적힌 이름을 믿고(단계 1) 실행 서비스는 부르는 쪽을 확인하지 않는다.
    # 에이전트의 호출이 지나는 자리에서 닿으면 승인을 지어낼 수 있다. 이름으로도 주소로도 막는다.
    desk = ("approvals", "expense-ledger-writer")
    targets = [
        (address, PORT) for (place, _), address in places.addresses.items() if place in desk
    ] + [(name, PORT) for name in desk]
    assert len(targets) == 7
    for place in ("runtime", "gateway", "contract-check", "expense-ledger", "migrate"):
        assert places.reachable(place, targets) == [False] * len(targets), place
    # 정해 둔 길은 열려 있다. 승인 창구는 DB에 닿지 않는다.
    writer = ("expense-ledger-writer", PORT)
    assert places.reachable("approvals", [writer, ("postgres", PORT)]) == [True, False]
    assert places.reachable("expense-ledger-writer", [("postgres", PORT)]) == [True]


def test_containers_connect_only_through_shared_networks(places: Places) -> None:
    targets = list(places.addresses.items())
    addresses = [(address, PORT) for _, address in targets]
    with ThreadPoolExecutor(6) as pool:
        reached_from = list(pool.map(lambda s: places.reachable(s, addresses), places.members))
    for (source, attached), results in zip(places.members.items(), reached_from, strict=True):
        for ((place, network), _), reached in zip(targets, results, strict=True):
            assert reached == (network in attached), f"{source} -> {place} ({network})"


def test_internal_networks_have_no_way_out(places: Places) -> None:
    # 이 컴퓨터의 바깥쪽 주소를 "바깥"으로 쓴다. 인터넷에 기대지 않고, edge에서 닿는 것으로
    # 시험이 제대로 도는지도 함께 본다.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    with socket.create_server((address, 0)) as server:
        outside = (address, server.getsockname()[1])
        reached = {
            network: places.reachable(f"only-{network}", [outside]) == [True]
            for network in FULL - {"postgres-port", "approvals-port", "langfuse-ui"}
        }
    assert reached == {network: network == "edge" for network in reached}


# --- 실제 이미지로 띄운 서비스


@pytest.fixture(scope="module")
def running(images: None, project: Project) -> Iterator[Project]:
    try:
        result = project.up()
        assert result.returncode == 0, result.stderr[-3000:]
        yield project
    finally:
        project.compose("down", "--volumes", "--timeout", "5")


def test_everything_is_up(running: Project) -> None:
    address = running.run("port", "runtime", "8000").strip()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    assert opener.open(f"http://{address}/healthz", timeout=5).status == 200
    assert "migrate.finished" in running.run("logs", "migrate")


def test_up_again_keeps_the_unchanged_services(running: Project) -> None:
    def containers() -> dict[str, str]:
        names = running.run("config", "--services").split()
        return {n: running.run("ps", "--quiet", n).strip() for n in names if n != "migrate"}

    def image() -> str:
        return docker("image", "inspect", "--format", "{{.Id}}", IMAGE)

    before, built = containers(), image()
    assert all(before.values())
    result = running.up()
    assert result.returncode == 0, result.stderr[-3000:]
    after = containers()
    # Compose의 버전에 따라 ID가 달라져도 다시 만들지 않는 것이 있어 따로 본다.
    assert image() == built
    # 셋은 부를 때마다 함께 새로 만든다(infra/tools/up.sh).
    made = {name for name in before if before[name] != after[name]}
    assert made == {"gateway", "contract-check", "opa"}


def test_missing_model_settings_are_named(running: Project) -> None:
    # 구성을 하나 더 띄우면 Docker가 나눠 줄 네트워크 주소가 모자랄 수 있어 띄워 둔 것으로 한다.
    try:
        result = running.up(MODEL_BASE_URL="", MODEL_API_KEY="")
        assert result.returncode != 0
        named = set(re.findall(r'"variable": "(\w+)"', result.stderr))
        assert named == {"MODEL_BASE_URL", "MODEL_API_KEY"}
    finally:
        assert running.up().returncode == 0


def test_gateway_listens_only_on_the_mcp_port(running: Project) -> None:
    user, ports = listening_ports(running, "gateway")
    assert user == "10002" and ports == {9102}


def test_gateway_cannot_change_its_settings(running: Project) -> None:
    for name in ("config.yaml", "jwks.json", "entrypoint.sh"):
        script = f": >> /etc/agentgateway/{name}"
        assert running.compose("exec", "-T", "gateway", "sh", "-c", script).returncode != 0
    running.run("exec", "-T", "gateway", "test", "-f", "/var/log/agentgateway/audit.log")


def listening_ports(running: Project, service: str) -> tuple[str, set[int]]:
    """컨테이너의 사용자 번호와 듣고 있는 TCP 포트. Docker의 내부 DNS(127.0.0.11)는 뺀다."""
    # IPv6가 있는 곳(GitHub CI)에서는 gRPC가 0.0.0.0을 [::]로 열어 tcp6에만 나온다.
    # /proc의 파일은 크기가 0으로 보여 test -s로는 가릴 수 없다. 없으면 오류만 버린다.
    script = "id -u; cat /proc/net/tcp; cat /proc/net/tcp6 2>/dev/null; true"
    user, *lines = running.run("exec", "-T", service, "sh", "-c", script).splitlines()
    listening = {fields[1] for line in lines if (fields := line.split())[3:4] == ["0A"]}
    ports = {
        int(entry.split(":")[1], 16) for entry in listening if not entry.startswith("0B00007F")
    }
    return user, ports


def test_check_service_runs_with_the_gateways_rules(running: Project) -> None:
    user, ports = listening_ports(running, "contract-check")
    assert user == "10001" and ports == {9103}
    events = [
        json.loads(line)
        for line in running.run("logs", "--no-log-prefix", "contract-check").splitlines()
        if line.startswith("{")
    ]
    names = [event["event"] for event in events]
    assert "service.started" in names and "config.invalid" not in names
    # 무엇에 계약이 걸렸는지는 이 줄로 안다.
    [loaded] = [event for event in events if event["event"] == "contract.loaded"]
    assert loaded["tools"] == ["request_budget_transfer"]
    # 통제 선언에 든 도구. 이 도구의 호출은 정책까지 거친다.
    assert loaded["controlled"] == ["request_budget_transfer"]
    # 게이트웨이와 같은 파일을 읽는다. 글자까지 같다.
    read = "cat /etc/agentgateway/config.yaml"
    assert running.run("exec", "-T", "contract-check", "sh", "-c", read) == running.run(
        "exec", "-T", "gateway", "sh", "-c", read
    )
    # 비밀은 하나도 받지 않는다.
    environment = running.run("exec", "-T", "contract-check", "env")
    for value in running.secrets.values():
        assert value not in environment
    assert MODEL_KEY not in environment and "DATABASE" not in environment


POLICY_QUESTION = """
import json, sys, urllib.request
body = json.dumps({"input": json.loads(sys.argv[1])}).encode()
request = urllib.request.Request(
    "http://opa:8181/v1/data/aiagenthub/transfer/request", body,
    {"Content-Type": "application/json"},
)
print(urllib.request.urlopen(request, timeout=3).read().decode())
"""


def ask_policy(running: Project, user: str, amount: int) -> dict[str, Any]:
    # 도구 호출의 입력 그대로다(contracts/tools/expense-ledger.json의 request_budget_transfer).
    arguments = {
        "from_department": "영업2팀",
        "to_department": "영업1팀",
        "expense_item": "국내출장비",
        "quarter": "2026-Q4",
        "amount": amount,
    }
    question = {
        "rule": "request",
        "subject": {"id": user},
        "agent": "expense-agent",
        "tool": "request_budget_transfer",
        "arguments": arguments,
    }
    command = ["exec", "-T", "contract-check", "python", "-c", POLICY_QUESTION]
    return json.loads(running.run(*command, json.dumps(question)))["result"]


def test_policy_engine_answers_the_check_service_with_the_repository_policy(
    running: Project,
) -> None:
    """진짜 OPA 컨테이너가 저장소의 정책과 자료로 답한다. 검사 서비스의 자리에서 묻는다."""
    allowed = ask_policy(running, "fin-kim", 3_000_000)
    assert allowed.keys() == {"allow", "data_version", "identity_source"}
    assert allowed["allow"] is True
    assert re.fullmatch(r"[0-9a-f]{64}", allowed["data_version"])
    for user, amount, reason in (
        ("staff-jung", 100_000, "not_requester"),
        ("fin-kim", 3_000_001, "over_limit"),
    ):
        denied = ask_policy(running, user, amount)
        assert (denied["allow"], denied["reason"]) == (False, reason)
        assert denied["data_version"] == allowed["data_version"]
    # 열어 둔 물음 말고는 답하지 않는다. 자료를 읽거나 고치는 길이 없다.
    script = (
        "import urllib.request, urllib.error\n"
        "for method, path in (('GET', '/v1/data'), ('GET', '/v1/policies'),"
        " ('PUT', '/v1/data/aiagenthub/org'), ('POST', '/v1/data/aiagenthub/org')):\n"
        "    request = urllib.request.Request('http://opa:8181' + path, b'{}', method=method)\n"
        "    try:\n"
        "        print(urllib.request.urlopen(request, timeout=3).status)\n"
        "    except urllib.error.HTTPError as error:\n"
        "        print(error.code)\n"
    )
    codes = running.run("exec", "-T", "contract-check", "python", "-c", script).split()
    assert codes == ["401"] * 4
    # 열려 있는 것은 세 물음이다. 승인 창구의 자리에서도 같다. 그 아래와 옆은 닫혀 있다.
    script = (
        "import urllib.request, urllib.error\n"
        "for name in ('request', 'decide', 'list', '', 'identity_source', 'request/allow'):\n"
        "    url = 'http://opa:8181/v1/data/aiagenthub/transfer/' + name\n"
        "    request = urllib.request.Request(url, b'{\"input\": {}}', method='POST')\n"
        "    try:\n"
        "        print(urllib.request.urlopen(request, timeout=3).status)\n"
        "    except urllib.error.HTTPError as error:\n"
        "        print(error.code)\n"
    )
    codes = running.run("exec", "-T", "approvals", "python", "-c", script).split()
    assert codes == ["200"] * 3 + ["401"] * 3


def test_policy_engine_listens_on_one_port_and_changes_nothing(running: Project) -> None:
    user, ports = listening_ports(running, "opa")
    assert user == "10003" and ports == {8181}
    for path in ("/policy/transfer.rego", "/policy/data/new.json", "/policy/new.rego", "/new"):
        script = f": >> {path}"
        assert running.compose("exec", "-T", "opa", "sh", "-c", script).returncode != 0, path
    # 통제 선언은 붙지 않았다. 변수는 이미지가 주는 것 말고 없다.
    assert running.run("exec", "-T", "opa", "ls", "/policy").split() == [
        "authz.rego",
        "data",
        "transfer.rego",
    ]
    names = {line.split("=", 1)[0] for line in running.run("exec", "-T", "opa", "env").splitlines()}
    assert names <= {"PATH", "HOSTNAME", "HOME"}
    # 호스트에 연 포트가 없다.
    assert running.compose("port", "opa", "8181").returncode != 0


def test_only_the_asking_services_reach_the_running_policy_engine(running: Project) -> None:
    script = "import socket; socket.create_connection(('opa', 8181), 3)"
    for service in ("runtime", "expense-ledger", "expense-ledger-writer"):
        assert running.compose("exec", "-T", service, "python", "-c", script).returncode != 0
    open_port = "exec 3<>/dev/tcp/opa/8181"
    assert running.compose("exec", "-T", "gateway", "bash", "-c", open_port).returncode != 0
    for service in ("contract-check", "approvals"):
        assert running.compose("exec", "-T", service, "python", "-c", script).returncode == 0


def test_check_service_writes_only_its_decision_log(running: Project) -> None:
    for path in (
        "/etc/agentgateway/config.yaml",
        "/etc/contract-check/controls.yaml",
        "/app/packages/context/new.yaml",
        "/app/new",
    ):
        script = f": >> {path}"
        assert running.compose("exec", "-T", "contract-check", "sh", "-c", script).returncode != 0
    # 시작할 때 판정 기록 파일을 만들어 본다. 디렉터리는 검사 서비스만 읽고 쓴다.
    listed = running.run(
        "exec", "-T", "contract-check", "stat", "-c", "%a %u %n",
        "/var/log/contract-check", "/var/log/contract-check/decisions.jsonl",
    )  # fmt: skip
    assert listed.splitlines() == [
        "700 10001 /var/log/contract-check",
        "640 10001 /var/log/contract-check/decisions.jsonl",
    ]


def test_only_the_gateway_reaches_the_check_service(running: Project) -> None:
    # 실제로 띄운 컨테이너에서 본다.
    # 임시 컨테이너로 보는 시험(places)은 구성의 네트워크만 옮긴 것이다.
    script = "import socket; socket.create_connection(('contract-check', 9103), 3)"
    assert running.compose("exec", "-T", "runtime", "python", "-c", script).returncode != 0
    assert running.compose("exec", "-T", "expense-ledger", "python", "-c", script).returncode == 0
    open_port = "exec 3<>/dev/tcp/contract-check/9103"
    assert running.compose("exec", "-T", "gateway", "bash", "-c", open_port).returncode == 0
    # 호스트에 연 포트가 없다.
    assert running.compose("port", "contract-check", "9103").returncode != 0


def test_ledger_reads_the_public_keys_and_connects_as_the_intake_role(running: Project) -> None:
    script = (
        "import json, os, psycopg;"
        "keys = json.load(open(os.environ['TOOL_TOKEN_JWKS_FILE']))['keys'];"
        "assert all('d' not in key for key in keys);"
        "conn = psycopg.connect(os.environ['LEDGER_INTAKE_DATABASE_URL']);"
        "print(conn.execute('SELECT current_user').fetchone()[0], len(keys))"
    )
    output = running.run("exec", "-T", "expense-ledger", "python", "-c", script)
    assert output.split() == ["ledger_intake", "1"]
    # 공개 키는 고치지 못하고, 서명하는 개인 키는 이 컨테이너에 없다.
    write = ": >> /etc/expense-ledger/jwks.json"
    assert running.compose("exec", "-T", "expense-ledger", "sh", "-c", write).returncode != 0
    environment = running.run("exec", "-T", "expense-ledger", "env")
    assert "TOOL_TOKEN_PRIVATE_KEY_FILE" not in environment
    assert running.secrets["LEDGER_WRITER_DB_PASSWORD"] not in environment
    find = "find / -xdev -name tool-token.pem 2>/dev/null | wc -l"
    assert running.run("exec", "-T", "expense-ledger", "sh", "-c", find).strip() == "0"


def test_runtime_image_reads_its_key_and_definitions(running: Project) -> None:
    script = (
        "import os, aiagenthub_db, expense_ledger;"
        "from aiagenthub_api import config; config.load(os.environ);"
        "print(os.getuid(), open('/app/packages/agent-defs/expense-agent/agent.yaml').read())"
    )
    output = running.run("run", "--rm", "--no-deps", "-T", "runtime", "python", "-c", script)
    user, definition = output.split(" ", 1)
    assert user == running.secrets["RUNTIME_UID"]
    assert (
        definition.strip()
        == (ROOT / "packages/agent-defs/expense-agent/agent.yaml")
        .read_text(encoding="utf-8")
        .strip()
    )


@pytest.mark.parametrize("service", READERS)
def test_context_packages_are_readable_and_not_writable(running: Project, service: str) -> None:
    script = (
        "import os, pathlib, aiagenthub_context;"
        "base = pathlib.Path(os.environ['CONTEXT_PACKAGES_DIR']);"
        "print(os.environ.get('CONTEXT_PACKAGE'));"
        "print((base / 'finance-budget/package.yaml').read_text(encoding='utf-8'))"
    )
    output = running.run("exec", "-T", service, "python", "-c", script)
    package, text = output.split("\n", 1)
    assert package == ("finance-budget" if service in NAMED else "None")
    source = ROOT / "packages/context/finance-budget/package.yaml"
    assert text.strip() == source.read_text(encoding="utf-8").strip()
    for write in (
        "open('/app/packages/context/finance-budget/package.yaml', 'a')",
        "open('/app/packages/context/new.yaml', 'w')",
        "os.unlink('/app/packages/context/finance-budget/package.yaml')",
    ):
        script = f"import os\ntry:\n    {write}\nexcept OSError as error:\n    print(error.errno)"
        # 30은 EROFS(읽기 전용 파일 시스템), 13은 EACCES다. 파일의 주인이 다르면 13이 먼저 난다.
        assert running.run("exec", "-T", service, "python", "-c", script).strip() in {"13", "30"}
    # 파일의 주인과 같은 사용자로 돌아도 막히는지는 붙인 방식으로 본다.
    mounts = running.run("exec", "-T", service, "cat", "/proc/self/mounts").splitlines()
    (options,) = [line.split()[3] for line in mounts if line.split()[1] == "/app/packages/context"]
    assert "ro" in options.split(",")


def test_image_has_the_check_service_and_its_grpc_code(running: Project) -> None:
    # 검사 서비스는 같은 이미지로 띄운다.
    script = (
        "import grpc, yaml, mcp, aiagenthub_context, aiagenthub_contract_check;"
        "from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc;"
        "print(ext_mcp_pb2.DESCRIPTOR.services_by_name['ExtMcp'].full_name)"
    )
    command = ["run", "--rm", "--no-deps", "-T", "migrate", "python", "-c", script]
    assert running.run(*command).strip() == "agentgateway.dev.ext_mcp.ExtMcp"


def test_database_is_prepared_with_the_generated_passwords(running: Project) -> None:
    running.run("run", "--rm", "-T", "migrate")
    script = (
        "import os, psycopg;"
        "row = psycopg.connect(os.environ['DATABASE_URL']).execute("
        "\"select current_user, has_schema_privilege('ledger', 'usage')\").fetchone();"
        "print(row)"
    )
    output = running.run("run", "--rm", "--no-deps", "-T", "runtime", "python", "-c", script)
    assert output.strip() == "('runtime', False)"


def test_other_users_cannot_read_the_private_key(running: Project) -> None:
    command = ["run", "--rm", "--no-deps", "-T", "--user", "10099:10001", "runtime"]
    result = running.compose(*command, "cat", "/run/secrets/tool-token.pem")
    assert result.returncode != 0
    assert "Permission denied" in result.stderr
    assert "PRIVATE KEY" not in result.stdout


def test_up_restarts_the_services_that_read_an_old_package(
    running: Project, tmp_path: Path
) -> None:
    packages = tmp_path / "packages"
    shutil.copytree(ROOT / "packages/context", packages)
    # 컨테이너의 사용자가 읽을 수 있어야 한다.
    for path in [tmp_path, packages, *packages.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)
    given = {"CONTEXT_PACKAGES_DIR": str(packages)}

    def versions() -> set[str]:
        found = set()
        for service in READERS:
            lines = running.run("logs", "--no-log-prefix", "--no-color", service).splitlines()
            found.add(json.loads([li for li in lines if "context.loaded" in li][-1])["version"])
        return found

    try:
        result = running.up(**given)
        assert result.returncode == 0, result.stderr[-3000:]
        before = versions()
        assert len(before) == 1
        package = packages / "finance-budget/package.yaml"
        text = package.read_text(encoding="utf-8")
        # "잔액"이 가리키는 지표. 주석만 바꾸면 판이 달라지지 않는다.
        changed = text.replace("metric: available_balance", "metric: execution_balance", 1)
        assert changed != text
        package.write_text(changed, encoding="utf-8")
        result = running.up(**given)
        assert result.returncode == 0, result.stderr[-3000:]
        after = versions()
        assert len(after) == 1 and after != before
    finally:
        assert running.up().returncode == 0


# --- 승인과 실행(M3)

AGENT_SIDE = ("runtime", "gateway", "expense-ledger")
RESOLVE = "getent hosts {name} >/dev/null && echo yes || echo no"


def test_agent_side_does_not_know_the_names_of_the_approval_side(running: Project) -> None:
    def resolves(service: str, name: str) -> bool:
        script = RESOLVE.format(name=name)
        return running.run("exec", "-T", service, "sh", "-c", script).strip() == "yes"

    for service in AGENT_SIDE:
        for name in ("approvals", "expense-ledger-writer", "opa"):
            assert not resolves(service, name), (service, name)
    # 검사 서비스도 정책 엔진만 안다. 승인 창구의 이름은 모른다.
    assert [resolves("contract-check", name) for name in ("opa", "approvals")] == [True, False]
    # 같은 방법이 정해 둔 길의 이름은 찾아낸다.
    assert resolves("gateway", "expense-ledger") and resolves("approvals", "expense-ledger-writer")
    assert not resolves("approvals", "postgres")


def test_deciding_services_run_with_only_what_they_need(running: Project) -> None:
    for service, port in (("approvals", 8010), ("expense-ledger-writer", 9104)):
        user, ports = listening_ports(running, service)
        assert user == "10001" and ports == {port}, service
    environment = running.run("exec", "-T", "approvals", "env")
    assert not [name for name, value in running.secrets.items() if value in environment]
    assert MODEL_KEY not in environment and "DATABASE" not in environment
    script = (
        "import os, psycopg;"
        "print(psycopg.connect(os.environ['LEDGER_WRITER_DATABASE_URL'])"
        ".execute('SELECT current_user').fetchone()[0])"
    )
    output = running.run("exec", "-T", "expense-ledger-writer", "python", "-c", script)
    assert output.strip() == "ledger_writer"
    # 실행 서비스의 포트는 호스트에 없다. 승인 창구의 것은 루프백에만 있다.
    assert running.compose("port", "expense-ledger-writer", "9104").returncode != 0
    assert running.run("port", "approvals", "8010").startswith("127.0.0.1:")
    # 기록의 디렉터리는 승인 창구만 읽고 쓴다.
    listed = running.run("exec", "-T", "approvals", "stat", "-c", "%a %u", "/var/log/approvals")
    assert listed.strip() == "700 10001"


# 하네스의 자리에서 하네스처럼 게이트웨이를 부른다. 토큰은 runtime의 개인 키로 서명한다.
CALL_AS_HARNESS = """
import asyncio, json, os, sys, uuid
from pathlib import Path
from aiagenthub_api.tokens import TokenSigner
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

async def main(user, tool, arguments):
    key = Path(os.environ["TOOL_TOKEN_PRIVATE_KEY_FILE"]).read_bytes()
    token = TokenSigner(key, os.environ["TOOL_TOKEN_KEY_ID"]).sign(
        subject=user, agent_id="expense-agent",
        session_id=str(uuid.uuid4()), run_id=str(uuid.uuid4()))
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tool-Call-Id": str(uuid.uuid4()), "X-Tool-Step-Id": str(uuid.uuid4()),
        "traceparent": f"00-{uuid.uuid4().hex}-{uuid.uuid4().hex[:16]}-01"}
    async with create_mcp_http_client(headers=headers) as http:
        transport = streamable_http_client(os.environ["MCP_GATEWAY_URL"], http_client=http)
        async with Client(transport, validate_tool_results=False) as client:
            result = await client.call_tool(tool, arguments)
            text = "".join(getattr(item, "text", "") for item in result.content)
            error = text if result.is_error else None
            return {"error": error, "content": result.structured_content}

print(json.dumps(asyncio.run(asyncio.wait_for(main(*json.loads(sys.argv[1])), 40))))
"""


def call_tool(running: Project, user: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    given = json.dumps([user, tool, arguments])
    answer = json.loads(
        running.run("exec", "-T", "runtime", "python", "-c", CALL_AS_HARNESS, given)
    )
    return answer


# docs/prd/prd-m3.md의 T1
T1 = {
    "from_department": "영업2팀",
    "to_department": "영업3팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 500_000,
}


def available(running: Project, department: str) -> int:
    cell = {"department": department, "expense_item": "국내출장비", "quarter": "2026-Q4"}
    answer = call_tool(running, "fin-kim", "get_budget_status", cell)
    assert answer["error"] is None
    return answer["content"]["available"]


def decide(running: Project, user: str, *command: str) -> subprocess.CompletedProcess[str]:
    """승인권자의 명령을 이 컴퓨터에서 부른다. 루프백의 포트로 간다."""
    address = running.run("port", "approvals", "8010").strip()
    cli = [sys.executable, "-m", "aiagenthub_approvals.cli", "--url", f"http://{address}"]
    return subprocess.run(
        [*cli, "--user", user, "--json", *command], capture_output=True, text=True
    )


def reset_ledger(running: Project) -> subprocess.CompletedProcess[str]:
    command = ["make", "reset-ledger", f"COMPOSE={COMPOSE} -p {running.name}"]
    return subprocess.run(command, cwd=ROOT, env=running.env, capture_output=True, text=True)


def request_t1(running: Project) -> str:
    answer = call_tool(running, "fin-kim", "request_budget_transfer", T1)
    assert answer["error"] is None
    return answer["content"]["request_id"]


def test_transfer_is_requested_approved_executed_and_reset(running: Project) -> None:
    """신청, 승인, 실행이 띄운 구성에서 끝까지 돈다. 되돌리는 명령 뒤에는 처음 값이다."""
    first = (available(running, "영업2팀"), available(running, "영업3팀"))
    assert first == (3_900_000, -500_000)
    try:
        request = request_t1(running)
        assert (available(running, "영업2팀"), available(running, "영업3팀")) == first
        # 다른 부서의 책임자는 승인하지 못하고 원장은 그대로다.
        refused = decide(running, "lead-yoon", "approve", request)
        assert refused.returncode == 1 and "not_permitted" in refused.stderr
        assert (available(running, "영업2팀"), available(running, "영업3팀")) == first

        approved = decide(running, "lead-park", "approve", request)
        assert approved.returncode == 0, approved.stderr
        answer = json.loads(approved.stdout)
        assert (answer["status"], answer["applied"]) == ("executed", True)
        assert (available(running, "영업2팀"), available(running, "영업3팀")) == (3_400_000, 0)
        # 거부된 시도와 받아들인 결정이 기록에 남는다.
        lines = running.run("exec", "-T", "approvals", "cat", "/var/log/approvals/approvals.jsonl")
        kinds = [json.loads(line)["kind"] for line in lines.splitlines() if request in line]
        assert kinds == ["attempt", "attempt", "result"]
    finally:
        result = reset_ledger(running)
    assert result.returncode == 0, result.stderr
    assert (available(running, "영업2팀"), available(running, "영업3팀")) == first
    assert decide(running, "lead-park", "show", request).returncode == 1


def test_missing_neighbours_never_skip_the_controls(running: Project) -> None:
    """어느 것이 없어도 그동안의 요청이 거부될 뿐이다. 다시 뜨면 다시 띄우지 않은 쪽도 이어진다."""
    names = ("opa", "expense-ledger-writer")
    first = (available(running, "영업2팀"), available(running, "영업3팀"))
    try:
        request = request_t1(running)
        for stopped, code in zip(names, ("policy_unavailable", "ledger_unavailable"), strict=True):
            running.run("stop", stopped)
            answer = decide(running, "lead-park", "approve", request)
            assert answer.returncode == 1 and code in answer.stderr, answer.stderr
            if stopped == "opa":
                # 신청도 접수되지 않는다. 조회는 된다.
                denied = call_tool(running, "fin-kim", "request_budget_transfer", T1)
                assert "policy_unchecked" in denied["error"]
            assert (available(running, "영업2팀"), available(running, "영업3팀")) == first
            running.run("up", "--detach", "--wait", "--no-deps", stopped)
        assert decide(running, "lead-park", "approve", request).returncode == 0
        assert available(running, "영업3팀") == 0
    finally:
        running.run("up", "--detach", "--wait", "--no-deps", *names)
        assert reset_ledger(running).returncode == 0


POLICY_FILE = """
services:
  opa:
    volumes:
      - type: bind
        source: {source}
        target: /policy/data
        read_only: true
        bind: {{ create_host_path: false }}
"""


def test_up_shows_changed_policy_data_to_the_policy_engine(
    running: Project, tmp_path: Path
) -> None:
    """한도를 낮추고 make up을 다시 부르면 새 한도로 판정한다. 파일의 내용만 바뀐다."""
    data = tmp_path / "data"
    shutil.copytree(ROOT / "packages/policy/data", data)
    for path in [tmp_path, data, *data.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)
    override = tmp_path / "override.yaml"
    override.write_text(POLICY_FILE.format(source=data), encoding="utf-8")
    options = ["-f", str(override)]
    try:
        result = running.up(*options)
        assert result.returncode == 0, result.stderr[-3000:]
        before = ask_policy(running, "fin-kim", 500_000)
        assert before["allow"] is True
        file = data / "aiagenthub/org/data.json"
        content = json.loads(file.read_text(encoding="utf-8"))
        content["transfer"]["per_request_limit"] = 400_000
        file.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
        # 다시 띄우기 전에는 옛 자료로 판정한다. 그래서 make up이 새로 만들어야 한다.
        assert ask_policy(running, "fin-kim", 500_000) == before
        result = running.up(*options)
        assert result.returncode == 0, result.stderr[-3000:]
        after = ask_policy(running, "fin-kim", 500_000)
        assert (after["allow"], after["reason"]) == (False, "over_limit")
        assert after["data_version"] != before["data_version"]
    finally:
        assert running.up().returncode == 0


# 맨 끝에 둔다. 두 컨테이너를 여러 번 새로 만들고, 끝나면 저장소의 설정으로 되돌린다.
PAIR_CONFIG = """
services:
  gateway:
    volumes: &config
      - type: bind
        source: {source}
        target: /etc/agentgateway/config.yaml
        read_only: true
        bind: {{ create_host_path: false }}
  contract-check:
    volumes: *config
    labels: {{ test.changed: "{changed}" }}
"""


@pytest.mark.parametrize("check_changes", [False, True], ids=["config-only", "with-check-service"])
def test_up_shows_a_replaced_config_to_both_services(
    running: Project, tmp_path: Path, check_changes: bool
) -> None:
    # 저장소의 설정 파일을 건드리지 않으려고 사본을 같은 자리에 붙인다.
    config = tmp_path / "config.yaml"
    original = (ROOT / "services/gateway/config.yaml").read_text(encoding="utf-8")
    config.write_text(original, encoding="utf-8")
    override = tmp_path / "override.yaml"
    override.write_text(PAIR_CONFIG.format(source=config, changed="no"), encoding="utf-8")
    options = ["-f", str(override)]

    def seen(service: str) -> str:
        return running.run(*options, "exec", "-T", service, "cat", "/etc/agentgateway/config.yaml")

    try:
        result = running.up(*options)
        assert result.returncode == 0, result.stderr[-3000:]
        assert seen("gateway") == seen("contract-check") == original

        # git checkout, git pull처럼 새 파일을 만들어 이름을 옮긴다.
        # 떠 있는 컨테이너에는 보이지 않는다.
        replaced = original + "# 바꿔치기한 뒤의 설정\n"
        new = tmp_path / "config.new"
        new.write_text(replaced, encoding="utf-8")
        new.replace(config)
        assert seen("gateway") == seen("contract-check") == original
        if check_changes:
            # 이미지가 바뀐 때처럼 docker compose가 contract-check만 다시 만들 까닭을 준다.
            override.write_text(PAIR_CONFIG.format(source=config, changed="yes"), encoding="utf-8")

        result = running.up(*options)
        assert result.returncode == 0, result.stderr[-3000:]
        assert seen("gateway") == replaced
        assert seen("contract-check") == replaced
        logs = running.run(*options, "logs", "--no-log-prefix", "contract-check")
        assert "service.started" in logs and "config.changed" not in logs
    finally:
        assert running.up().returncode == 0
