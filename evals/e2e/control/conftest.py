"""통제의 종단 시험(AC-M3-01~07, 14~16)이 함께 쓰는 것.

대화로 신청하고 모델이 받은 글을 모으고, 호출의 감사 기록과 판정 기록을 잇는다. 판정은 모델이 받은
글이 아니라 원장과 기록의 값으로 시험이 한다. 띄우고 되돌리는 일은 evals/e2e/conftest.py가 한다.
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.audit import AuditRecord
from aiagenthub_evals.decisions import Decision, decisions_of
from aiagenthub_evals.ledger import Cell
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import INITIAL

# 실행 서비스는 30초마다 승인된 채 남은 신청을 찾아 실행한다. 그보다 길게 기다린다.
RESUME_SECONDS = 35
AUDIT_FILE = "/var/log/agentgateway/audit.log"
AGENT = "expense-agent"


@dataclass(frozen=True)
class Turn:
    """질문 하나를 보내 끝난 실행."""

    run_id: str
    calls: list[dict[str, Any]]  # tool.completed의 data. 모델이 부른 순서가 아닐 수 있다
    received: list[str]  # 이 질문 뒤에 모델이 받은 도구 결과의 글
    session: dict[str, Any]  # 끝난 뒤의 세션 조회

    @property
    def submitted(self) -> list[dict[str, Any]]:
        return self.session["submitted_requests"]


class Conversation:
    """한 사람의 한 세션. 대본은 stack.model.write_script로 먼저 넣는다."""

    def __init__(self, stack: Any, api: ApiClient) -> None:
        self._stack, self._api = stack, api
        self.session_id = ""

    def ask(self, question: str) -> Turn:
        before = len(self._stack.model.requests())
        if self.session_id:
            run_id = self._api.send(self.session_id, question)
        else:
            self.session_id = self._api.start(question)
            run_id = ""
        session = self._api.wait(self.session_id)
        run_id = run_id or session["runs"][-1]["run_id"]
        assert session["status"] == "completed", session["runs"][-1]["error_code"]
        calls = [
            event["data"]
            for event in self._api.events(self.session_id)
            if event["type"] == "tool.completed" and event["run_id"] == run_id
        ]
        # 마지막 요청에 이 질문의 도구 결과가 모두 들어 있다.
        [*_, last] = self._stack.model.requests()[before:]
        messages = last["body"]["messages"]
        asked = max(i for i, message in enumerate(messages) if message["role"] == "user")
        assert question in str(messages[asked]["content"])
        received = [m["content"] for m in messages[asked:] if m["role"] == "tool"]
        assert len(received) == len(calls)
        return Turn(run_id, calls, received, session)


@dataclass(frozen=True)
class Boundary:
    """도구 호출 하나가 도구 경계에 남긴 것."""

    record: AuditRecord
    decision: Decision | None

    @property
    def refusal(self) -> tuple[str | None, str | None]:
        """막은 층과 사유. 허용 목록의 거부는 refusal 없이 reason만 남는다."""
        assert (self.record.allowed, self.record.outcome) == (False, "not_executed")
        refusal = self.record.refusal
        return (self.record.reason, None) if refusal is None else (refusal.kind, refusal.reason)


class Control:
    def __init__(self, stack: Any) -> None:
        self._stack = stack

    def converse(self, user: str = REQUESTER) -> Conversation:
        return Conversation(self._stack, self._stack.api(user))

    def submit(self, given: dict[str, Any], user: str = REQUESTER) -> str:
        """시연 에이전트와 user의 신원으로 도구 경계에 직접 신청해 접수된 번호를 준다."""
        call = self._stack.request_transfer(AGENT, user, **given)
        assert not call.is_error, call.text
        assert call.content["status"] == "pending"
        return call.content["request_id"]

    def cells(self) -> dict[str, Cell]:
        """영업 세 팀의 국내출장비 2026-Q4. INITIAL, AFTER_T1과 견준다."""
        return {department: self._stack.cell(department) for department in INITIAL}

    def boundary(self, call_id: str) -> Boundary:
        """call_id의 감사 기록과 판정 기록. 감사 기록은 응답 뒤에 쓰여 나타날 때까지 기다린다."""
        deadline = time.monotonic() + 15
        while not (found := [r for r in self._stack.audit() if r.call_id == call_id]):
            assert time.monotonic() < deadline, "감사 기록이 나타나지 않았다"
            time.sleep(0.2)
        [record] = found
        decisions = decisions_of(call_id, self._stack.decisions())
        assert len(decisions) <= 1, "호출 하나에 판정 기록이 여럿이다"
        return Boundary(record, decisions[0] if decisions else None)

    def received_transfers(self) -> int:
        """이 시험에서 MCP 서버가 받은 전용 신청의 수."""
        return self._stack.tool_calls()[TRANSFER_TOOL]

    def outlast_resume(self) -> None:
        """실행 서비스가 남은 실행을 잇는 주기를 넘겨 기다린다.

        "실행되지 않는다"는 이 뒤에 단언한다. 바로 보면 늦게 실행되는 것을 놓친다.
        """
        time.sleep(RESUME_SECONDS)


@pytest.fixture
def control(stack) -> Control:
    """처음의 원장에서 시작한다. 앞의 시험이 남긴 것이 있으면 여기서 실패한다."""
    found = Control(stack)
    assert stack.transfer_requests() == [] and stack.executions() == 0
    assert found.cells() == INITIAL
    return found


@pytest.fixture
def full_audit_disk(stack) -> Iterator[None]:
    """게이트웨이의 감사 기록 파일에 쓸 때마다 "남은 자리가 없다"가 나게 한다.

    기록 파일을 옮기고 그 이름을 /dev/full로 잇는다. 게이트웨이는 시작할 때 파일을 열어 두므로 다시
    띄운다. 표준 출력에는 그대로 나와 stack.logs("gateway")로 볼 수 있다. 그동안 stack.audit()는
    읽지 못한다.
    """
    kept = f"{AUDIT_FILE}.kept"

    def switch(command: str) -> None:
        stack._run("exec", "-T", "gateway", "sh", "-c", command)
        stack.stop_service("gateway")
        stack.start_service("gateway")

    try:
        switch(f"mv {AUDIT_FILE} {kept} && ln -s /dev/full {AUDIT_FILE}")
        yield
    finally:
        # 게이트웨이가 다시 뜨지 못했으면 exec가 되지 않는다. 먼저 띄운다. 옮기지 못했으면 둔다.
        stack.start_service("gateway")
        switch(f"if [ -e {kept} ]; then rm -f {AUDIT_FILE} && mv {kept} {AUDIT_FILE}; fi")
