"""AC-M3-28: 원장의 DB 비밀번호는 금고 밖 어디에도 없는데 조회와 전용이 된다."""

import subprocess
from pathlib import Path

import pytest
from aiagenthub_evals.logs import find_secrets
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    BUDGET_TOOL,
    QUESTIONS,
    conversation,
)
from aiagenthub_evals.secret import Secret, dump_json

pytestmark = pytest.mark.stage2_only

ROOT = Path(__file__).resolve().parents[3]
# 로그를 남기지 않는 시험용 컨테이너. 다른 서비스의 로그가 비어 있으면 find_secrets가 오류를 낸다.
SILENT = {"fake-model", "fake-model-2", "fake-otlp", "boundary-client"}


def repository() -> dict[str, bytes]:
    """저장소의 파일. 커밋하지 않은 새 파일도 든다. 빈 파일에는 찾을 것이 없다."""
    command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    listed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    paths = [ROOT / name for name in listed.split("\0") if name]
    contents = {str(p.relative_to(ROOT)): p.read_bytes() for p in paths if p.is_file()}
    return {f"저장소 {name}": data for name, data in contents.items() if data.strip()}


def container_settings(stack) -> Secret:
    """만들어진 컨테이너 모두의 설정. 끝난 migrate의 것도 든다."""
    ids = stack._run("ps", "--all", "--quiet").stdout.split()
    done = subprocess.run(["docker", "inspect", *ids], capture_output=True, text=True)
    failed = done.returncode != 0  # done을 단언에 쓰면 실패할 때 받은 출력이 그대로 찍힌다
    assert not failed
    return Secret(done.stdout)


def places(stack, vault) -> dict[str, str | bytes | Secret]:
    """비밀번호를 찾을 곳. 저장소, 띄우는 설정, 환경 변수, 로컬의 비밀 파일과 남은 로그다."""
    found: dict[str, str | bytes | Secret] = {
        **repository(),
        "띄우는 설정": Secret(stack._run("config").stdout),
        "컨테이너의 설정": container_settings(stack),
        "금고의 감사 기록": vault.audit_text(),
    }
    # 비밀 파일이라 감싼다. UTF-8이 아닌 글자는 바꿔 읽는다. 디코더의 예외는 내용을 출력에 찍는다.
    for path in stack.local.rglob("*"):
        if path.is_file():
            found[f"로컬 {path.relative_to(stack.local)}"] = Secret(
                path.read_bytes().decode("utf-8", "replace")
            )
    for service in stack.services():
        if service != "migrate":  # 끝난 컨테이너다. 환경 변수는 컨테이너의 설정에 있다
            found[f"{service} 환경"] = stack.environment(service)
        log = stack.logs(service)
        if service not in SILENT or log.strip():
            found[f"{service} 로그"] = log
    return found


def test_ac_m3_28_password_is_only_in_the_vault(stack, vault) -> None:
    # 두 서비스를 다시 띄워, 아래의 조회와 전용이 금고에서 새로 받은 자격증명으로 되게 한다.
    # 실행 서비스는 뜨면서 상태 확인으로 금고를 읽으므로 기록은 띄우기 전부터 센다.
    services = ("expense-ledger", "expense-ledger-writer")
    before = len(vault.audit())
    stack._run("restart", "--no-deps", *services)
    stack._up(*services)

    # 조회, 신청, 승인. 로그인한 사람의 대화로 한다.
    stack.model.write_script(conversation("조회", "신청"))
    api = stack.api(REQUESTER)
    session_id = api.start(QUESTIONS["조회"])
    assert api.wait(session_id)["status"] == "completed"
    api.send(session_id, QUESTIONS["신청"])
    assert api.wait(session_id)["status"] == "completed"
    records = stack.audit(session_id, at_least=2)
    assert [(r.tool, r.outcome) for r in records] == [
        (BUDGET_TOOL, "success"),
        (TRANSFER_TOOL, "success"),
    ]
    [request] = stack.transfer_requests(session_id)
    approved = stack.desk.approve(APPROVER, request["request_id"]).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    assert stack.executions() == 1 and vault.cells() == AFTER_T1

    # 금고의 기록에 두 서비스가 역할마다 지금의 비밀번호를 받은 것이 남아 있다.
    received = vault.reads(vault.audit()[before:])
    current = vault.passwords()
    assert received == {
        ("expense-ledger", "ledger-reader"): vault.recorded_as(current["ledger-reader"]),
        ("expense-ledger", "ledger-intake"): vault.recorded_as(current["ledger-intake"]),
        ("expense-ledger-writer", "ledger-writer"): vault.recorded_as(current["ledger-writer"]),
    }

    # 그 비밀번호로 DB에 붙는다. 로컬에 남은 처음 비밀번호는 DB가 받지 않는다.
    initial = vault.initial()
    connected = vault.connects(current)
    assert connected == dict.fromkeys(current, "connected")
    refused = vault.connects(initial)
    assert refused == dict.fromkeys(current, "refused")

    # 금고 밖 어디에도 없다.
    sources = places(stack, vault)
    assert {"로컬 secrets.env", "expense-ledger 환경", "expense-ledger-writer 환경"} <= set(sources)
    assert {"저장소 infra/compose.stage2.yaml", "저장소 .env.example"} <= set(sources)
    # 콘솔(M4)의 두 컨테이너도 뒤진다.
    seen = {
        f"{service} {place}" for service in ("console", "api-hop") for place in ("환경", "로그")
    }
    assert seen <= set(sources)
    found = find_secrets(current, sources)
    assert found == []

    # 찾는 방법이 듣는지. 처음 비밀번호는 migrate에 준 자리에서만 나온다.
    found = find_secrets(initial, sources)
    given = ("로컬 secrets.env", "띄우는 설정", "컨테이너의 설정")
    assert set(found) == {f"{role}: {place}" for role in initial for place in given}
    for role, value in current.items():
        found = find_secrets({role: value}, {"섞은 글": dump_json({"x": value})})
        assert found == [f"{role}: 섞은 글"]
