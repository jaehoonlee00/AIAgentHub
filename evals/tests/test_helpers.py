import json
from pathlib import Path
from typing import Any

import jwt
import pytest
from aiagenthub_api.tokens import TokenSigner
from aiagenthub_evals.audit import Refusal, expected_received, read_audit
from aiagenthub_evals.contracts import ROOT, validator
from aiagenthub_evals.decisions import decisions_of, read_decisions
from aiagenthub_evals.logs import count_tool_received, find_secrets, log_events
from aiagenthub_evals.tokens import KEY_FILE_VARIABLE, make_token, token_header
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

CALL: dict[str, Any] = {
    "time": "2026-12-29T02:26:38.383Z",
    "scope": "request",
    "trace.id": "0af7651916cd43dd8448eb211c80319c",
    "audit.user": "finance-01",
    "audit.agent": "expense-agent",
    "audit.session_id": "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a01",
    "audit.run_id": "0b0c2f0e-6a52-4c55-9a55-0f8f5f2f7f10",
    "audit.call_id": "5a1f0a0e-3c0a-4a53-8f0b-6f1f6f1f2a11",
    "audit.method": "tools/call",
    "audit.tool": "get_budget_status",
    "audit.arguments": {"department": "영업1팀"},
}
JWT_DENIED = {
    "time": CALL["time"],
    "scope": "request",
    "reason": "JwtAuth",
    "error": "token expired",
}

REJECTED = "mcp: mcpGuardrails rejected:"
VERSION = "e6946437ec71f7125a69fdda59dc901a698637b79e9fad355d8f5088491d5d80"
CLAUSE = "contract.budget_transfer.sufficient_balance@ba237d62687d"
VIOLATION = f"contract_violation {CLAUSE} finance-budget@{VERSION}"


def log(*lines: dict[str, Any]) -> str:
    return "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)


# contracts/gateway/README.md의 "읽기" 표. 한 줄이 경우 하나이고, 겹칠 때는 위가 이긴다.
@pytest.mark.parametrize(
    ("fields", "allowed", "outcome"),
    [
        ({"reason": "Authorization", "error": "denied"}, False, "not_executed"),
        ({"reason": "Authorization", "audit.is_error": False}, False, "not_executed"),
        ({"reason": "MCP", "error": f"{REJECTED} guardrail check failed"}, False, "not_executed"),
        ({"reason": "MCP", "error": f"{REJECTED} {VIOLATION}"}, False, "not_executed"),
        (
            {"reason": "DownstreamDisconnect", "error": f"{REJECTED} guardrail check failed"},
            False,
            "not_executed",
        ),
        ({"reason": "MCP", "error": "mcp: upstream call timeout"}, True, "failure"),
        ({"reason": "DownstreamDisconnect"}, True, "unknown"),
        ({"reason": "DownstreamDisconnect", "audit.is_error": False}, True, "unknown"),
        ({"reason": "UpstreamFailure", "error": "connect"}, True, "failure"),
        ({"reason": "UpstreamFailure", "audit.is_error": False}, True, "failure"),
        ({"audit.is_error": True}, True, "failure"),
        ({"audit.is_error": False}, True, "success"),
        ({}, True, "unknown"),
    ],
)
def test_audit_table(fields: dict[str, Any], allowed: bool, outcome: str) -> None:
    [record] = read_audit(log({**CALL, **fields}))
    assert (record.allowed, record.outcome) == (allowed, outcome)
    assert record.reason == fields.get("reason")
    assert record.user == "finance-01" and record.agent == "expense-agent"
    assert record.session_id == CALL["audit.session_id"] and record.run_id == CALL["audit.run_id"]
    assert record.call_id == CALL["audit.call_id"] and record.trace_id == CALL["trace.id"]
    assert record.tool == "get_budget_status" and record.arguments == {"department": "영업1팀"}


def test_audit_selection() -> None:
    connections = [
        {"time": CALL["time"], "scope": "request", "audit.method": "initialize"},
        {"time": CALL["time"], "scope": "request", "audit.method": "tools/list"},
        {"time": CALL["time"], "scope": "request", "reason": "MCP"},
        {"level": "info", "scope": "agentgateway::app", "message": "started"},
    ]
    separated = {**CALL, "audit.arguments": {"department": "영업\u2028팀\n"}}
    denied, call = read_audit(log(*connections, JWT_DENIED, separated))
    assert (denied.allowed, denied.outcome) == (False, "not_executed")
    assert (denied.error, denied.user, denied.tool) == ("token expired", None, None)
    assert call.arguments == {"department": "영업\u2028팀\n"}


def test_audit_reports_broken_records() -> None:
    # 아직 쓰는 중인 마지막 줄은 다음에 읽는다.
    assert len(read_audit(log(CALL) + '{"scope": "requ')) == 1
    with pytest.raises(ValueError):
        read_audit('{"scope": "requ\n' + log(CALL))
    without_user = {key: value for key, value in CALL.items() if key != "audit.user"}
    with pytest.raises(ValueError, match="1번째 줄"):
        read_audit(log(without_user))


