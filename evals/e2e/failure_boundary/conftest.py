"""중단된 실행 하나를 AC-09, AC-12, AC-13이 함께 쓴다."""

import json
import time
from dataclasses import dataclass
from typing import Any

import pytest

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."


@dataclass(frozen=True)
class Interrupted:
    """둘째 도구가 응답을 미루는 동안 죽었다가 다른 사람이 재개해 끝난 세션."""

    session_id: str
    first_run: str
    resumed_run: str
    model_calls_before_kill: int
    session: dict[str, Any]  # 끝난 뒤의 조회
    events: list[dict[str, Any]]  # 끝난 뒤의 모든 이벤트

    def of(self, run_id: str, kind: str) -> list[dict[str, Any]]:
        """그 실행이 남긴 이벤트의 data"""
        return [e["data"] for e in self.events if (e["run_id"], e["type"]) == (run_id, kind)]


@pytest.fixture
def interrupted(stack) -> Interrupted:
    stack.delay_tool("list_expenses", 45)
    session_id = stack.api("finance-01").start(QUESTION)
    deadline = time.monotonic() + 30
    while stack.tool_calls()["list_expenses"] == 0:
        assert time.monotonic() < deadline, "둘째 도구가 불리지 않았다"
        time.sleep(0.2)
    stack.kill_runtime()
    model_calls = len(stack.model.requests())
    # 지연은 죽인 뒤에 끈다. 먼저 끄면 둘째 도구가 끝난 뒤에 죽을 수 있다.
    stack.stop_delay()
    stack.start_runtime()

    operator = stack.api(stack.operator)
    stopped = operator.session(session_id)
    assert stopped["status"] == "interrupted"
    [first] = stopped["runs"]
    done = [e["data"] for e in operator.events(session_id) if e["type"] == "tool.completed"]
    assert [call["tool"] for call in done] == ["get_budget_status"]
    assert json.loads(done[0]["result"])["available"] == -750_000

    resumed = operator.resume(session_id)
    session = operator.wait(session_id)
    return Interrupted(
        session_id=session_id,
        first_run=first["run_id"],
        resumed_run=resumed,
        model_calls_before_kill=model_calls,
        session=session,
        events=list(operator.events(session_id)),
    )
