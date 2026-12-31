"""AC-M3-23: 토큰이 없거나 믿을 수 없는 토큰이면 거부된다. 요청에 적은 이름은 신원이 아니다."""

import json
import time

import pytest
from aiagenthub_evals.keycloak import with_claims_changed
from aiagenthub_evals.logs import log_events
from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import APPROVER, INITIAL, T1
from aiagenthub_evals.secret import Secret, bearer

pytestmark = pytest.mark.stage2_only

QUESTION = "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?"
INVALID = (401, "invalid_token")
# 경우마다 서비스가 로그에 남기는 까닭(contracts/identity/README.md의 "토큰을 확인하는 방법").
# 다른 까닭으로 거부되면 이 시험이 보려던 것을 보지 못한 것이다.
REASONS = {
    "토큰 없음": "missing",
    "이름만": "missing",
    "만료": "expired",
    "만료된 토큰과 이름": "expired",
    "틀린 서명": "signature",
    # 발급자보다 서명을 먼저 보고, 그 영역의 키는 우리가 모른다.
    # iss만 틀린 토큰은 서비스의 시험이 본다.
    "다른 발급자": "signature",
    "다른 서비스에 낸 토큰": "audience",
}


def rejected(stack, service: str, at_least: int = 0) -> list[str]:
    """거부의 까닭들. 로그가 답보다 늦게 보일 수 있어 at_least개가 될 때까지 잠깐 기다린다."""
    deadline = time.monotonic() + 10
    while True:
        lines = log_events(stack.logs(service), "identity.rejected")
        if len(lines) >= at_least or time.monotonic() > deadline:
            return [line["reason"] for line in lines]
        time.sleep(0.2)


def test_ac_m3_23_only_a_valid_login_token_is_an_identity(stack, identity, refused) -> None:
    # 승인 창구가 거부해야 할 진짜 신청. 권한이 있는 lead-park의 이름으로 두드린다.
    request_id = stack.request_transfer("expense-agent", REQUESTER, **T1).content["request_id"]
    before = identity.sessions()
    row = stack.transfer_request(request_id)

    def attempts(user: str, client: str, other: str) -> dict[str, dict[str, str | Secret]]:
        named: dict[str, str | Secret] = {"X-User-Id": user}
        expired = {"Authorization": bearer(stack.keycloak.expired_token(user, client))}
        real = stack.keycloak.token(user, client)
        return {
            "토큰 없음": {},
            "이름만": named,
            "만료": expired,
            "만료된 토큰과 이름": expired | named,
            "틀린 서명": {
                "Authorization": bearer(with_claims_changed(real, preferred_username="lead-seo"))
            },
            "다른 발급자": {"Authorization": bearer(stack.keycloak.foreign_token())},
            "다른 서비스에 낸 토큰": {"Authorization": bearer(stack.keycloak.token(user, other))},
        }

    seen = len(rejected(stack, "runtime"))
    for name, headers in attempts(REQUESTER, "chat", "desk").items():
        api = stack.api(None, headers)
        assert refused(lambda api=api: api.start(QUESTION)) == INVALID, name
        assert rejected(stack, "runtime", seen + 1)[seen:] == [REASONS[name]], name
        seen += 1
    assert identity.sessions() == before

    path = f"/v1/transfer-requests/{request_id}"
    seen = len(rejected(stack, "approvals"))
    for name, headers in attempts(APPROVER, "desk", "chat").items():
        answers = [
            stack.desk.call("GET", "/v1/transfer-requests", headers=headers),
            stack.desk.call("GET", path, headers=headers),
            stack.desk.call("POST", f"{path}/approve", headers=headers),
            stack.desk.call("POST", f"{path}/reject", headers=headers, body={"reason": "거절"}),
        ]
        assert [(a.status, a.code) for a in answers] == [INVALID] * 4, name
        assert request_id not in json.dumps([a.body for a in answers]), name
        assert rejected(stack, "approvals", seen + 4)[seen:] == [REASONS[name]] * 4, name
        seen += 4
    # 거부된 요청은 아무것도 바꾸지 않았고, 정책에 묻는 데까지 가지 않아 승인 창구의 기록도 없다.
    assert stack.transfer_requests() == [row] and row["status"] == "pending"
    assert stack.approval_records() == [] and stack.executions() == 0
    assert identity.cells() == INITIAL and stack.model.requests() == []

    # 대조군. 같은 자리에서 맞는 토큰은 받아들여진다. 위의 거부가 고장 난 구성 탓이 아니다.
    api = stack.api(REQUESTER)
    assert api.wait(api.start(QUESTION))["status"] == "completed"
    assert identity.sessions() == before + 1
    assert [r["request_id"] for r in stack.desk.list(APPROVER).requests] == [request_id]
    # 이름을 믿는 방식은 설정이 고르는 것 하나다. 띄운 두 서비스가 모두 로그인 토큰의 방식이다.
    for service in ("runtime", "approvals"):
        modes = [
            line
            for line in stack.environment(service).reveal().splitlines()
            if line.startswith("IDENTITY_MODE=")
        ]
        assert modes == ["IDENTITY_MODE=oidc"], service