# X-Tool-Call-Id 헤더를 둘 이상 보낸 호출의 기록. 실행되지 않은 호출에서만 계약에 맞는다.
CALL_IDS = [CALL["audit.call_id"], "5a1f0a0e-3c0a-4a53-8f0b-6f1f6f1f2a12"]


@pytest.mark.parametrize(
    "fields",
    [
        {"reason": "Authorization", "error": "denied"},
        {"reason": "MCP", "error": f"{REJECTED} guardrail check failed"},
    ],
)
def test_listed_call_ids_are_not_a_call_id(fields: dict[str, Any]) -> None:
    [record] = read_audit(log({**CALL, **fields, "audit.call_id": CALL_IDS}))
    assert (record.allowed, record.outcome) == (False, "not_executed")
    assert record.call_id is None and record.raw["audit.call_id"] == CALL_IDS
    assert record.run_id == CALL["audit.run_id"] and record.tool == CALL["audit.tool"]


@pytest.mark.parametrize(
    "fields",
    [
        {"audit.is_error": False},
        {"reason": "MCP", "error": "mcp: upstream call timeout"},
        {"reason": "MCP", "error": f"{REJECTED} {VIOLATION}"},
    ],
)
def test_listed_call_ids_elsewhere_are_an_error(fields: dict[str, Any]) -> None:
    # 같은 기록이 호출 id 하나로는 읽힌다. 목록이라서 틀린 것이다.
    assert len(read_audit(log({**CALL, **fields}))) == 1
    with pytest.raises(ValueError, match="1번째 줄"):
        read_audit(log({**CALL, **fields, "audit.call_id": CALL_IDS}))


@pytest.mark.parametrize(
    ("text", "refusal"),
    [
        ("guardrail check failed", Refusal("guardrail check failed")),
        (VIOLATION, Refusal("contract_violation", None, CLAUSE, "finance-budget", VERSION)),
        (
            f"contract_unchecked lookup_timeout {CLAUSE} finance-budget@{VERSION}",
            Refusal("contract_unchecked", "lookup_timeout", CLAUSE, "finance-budget", VERSION),
        ),
        (
            "contract_unchecked internal_error",
            Refusal("contract_unchecked", "internal_error"),
        ),
        ("contract_unchecked record_failed", Refusal("contract_unchecked", "record_failed")),
    ],
)
def test_refusals_are_told_apart(text: str, refusal: Refusal) -> None:
    [record] = read_audit(log({**CALL, "reason": "MCP", "error": f"{REJECTED} {text}"}))
    assert record.refusal == refusal


def test_other_records_have_no_refusal() -> None:
    denied = {**CALL, "reason": "Authorization", "error": "denied"}
    failed = {**CALL, "reason": "MCP", "error": "mcp: upstream call timeout"}
    assert [r.refusal for r in read_audit(log(CALL, denied, failed, JWT_DENIED))] == [None] * 4


@pytest.mark.parametrize(
    "text",
    ["", "blocked", "contract_violation", f"{VIOLATION} 3900000", f"contract_unchecked {CLAUSE}"],
)
def test_unknown_refusal_is_an_error(text: str) -> None:
    with pytest.raises(ValueError, match="거부의 글"):
        read_audit(log({**CALL, "reason": "MCP", "error": f"{REJECTED} {text}"}))


# 계약의 스키마에 든 예: 위반, 조회 실패, 예상하지 못한 오류
DECISIONS: list[dict[str, Any]] = json.loads(
    (ROOT / "contracts/gateway/contract-decision.schema.json").read_text(encoding="utf-8")
)["examples"]


def test_decisions_are_read_and_joined() -> None:
    violated, failed, broken = read_decisions(log(*DECISIONS))
    assert (violated.outcome, violated.reason, violated.lookups) == ("violation", None, 1)
    assert [clause.result for clause in violated.clauses] == ["pass"] * 4 + ["violated"]
    last = violated.clauses[-1]
    assert (last.ref, last.id, last.reason) == (CLAUSE, CLAUSE.split("@")[0], "below")
    assert failed.clauses[-1].reason == "lookup_failed"
    assert (broken.outcome, broken.reason, broken.clauses) == ("unchecked", "internal_error", ())

    again = read_decisions(log(*DECISIONS, DECISIONS[0]))
    assert decisions_of(violated.call_id, again) == [violated, violated]
    # 신원이 빠져 call_id가 없는 감사 기록은 어느 것과도 이어지지 않는다.
    assert decisions_of(None, again) == []
    assert read_decisions("") == []


def test_broken_decisions_are_an_error() -> None:
    with pytest.raises(ValueError, match="2번째 줄"):
        read_decisions(log(DECISIONS[0], {**DECISIONS[0], "amount": 1}))
    with pytest.raises(ValueError):
        read_decisions('{"time": \n')


