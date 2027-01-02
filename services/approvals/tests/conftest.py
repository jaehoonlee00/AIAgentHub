import json
import socket
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
import yaml
from aiagenthub_approvals.app import create_app
from aiagenthub_approvals.identity import Identity, LoginIdentity, from_header
from aiagenthub_approvals.jwks import SigningKeys
from aiagenthub_approvals.ledger import Ledger
from aiagenthub_approvals.policy import Policy
from aiagenthub_approvals.record import ApprovalLog
from aiagenthub_approvals.trail import Sources, Trails
from jsonschema import Draft202012Validator

from .fakes import ISSUER, FakeKeycloak, FakeOpa, FakeWriter

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "contracts/approvals"
OPENAPI = yaml.safe_load((CONTRACT / "openapi.yaml").read_text("utf-8"))
RECORD = json.loads((CONTRACT / "approval-record.schema.json").read_text("utf-8"))
WRITER = yaml.safe_load((CONTRACT / "writer.openapi.yaml").read_text("utf-8"))
CHECKER = Draft202012Validator.FORMAT_CHECKER


def matches(instance: Any, name: str) -> None:
    """승인 창구의 답이 계약의 그 스키마에 맞는다."""
    schema = {"$ref": f"#/components/schemas/{name}", "components": OPENAPI["components"]}
    Draft202012Validator(schema, format_checker=CHECKER).validate(instance)


def closed_port() -> int:
    """아무도 듣지 않는 포트."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="session")
def _opa() -> Iterator[FakeOpa]:
    with FakeOpa() as fake:
        yield fake


@pytest.fixture(scope="session")
def _writer() -> Iterator[FakeWriter]:
    with FakeWriter() as fake:
        yield fake


@pytest.fixture(scope="session")
def _keycloak() -> Iterator[FakeKeycloak]:
    with FakeKeycloak() as fake:
        yield fake


@pytest.fixture
def keycloak(_keycloak: FakeKeycloak) -> FakeKeycloak:
    _keycloak.reset()
    return _keycloak


@pytest.fixture
def opa(_opa: FakeOpa) -> Iterator[FakeOpa]:
    _opa.reset()
    yield _opa
    assert _opa.broken == []  # 승인 창구가 계약에 맞지 않게 물은 것이 없다


@pytest.fixture
def writer(_writer: FakeWriter) -> FakeWriter:
    _writer.reset()
    return _writer


@dataclass
class Desk:
    """한 프로세스 안에서 도는 승인 창구. 가짜 둘에는 진짜 HTTP로 붙는다."""

    client: httpx.AsyncClient
    log: Path
    audit_log: Path
    decision_log: Path

    async def call(
        self, method: str, path: str, user: str | None = "lead-park", **options: Any
    ) -> httpx.Response:
        headers = dict(options.pop("headers", {}))
        if user is not None:
            headers["X-User-Id"] = user
        response = await self.client.request(method, path, headers=headers, **options)
        if response.status_code != 200:
            assert response.headers["content-type"] == "application/problem+json"
            matches(response.json(), "Problem")
            assert response.json()["status"] == response.status_code
        return response

    async def approve(self, request_id: str, user: str | None = "lead-park") -> httpx.Response:
        return await self.call("POST", f"/v1/transfer-requests/{request_id}/approve", user)

    async def reject(
        self, request_id: str, user: str | None = "lead-park", reason: str = "이번 분기에는 어렵다"
    ) -> httpx.Response:
        path = f"/v1/transfer-requests/{request_id}/reject"
        return await self.call("POST", path, user, json={"reason": reason})

    async def trail(self, request_id: str, user: str | None = "lead-park") -> httpx.Response:
        response = await self.call("GET", f"/v1/transfer-requests/{request_id}/trail", user)
        if response.status_code == 200:
            matches(response.json(), "Trail")
        return response

    async def decide(self, action: str, request_id: str, user: str) -> httpx.Response:
        return await (self.approve if action == "approve" else self.reject)(request_id, user)

    def records(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        text = self.log.read_bytes().decode("ascii")
        assert text == "" or text.endswith("\n")
        records = [json.loads(line) for line in text.splitlines()]
        for record in records:
            Draft202012Validator(RECORD, format_checker=CHECKER).validate(record)
        return records


def refusal(response: httpx.Response) -> tuple[int, str, str | None]:
    body = response.json()
    return response.status_code, body["code"], body.get("reason")


async def open_desk(
    policy_url: str, writer_url: str, log: Path, jwks_url: str | None = None
) -> AsyncIterator[Desk]:
    """jwks_url을 주면 로그인 토큰으로 사람을 얻는다(oidc). 없으면 X-User-Id다(header)."""
    log.parent.mkdir(exist_ok=True)
    timeout = httpx2.Timeout(None, connect=2)
    async with httpx2.AsyncClient(trust_env=False, timeout=timeout) as http:
        records = ApprovalLog(log)
        records.probe()
        identify: Identity = from_header
        if jwks_url is not None:
            identify = LoginIdentity(ISSUER, SigningKeys(http, jwks_url))
        # 처리 기록이 읽을 두 파일. 만들지는 않는다. 있어야 하는 시험이 쓴다.
        audit, decisions = log.with_name("audit.log"), log.with_name("decisions.jsonl")
        trails = Trails(Sources(audit=audit, decisions=decisions, approvals=log))
        policy, ledger = Policy(http, policy_url), Ledger(http, writer_url)
        app = create_app(identify, policy, ledger, records, trails)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://desk") as client:
            yield Desk(client, log, audit, decisions)


@pytest.fixture
async def desk(opa: FakeOpa, writer: FakeWriter, tmp_path: Path) -> AsyncIterator[Desk]:
    async for opened in open_desk(opa.url, writer.url, tmp_path / "records" / "approvals.jsonl"):
        yield opened
