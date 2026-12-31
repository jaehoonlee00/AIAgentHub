"""AC-M3-30: 금고에서 비밀번호를 바꿔도 고치거나 다시 띄우지 않고 이어진다.

다시 띄우지 않아도 되는 것은 contracts/vault/README.md의 "읽는 때"가 정했다(ADR-T104-02).
"""

import hashlib

import pytest
from aiagenthub_evals.scenarios_m3 import AFTER_T1, APPROVER, HEADQUARTERS_AVAILABLE, INITIAL, T1

pytestmark = pytest.mark.stage2_only


def files(stack) -> dict[str, str]:
    """로컬에 만든 설정과 비밀 파일의 해시."""
    return {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in stack.local.rglob("*")
        if path.is_file()
    }


def test_ac_m3_30_transfer_runs_after_the_writer_password_changes(stack, vault) -> None:
    writer = "expense-ledger-writer"
    request_id = vault.submit(T1)
    # 실행 서비스가 옛 비밀번호를 쥐고 있게 한다.
    assert stack.desk.show(APPROVER, request_id).ok
    old = {"ledger-writer": vault.password("ledger-writer")}
    containers, kept = vault.containers(), files(stack)
    refused = len(vault.events(writer, "credentials.connect_failed"))
    unavailable = len(vault.events(writer, "credentials.unavailable"))
    reads = len(vault.events(writer, "credentials.read", role="ledger_writer"))

    vault.rotate("ledger-writer")
    new = {"ledger-writer": vault.password("ledger-writer")}
    changed = old != new
    assert changed
    assert vault.connects(old) == {"ledger-writer": "refused"}
    assert vault.connects(new) == {"ledger-writer": "connected"}

    approved = stack.desk.approve(APPROVER, request_id).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert stack.executions(request_id) == stack.executions() == 1
    assert vault.cells() == AFTER_T1

    # 옛 비밀번호가 거절되자 금고에서 새 것을 읽었다. 금고의 기록에도 새 비밀번호를 받은 것이 있다.
    assert len(vault.events(writer, "credentials.connect_failed")) > refused
    assert len(vault.events(writer, "credentials.read", role="ledger_writer")) > reads
    assert len(vault.events(writer, "credentials.unavailable")) == unavailable
    received = vault.reads(vault.audit())[writer, "ledger-writer"]
    assert received == vault.recorded_as(new["ledger-writer"])

    # 다시 띄우지 않았고 파일도 그대로다.
    assert vault.containers() == containers
    assert files(stack) == kept


def test_ac_m3_30_reading_and_requesting_go_on_too(stack, vault) -> None:
    """원장 MCP 서버의 두 역할도 같다. 조회와 접수가 바꾼 뒤의 첫 호출부터 된다."""
    vault.submit(T1)  # 두 역할의 옛 비밀번호를 쥐게 한다
    containers = vault.containers()
    old = {role: vault.password(role) for role in ("ledger-reader", "ledger-intake")}
    for role in old:
        vault.rotate(role)
    assert vault.connects(old) == dict.fromkeys(old, "refused")

    assert stack.metric() == HEADQUARTERS_AVAILABLE
    vault.submit(T1)
    assert len(stack.transfer_requests()) == 2 and vault.cells() == INITIAL
    assert vault.containers() == containers