def test_expected_received_adds_the_lookups() -> None:
    passed = {**CALL, "audit.tool": "request_budget_transfer", "audit.is_error": False}
    refused = {**CALL, "reason": "MCP", "error": f"{REJECTED} {VIOLATION}"}
    asked = {**CALL, "audit.tool": "query_budget_metric", "audit.is_error": False}
    records = read_audit(log(passed, refused, asked, JWT_DENIED))
    decisions = read_decisions(log(*DECISIONS))
    assert expected_received(records, decisions) == {
        "request_budget_transfer": 1,
        "query_budget_metric": 3,  # 직접 부른 하나와 조회 둘
    }
    assert expected_received(records[:1], []) == {"request_budget_transfer": 1}


def test_log_events() -> None:
    first = {"event": "context.loaded", "version": "a"}
    text = "Uvicorn running\n" + log(first, {"event": "x", "note": "context.loaded"})
    assert log_events(text, "context.loaded") == [first]
    with pytest.raises(ValueError):
        log_events("runtime-1  | " + json.dumps(first), "context.loaded")


@pytest.fixture
def key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ec.EllipticCurvePrivateKey:
    private = ec.generate_private_key(ec.SECP256R1())
    path = tmp_path / "tool-token.pem"
    path.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    monkeypatch.setenv(KEY_FILE_VARIABLE, str(path))
    return private


def claims_of(token: str, key: ec.EllipticCurvePrivateKey) -> dict[str, Any]:
    return jwt.decode(
        token,
        key.public_key(),
        algorithms=["ES256"],
        audience="mcp-gateway",
        issuer="aiagenthub-api",
    )


def test_token_follows_the_contract(key: ec.EllipticCurvePrivateKey) -> None:
    token = make_token(agent="expense-tester")
    claims = claims_of(token, key)
    validator("gateway/token.schema.json").validate(claims)
    assert claims["act"] == {"sub": "expense-tester"}
    assert claims["exp"] - claims["iat"] == 300
    assert jwt.get_unverified_header(token)["kid"] == "k1"


@pytest.mark.parametrize("claim", ["sub", "act", "sid", "run_id", "exp"])
def test_token_can_omit_a_claim(key: ec.EllipticCurvePrivateKey, claim: str) -> None:
    claims = claims_of(make_token(omit=[claim]), key)
    assert {"sub", "act", "sid", "run_id", "exp"} - claims.keys() == {claim}


def test_token_rejects_an_unknown_claim(key: ec.EllipticCurvePrivateKey) -> None:
    with pytest.raises(ValueError, match="user"):
        make_token(omit=["user"])


def test_tool_received_is_counted_by_tool() -> None:
    def received(tool: str) -> dict[str, Any]:
        return {"service": "expense-ledger", "event": "tool.received", "tool": tool}

    text = log(
        received("get_budget_status"),
        {"service": "expense-ledger", "event": "server.started"},
        {"event": "library.log", "note": "tool.received"},
        received("list_expenses"),
        received("get_budget_status"),
    )
    counts = count_tool_received("Uvicorn running\n" + text)
    assert counts == {"get_budget_status": 2, "list_expenses": 1}
    assert counts["check_expense_policy"] == 0 and counts.total() == 3
    # 앞에 컨테이너 이름이 붙은 로그를 0건으로 세지 않는다.
    with pytest.raises(ValueError):
        count_tool_received("expense-ledger-1  | " + text.split("\n")[0])


def test_planted_secrets_are_found(key: ec.EllipticCurvePrivateKey) -> None:
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    secrets = {"모델 키": "sk-eval-canary-0123456789", "서명 키": pem}
    canary = secrets["모델 키"]
    sources: dict[str, str | bytes] = {
        "깨끗한 로그": log({"event": "run.finished"}) + "-----BEGIN PUBLIC KEY-----",
        "로그": log({"detail": f"Incorrect API key provided: {canary}"}),
        "트레이스": b"\x0a\x12" + canary.encode() + b"\xff",
        "DB의 bytea": f"\\x00{canary.encode().hex().upper()}ff",
        "JSON에 든 PEM": json.dumps({"key": pem}),
    }
    assert find_secrets(secrets, sources) == [
        "모델 키: 로그",
        "모델 키: 트레이스",
        "모델 키: DB의 bytea",
        "서명 키: JSON에 든 PEM",
    ]
    with pytest.raises(ValueError, match="짧은 키"):
        find_secrets({"짧은 키": "k1"}, sources)


def test_tokens_made_by_the_api_are_found(key: ec.EllipticCurvePrivateKey) -> None:
    """실행 중의 토큰은 값을 모른다. 진입 API가 만든 것도 헤더로 찾아야 한다."""
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    token = TokenSigner(pem, "k1").sign(
        subject="finance-01", agent_id="expense-agent", session_id="s", run_id="r"
    )
    found = find_secrets({"도구 토큰": token_header()}, {"로그": log({"header": token})})
    assert found == ["도구 토큰: 로그"]


@pytest.mark.parametrize(
    ("secrets", "sources"),
    [({}, {"로그": "x"}), ({"키": "k" * 20}, {}), ({"키": "k" * 20}, {"로그": "\n"})],
)
def test_nothing_to_search_is_an_error(secrets: dict[str, str], sources: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        find_secrets(secrets, sources)
