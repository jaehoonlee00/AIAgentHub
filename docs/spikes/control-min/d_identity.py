# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""로그인과 금고. Keycloak 26.8.4와 OpenBao 2.7.4가 이 환경에서 뜨고, 지금의 구성과 만나는 곳이 어떤지 본다.

    AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) \
        uv run --no-sync python docs/spikes/control-min/d_identity.py

Docker와 PostgreSQL 18(127.0.0.1:55432)이 떠 있어야 한다. 두 서비스는 개발 모드로 호스트 네트워크에 띄우고 끝나면 지운다.
비밀번호와 토큰은 이 파일에서 지어낸 값이고 컨테이너와 함께 사라진다.
"""

import asyncio
import json
import logging
import os
import secrets
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import jwt
import psycopg
import yaml
from aiagenthub_harness.gateway import gateway_tool, reported_error
from mcp.types import Tool

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
KEYCLOAK = "http://127.0.0.1:18080"
BAO = "http://127.0.0.1:18200"
ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:local-only@127.0.0.1:55432/postgres"
)
PASSWORD = secrets.token_urlsafe(12)
ROOT_TOKEN = secrets.token_urlsafe(16)


def http(
    method: str,
    url: str,
    body: Any = None,
    headers: dict[str, str] | None = None,
    form: bool = False,
) -> tuple[int, Any]:
    data = None
    sent = dict(headers or {})
    if body is not None:
        data = urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()
        sent["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    request = urllib.request.Request(url, data, sent, method=method)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({})
    )  # 세션의 프록시를 거치지 않는다
    try:
        with opener.open(request, timeout=30) as answer:
            text = answer.read()
            return answer.status, json.loads(text) if text else None
    except urllib.error.HTTPError as error:
        text = error.read()
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, text.decode()[:200]


def wait(url: str, seconds: int) -> float:
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        try:
            status, _ = http("GET", url)
            if status < 500:
                return time.monotonic() - started
        except OSError:
            pass
        time.sleep(1)
    raise AssertionError(f"{url}이 {seconds}초 안에 답하지 않았다")


def docker(*arguments: str) -> str:
    return subprocess.run(
        ["docker", *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


def keycloak() -> dict[str, Any]:
    docker(
        "run",
        "-d",
        "--name",
        "ctlmin-keycloak",
        "--network",
        "host",
        "-e",
        "KC_BOOTSTRAP_ADMIN_USERNAME=admin",
        "-e",
        f"KC_BOOTSTRAP_ADMIN_PASSWORD={PASSWORD}",
        "keycloak/keycloak:26.8.4",
        "start-dev",
        "--http-port=18080",
        "--http-host=127.0.0.1",
    )
    took = wait(f"{KEYCLOAK}/realms/master", 180)
    memory = docker("stats", "--no-stream", "--format", "{{.MemUsage}}", "ctlmin-keycloak")
    print(f"[keycloak] 개발 모드로 떴다. {took:.0f}초, 메모리 {memory}")
    _, admin = http(
        "POST",
        f"{KEYCLOAK}/realms/master/protocol/openid-connect/token",
        {
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": "admin",
            "password": PASSWORD,
        },
        form=True,
    )
    auth = {"Authorization": f"Bearer {admin['access_token']}"}
    status, _ = http(
        "POST", f"{KEYCLOAK}/admin/realms", {"realm": "aiagenthub", "enabled": True}, auth
    )
    print(f"[keycloak] 영역(realm) 만들기: HTTP {status}")
    # 진입 API가 사용자의 토큰을 받는 클라이언트. 시험이라 비밀번호로 바로 토큰을 받는 방식을 켠다.
    client = {
        "clientId": "aiagenthub-api",
        "publicClient": True,
        "directAccessGrantsEnabled": True,
        "standardFlowEnabled": True,
        "redirectUris": ["http://127.0.0.1:8000/*"],
    }
    status, _ = http("POST", f"{KEYCLOAK}/admin/realms/aiagenthub/clients", client, auth)
    print(f"[keycloak] 클라이언트 만들기: HTTP {status}")
    http("POST", f"{KEYCLOAK}/admin/realms/aiagenthub/roles", {"name": "budget-approver"}, auth)
    user = {
        "username": "finance-01",
        "enabled": True,
        "email": "finance-01@example.test",
        "emailVerified": True,
        "firstName": "재무",
        "lastName": "담당",
        "attributes": {"department": ["영업2팀"]},
        "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}],
    }
    status, _ = http("POST", f"{KEYCLOAK}/admin/realms/aiagenthub/users", user, auth)
    print(f"[keycloak] 사용자 만들기: HTTP {status}")
    _, users = http(
        "GET", f"{KEYCLOAK}/admin/realms/aiagenthub/users?username=finance-01", headers=auth
    )
    _, role = http("GET", f"{KEYCLOAK}/admin/realms/aiagenthub/roles/budget-approver", headers=auth)
    status, _ = http(
        "POST",
        f"{KEYCLOAK}/admin/realms/aiagenthub/users/{users[0]['id']}/role-mappings/realm",
        [role],
        auth,
    )
    print(f"[keycloak] 역할 주기: HTTP {status}")
    status, token = http(
        "POST",
        f"{KEYCLOAK}/realms/aiagenthub/protocol/openid-connect/token",
        {
            "grant_type": "password",
            "client_id": "aiagenthub-api",
            "username": "finance-01",
            "password": PASSWORD,
            "scope": "openid",
        },
        form=True,
    )
    print(f"[keycloak] 사용자의 토큰 받기: HTTP {status}")
    access = token["access_token"]
    # 진입 API가 할 확인. 공개 키는 Keycloak에서 받는다.
    jwks = jwt.PyJWKClient(f"{KEYCLOAK}/realms/aiagenthub/protocol/openid-connect/certs")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(jwks.uri) as answer:
        keys = jwt.PyJWKSet.from_dict(json.load(answer))
    header = jwt.get_unverified_header(access)
    signing = next(k for k in keys.keys if k.key_id == header["kid"])
    claims = jwt.decode(
        access,
        signing.key,
        algorithms=[header["alg"]],
        audience="account",
        issuer=f"{KEYCLOAK}/realms/aiagenthub",
    )
    shown = {
        k: claims.get(k)
        for k in ("iss", "aud", "sub", "preferred_username", "sid", "azp", "act", "run_id")
    }
    print(
        f"[keycloak] 서명 알고리즘 {header['alg']}, PyJWT로 확인됨. 클레임: {json.dumps(shown, ensure_ascii=False)}"
    )
    print(
        f"    realm_access.roles: {claims.get('realm_access', {}).get('roles')}, 그 밖의 키: {sorted(set(claims) - set(shown))}"
    )
    return {"access": access, "claims": claims}


async def gateway_with_keycloak(access: str) -> None:
    """게이트웨이가 Keycloak의 토큰을 바로 받게 해 본다. 발급자만 바꾸고 나머지 규칙은 그대로다."""
    from b_gateway import ledger  # 같은 디렉터리의 가짜 원장

    runs: list[dict[str, Any]] = []
    _, _, target = ledger(runs)
    work = Path(tempfile.mkdtemp())
    text = (ROOT / "services/gateway/config.test.yaml").read_text(encoding="utf-8")
    config = yaml.safe_load(text.replace("http://expense-ledger:9101/mcp", target))
    policies = config["mcp"]["policies"]
    del policies["mcpGuardrails"]
    policies["jwtAuth"] = {
        "mode": "strict",
        "issuer": f"{KEYCLOAK}/realms/aiagenthub",
        "audiences": ["account"],
        "jwks": {"url": f"{KEYCLOAK}/realms/aiagenthub/protocol/openid-connect/certs"},
    }
    for variant in ("규칙 그대로", "require 규칙을 뺌"):
        if variant != "규칙 그대로":
            policies["mcpAuthorization"]["rules"] = [{"allow": "true"}]
        (work / "config.yaml").write_text(
            yaml.safe_dump(config, allow_unicode=True, width=1000), encoding="utf-8"
        )
        audit = work / "audit.log"
        audit.unlink(missing_ok=True)
        process = subprocess.Popen(
            [ROOT / "services/gateway/entrypoint.sh"],
            cwd=work,
            env={
                "PATH": os.environ["PATH"],
                "AGENTGATEWAY_BIN": os.environ["AGENTGATEWAY_BIN"],
                "SESSION_KEY": secrets.token_hex(32),
                "AUDIT_LOG_PATH": str(audit),
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", 9102)) == 0:
                        break
                time.sleep(0.1)
            headers = {"Authorization": f"Bearer {access}", "X-Tool-Call-Id": str(uuid.uuid4())}
            try:
                adapted = await gateway_tool(
                    Tool(name="get_budget_status", inputSchema={"type": "object"}),
                    "http://127.0.0.1:9102/mcp",
                    headers,
                    10,
                )
                seen = (
                    "결과: "
                    + str(
                        await adapted.ainvoke(
                            {
                                "department": "영업1팀",
                                "expense_item": "국내출장비",
                                "quarter": "2026-Q4",
                            }
                        )
                    )[:40]
                )
            except Exception as error:
                seen = (
                    f"isError: {reported_error(error)}"
                    if reported_error(error)
                    else f"(호출 실패) {type(error.__cause__ or error).__name__}"
                )
            await asyncio.sleep(0.5)
            lines = [json.loads(line) for line in audit.read_text().split("\n") if line]
            calls = [line for line in lines if line.get("audit.method") == "tools/call"]
            last = (
                {
                    k: calls[-1].get(k)
                    for k in (
                        "http.status",
                        "reason",
                        "error",
                        "audit.user",
                        "audit.agent",
                        "audit.session_id",
                        "audit.run_id",
                    )
                }
                if calls
                else None
            )
            print(f"[gateway+keycloak] {variant}: {seen} | MCP 서버에서 실행 {len(runs)}번(누적)")
            print(f"    감사 기록의 tools/call 줄: {json.dumps(last, ensure_ascii=False)}")
        finally:
            process.terminate()
            process.wait(15)
            time.sleep(0.5)


def openbao() -> None:
    docker(
        "run",
        "-d",
        "--name",
        "ctlmin-openbao",
        "--network",
        "host",
        "--cap-add",
        "IPC_LOCK",
        "-e",
        f"BAO_DEV_ROOT_TOKEN_ID={ROOT_TOKEN}",
        "-e",
        "BAO_DEV_LISTEN_ADDRESS=127.0.0.1:18200",
        "openbao/openbao:2.7.4",
        "server",
        "-dev",
    )
    took = wait(f"{BAO}/v1/sys/health", 60)
    memory = docker("stats", "--no-stream", "--format", "{{.MemUsage}}", "ctlmin-openbao")
    print(f"[openbao] 개발 모드로 떴다. {took:.0f}초, 메모리 {memory}")
    auth = {"X-Vault-Token": ROOT_TOKEN}
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS control_min_d WITH (FORCE)")
        admin.execute("CREATE DATABASE control_min_d")
    database = ADMIN_URL.rsplit("/", 1)[0] + "/control_min_d"
    with psycopg.connect(database, autocommit=True) as db:
        db.execute("CREATE SCHEMA ledger")
        db.execute("CREATE TABLE ledger.t (x int)")
        db.execute(
            "DO $$ BEGIN CREATE ROLE ledger_writer NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        )
        db.execute("GRANT USAGE ON SCHEMA ledger TO ledger_writer")
        db.execute("GRANT SELECT, INSERT ON ledger.t TO ledger_writer")
    status, _ = http("POST", f"{BAO}/v1/sys/mounts/database", {"type": "database"}, auth)
    print(f"[openbao] database 비밀 엔진 켜기: HTTP {status}")
    info = psycopg.conninfo.conninfo_to_dict(ADMIN_URL)
    connection = {
        "plugin_name": "postgresql-database-plugin",
        "allowed_roles": "ledger-writer",
        "connection_url": f"postgresql://{{{{username}}}}:{{{{password}}}}@{info['host']}:{info['port']}/control_min_d",
        "username": info["user"],
        "password": info["password"],
    }
    status, body = http("POST", f"{BAO}/v1/database/config/ledger", connection, auth)
    print(f"[openbao] PostgreSQL 18.7 연결 설정: HTTP {status} {body if status >= 400 else ''}")
    role = {
        "db_name": "ledger",
        "default_ttl": "60s",
        "max_ttl": "120s",
        "creation_statements": [
            "CREATE ROLE \"{{name}}\" WITH LOGIN PASSWORD '{{password}}' VALID UNTIL '{{expiration}}' IN ROLE ledger_writer;"
        ],
        "revocation_statements": ['DROP ROLE IF EXISTS "{{name}}";'],
    }
    status, body = http("POST", f"{BAO}/v1/database/roles/ledger-writer", role, auth)
    print(f"[openbao] 역할 만들기: HTTP {status} {body if status >= 400 else ''}")
    # MCP 서버가 쓸 토큰은 이 경로만 읽는다.
    policy = 'path "database/creds/ledger-writer" { capabilities = ["read"] }'
    http("PUT", f"{BAO}/v1/sys/policies/acl/ledger-mcp", {"policy": policy}, auth)
    _, issued = http(
        "POST", f"{BAO}/v1/auth/token/create", {"policies": ["ledger-mcp"], "ttl": "10m"}, auth
    )
    service = {"X-Vault-Token": issued["auth"]["client_token"]}
    status, creds = http("GET", f"{BAO}/v1/database/creds/ledger-writer", headers=service)
    print(
        f"[openbao] 좁은 토큰으로 자격증명 받기: HTTP {status}, 임대 {creds['lease_duration']}초, 사용자 이름 {creds['data']['username'][:14]}…"
    )
    status, _ = http("GET", f"{BAO}/v1/database/config/ledger", headers=service)
    print(f"[openbao] 좁은 토큰으로 연결 설정 읽기: HTTP {status}")
    issued_url = f"postgresql://{creds['data']['username']}:{creds['data']['password']}@{info['host']}:{info['port']}/control_min_d"
    with psycopg.connect(issued_url, autocommit=True) as db:
        db.execute("INSERT INTO ledger.t VALUES (1)")
        print(
            "[openbao] 받은 자격증명으로 접속해 한 줄 넣었다:",
            db.execute("SELECT count(*) FROM ledger.t").fetchone(),
        )
        status, _ = http(
            "PUT", f"{BAO}/v1/sys/leases/revoke", {"lease_id": creds["lease_id"]}, auth
        )
        print(f"[openbao] 임대 거두기: HTTP {status}")
        try:
            db.execute("SELECT 1")
            print("[openbao] 거둔 뒤에도 이미 열린 접속은 살아 있다")
        except psycopg.Error as error:
            print(f"[openbao] 거둔 뒤 이미 열린 접속: {type(error).__name__}")
    try:
        psycopg.connect(issued_url, connect_timeout=5).close()
        print("[openbao] 거둔 뒤 새 접속: 된다")
    except psycopg.Error as error:
        print(f"[openbao] 거둔 뒤 새 접속: {type(error).__name__}")


async def main() -> None:
    logging.disable(logging.CRITICAL)
    for name in ("ctlmin-keycloak", "ctlmin-openbao"):
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    try:
        issued = keycloak()
        await gateway_with_keycloak(issued["access"])
        openbao()
    finally:
        for name in ("ctlmin-keycloak", "ctlmin-openbao"):
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)


if __name__ == "__main__":
    asyncio.run(main())
