"""진짜 신원의 종단 시험(AC-M3-23~27)이 함께 쓰는 것. 모두 단계 2의 구성에서 돈다.

기댈 답은 contracts/identity/README.md와 contracts/api/openapi.yaml의 것이다.
"""

import time
from collections.abc import Callable
from typing import Any

import pytest
from aiagenthub_evals.api_client import ApiError
from aiagenthub_evals.audit import AuditRecord
from aiagenthub_evals.decisions import Decision, decisions_of
from aiagenthub_evals.ledger import Cell
from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import BUDGET_TOOL, INITIAL, T1, budget, request, script

AGENT = "expense-agent"
REQUEST_T1 = "영업2팀 2026년 4분기 국내출장비에서 영업3팀으로 500,000원을 전용 신청해 줘."
# 조회한 뒤 같은 실행에서 신청한다. 그 뒤의 질문에서는 신청만 한다.
LOOK_AND_REQUEST = script(
    {"steps": [[budget("영업3팀")], [request(T1)]], "answer": "조회하고 신청했습니다."},
    {"steps": [[request(T1)]], "answer": "신청했습니다."},
)


class Identity:
    def __init__(self, stack: Any) -> None:
        self._stack = stack

    def cells(self) -> dict[str, Cell]:
        return {department: self._stack.cell(department) for department in INITIAL}

    def sessions(self) -> int:
        """저장소에 있는 세션의 수."""
        return int(self._stack._psql("SELECT count(*) FROM app.sessions"))

    def ask_for_t1(self, api: Any, question: str = REQUEST_T1) -> str:
        """api의 사람이 T1을 신청하는 대화. 세션 ID를 준다. 접수됐는지는 부르는 쪽이 본다."""
        self._stack.model.write_script(script({"steps": [[request(T1)]], "answer": "답입니다."}))
        session_id = api.start(question)
        assert api.wait(session_id)["status"] == "completed"
        return session_id

    def boundary(self, session_id: str, count: int) -> list[tuple[AuditRecord, Decision | None]]:
        """세션의 도구 호출이 경계에 남긴 감사 기록과 판정 기록. 정확히 count건이다."""
        records = self._stack.audit(session_id, at_least=count)
        assert len(records) == count
        found = []
        for record in records:
            decisions = decisions_of(record.call_id, self._stack.decisions())
            assert len(decisions) <= 1
            found.append((record, decisions[0] if decisions else None))
        return found

    def interrupted(self) -> str:
        """fin-kim이 조회하고 신청하는 실행이 조회 도중에 하네스와 함께 죽은 세션."""
        stack = self._stack
        stack.model.write_script(LOOK_AND_REQUEST)
        stack.delay_tool(BUDGET_TOOL, 45)
        owner = stack.api(REQUESTER)
        session_id = owner.start(REQUEST_T1)
        deadline = time.monotonic() + 30
        while stack.tool_calls()[BUDGET_TOOL] == 0:
            assert time.monotonic() < deadline, "조회 도구가 불리지 않았다"
            time.sleep(0.2)
        stack.kill_runtime()
        stack.stop_delay()
        stack.start_runtime()
        assert owner.session(session_id)["status"] == "interrupted"
        return session_id


@pytest.fixture
def identity(stack) -> Identity:
    """처음의 원장에서 시작한다."""
    found = Identity(stack)
    assert stack.transfer_requests() == [] and found.cells() == INITIAL
    return found


def answer_of(send: Callable[[], Any]) -> tuple[int, str] | None:
    """진입 API가 거부한 상태와 code. 받아들였으면 None이다."""
    try:
        send()
    except ApiError as error:
        return error.status, error.code
    return None


@pytest.fixture
def refused() -> Callable[[Callable[[], Any]], tuple[int, str] | None]:
    return answer_of
