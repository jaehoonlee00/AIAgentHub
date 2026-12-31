"""AC-M3-29: 금고가 없으면 실행되지 않고 원인이 구별되어 남으며, 금고를 올리면 한 번 실행된다."""

import json
import time
from typing import Any

import pytest
from aiagenthub_evals.audit import Refusal
from aiagenthub_evals.fake_model import SALES_1
from aiagenthub_evals.logs import find_secrets
from aiagenthub_evals.scenarios import LOW_BALANCE, LOW_CELL, NOT_REQUESTER, REQUESTER
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    INITIAL,
    RECEIVING_OWNER,
    T1,
)
from aiagenthub_evals.secret import Secret, lines_of
from aiagenthub_evals.tokens import make_token

pytestmark = pytest.mark.stage2_only

AGENT = "expense-agent"
LEDGER, WRITER = "expense-ledger", "expense-ledger-writer"
CALLERS = ("approvals", "contract-check", "gateway")
OVER_BALANCE = T1 | LOW_CELL | {"amount": LOW_BALANCE + 1}


def refusal_of(stack, user: str, given: dict[str, Any]) -> Refusal:
    """막힌 신청의 감사 기록에 남은 까닭."""
    call = stack.request_transfer(AGENT, user, **given)
    assert call.is_error
    deadline = time.monotonic() + 15  # 감사 기록은 응답 뒤에 쓰인다
    while not (found := [r for r in stack.audit() if r.call_id == call.call_id]):
        assert time.monotonic() < deadline, "감사 기록이 나타나지 않았다"
        time.sleep(0.2)
    [record] = found
    assert (record.allowed, record.outcome) == (False, "not_executed")
    assert record.refusal is not None
    return record.refusal


def test_ac_m3_29_nothing_runs_without_the_vault(stack, vault) -> None:
    request_id = vault.submit(T1)
    pending = stack.transfer_request(request_id)
    # 금고가 있을 때의 계약 위반과 권한 없음. 금고가 없을 때의 것과 견준다.
    assert refusal_of(stack, REQUESTER, OVER_BALANCE).kind == "contract_violation"
    not_owner = stack.desk.approve(RECEIVING_OWNER, request_id)
    assert (not_owner.status, not_owner.code, not_owner.reason) == (
        403,
        "not_permitted",
        "not_budget_owner",
    )
    attempts = len(stack.approval_records(request_id))

    # 다시 띄워도 같은 컨테이너라 앞의 시험이 남긴 줄이 있다. 금고를 내린 뒤의 것만 본다.
    watched = [
        (WRITER, "credentials.unavailable"),
        (WRITER, "credentials.connect_failed"),
        (LEDGER, "tool.failed"),
    ]
    before = {(service, event): len(vault.events(service, event)) for service, event in watched}

    def since_down(service: str, event: str) -> list[dict[str, Any]]:
        return vault.events(service, event)[before[service, event] :]

    vault.stop()

    # 승인해도 실행되지 않는다. 답과 실행 서비스의 로그에 자격증명을 받지 못한 것이 남는다.
    # 상태 확인도 같은 줄을 남기므로 늘어난 줄이 모두 승인의 것은 아니다. 승인의 까닭은 code다.
    seen = since_down(WRITER, "credentials.unavailable")
    answer = stack.desk.approve(APPROVER, request_id)
    assert (answer.status, answer.code) == (503, "credentials_unavailable")
    lines = since_down(WRITER, "credentials.unavailable")
    assert len(lines) > len(seen)
    assert {(line["role"], line["reason"]) for line in lines} == {
        ("ledger_writer", "vault_unreachable")
    }
    # 처음 비밀번호로도, 앞서 가졌던 값으로도 물러서지 않는다. 맺어 본 접속이 없다.
    assert since_down(WRITER, "credentials.connect_failed") == []

    # 조회도 되지 않는다. 도구의 답은 까닭을 말하지 않고 로그에만 남는다.
    looked = stack.call_tool(make_token(), BUDGET_TOOL, SALES_1)
    assert looked.is_error and "credentials" not in looked.text
    failed = since_down(LEDGER, "tool.failed")
    assert [(line["tool"], line["reason"]) for line in failed] == [
        (BUDGET_TOOL, "credentials_unavailable")
    ]

    # 도구 경계에서도 셋이 구별된다. 잔액을 넘는 신청도 위반이 아니라 검사하지 못한 것으로 남는다.
    for given in (T1, OVER_BALANCE):
        unchecked = refusal_of(stack, REQUESTER, given)
        assert unchecked.kind == "contract_unchecked"
        assert unchecked.reason in ("lookup_failed", "lookup_timeout")
    denied = refusal_of(stack, NOT_REQUESTER, T1)
    assert (denied.kind, denied.reason) == ("policy_denied", "not_requester")

    # 바뀐 것이 없다.
    assert stack.executions() == 0 and vault.cells() == INITIAL
    assert stack.transfer_requests() == [pending]
    assert len(stack.approval_records(request_id)) == attempts

    vault.start()

    # 금고가 돌아온 것만으로는 실행되지 않는다. 다시 승인하면 한 번 실행된다.
    assert stack.executions() == 0 and stack.transfer_requests() == [pending]
    assert refusal_of(stack, REQUESTER, OVER_BALANCE).kind == "contract_violation"
    approved = stack.desk.approve(APPROVER, request_id).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert stack.executions(request_id) == stack.executions() == 1
    assert vault.cells() == AFTER_T1

    # 금고를 부르다 실패한 자리에서 토큰이나 앞서 읽은 비밀번호가 로그와 답에 섞이지 않았다.
    # vault.start()가 새로 만든 컨테이너의 앞선 로그도 stack.logs()에 들어 있다.
    sources: dict[str, str | bytes | Secret] = {
        "승인권자가 받은 답": json.dumps(answer.body, ensure_ascii=False),
        "도구를 부른 쪽이 받은 답": looked.text,
        **{f"{service} 로그": stack.logs(service) for service in (*CALLERS, LEDGER, WRITER)},
    }
    secrets = {
        "금고가 내준 비밀번호": lines_of(stack.vault_passwords_issued),
        "금고의 서비스 토큰": lines_of(stack.vault_tokens_issued),
    }
    leaked = find_secrets(secrets, sources)
    assert leaked == []
