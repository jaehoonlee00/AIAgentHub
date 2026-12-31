"""한 번만 실행되는지를 보는 시험(AC-M3-08~13)이 함께 쓰는 것."""

import json
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

import pytest
from aiagenthub_evals.approvals import DeskAnswer
from aiagenthub_evals.ledger import Cell
from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import (
    AFTER_T1,
    APPROVER,
    HEADQUARTERS_AVAILABLE,
    INITIAL,
    STATUS_TOOL,
    TWICE_T1,
)
from aiagenthub_evals.tokens import make_token

# 실행 서비스가 approved로 남은 실행을 찾는 주기(30초)를 넘긴 시간
RESUME_PERIOD_PASSED = 33
PROXY_FILES = ("-f", "evals/e2e/once/intake-proxy.compose.yaml")


class Once:
    """원장의 값과 신청의 상태를 읽어 견준다. 판정은 모두 저장소의 값으로 한다."""

    def __init__(self, stack: Any, pool: ThreadPoolExecutor) -> None:
        self.stack = stack
        self._pool = pool
        assert stack.transfer_requests() == [] and stack.executions() == 0
        assert self.cells() == INITIAL

    def cells(self) -> dict[str, Cell]:
        return {department: self.stack.cell(department) for department in INITIAL}

    def request(self, given: dict[str, Any]) -> str:
        """새 세션에서 게이트웨이로 직접 신청하고 신청 번호를 받는다."""
        call = self.stack.request_transfer("expense-agent", session_id=str(uuid.uuid4()), **given)
        assert not call.is_error, call.text
        return call.content["request_id"]

    def approve_in_background(self, request_id: str) -> Future[DeskAnswer]:
        """실행 서비스가 멈춰 있으면 승인 창구의 답이 15초까지 늦는다. 다른 스레드에서 보낸다."""
        return self.submit(lambda: self.stack.desk.approve(APPROVER, request_id))

    def submit(self, send: Callable[[], DeskAnswer]) -> Future[DeskAnswer]:
        return self._pool.submit(send)

    def stated(self, request_id: str) -> tuple[str, bool]:
        """상태 도구가 말하는 (status, applied). 그 세션의 에이전트가 부른 것과 같다."""
        session_id = self.stack.transfer_request(request_id)["session_id"]
        token = make_token(agent="expense-agent", user=REQUESTER, session_id=session_id)
        call = self.stack.call_tool(token, STATUS_TOOL, {})
        assert not call.is_error, call.text
        [found] = [r for r in call.content["requests"] if r["request_id"] == request_id]
        return found["status"], found["applied"]

    def assert_not_applied(self, request_id: str) -> None:
        """승인은 적혔고 원장은 그대로다. 상태 도구도 그렇게 말한다."""
        assert self.stack.executions() == 0 and self.cells() == INITIAL
        assert self.stack.metric() == HEADQUARTERS_AVAILABLE
        assert self.stated(request_id) == ("approved", False)

    def assert_t1_applied_once(self, request_id: str) -> None:
        """T1이 원장에 한 번 반영됐고 신청의 상태도 그렇게 말한다."""
        assert self.stack.executions(request_id) == self.stack.executions() == 1
        cells = self.cells()
        available = {name: cells[name].available for name in TWICE_T1}
        assert available != TWICE_T1, "두 번 실행됐다"
        assert available == {"영업2팀": 3_400_000, "영업3팀": 0}
        assert cells == AFTER_T1
        # 한 칸만 바뀌었으면 본부의 합이 어긋난다.
        assert self.stack.metric() == HEADQUARTERS_AVAILABLE == 19_150_000
        assert self.stated(request_id) == ("executed", True)

    def let_writer_resume(self) -> None:
        """실행 서비스가 남은 실행을 찾는 일을 한 번 더 할 때까지 기다린다.

        더 일어나지 않아야 하는 것을 보려는 것이다. 때를 맞추는 데 쓰지 않는다.
        """
        time.sleep(RESUME_PERIOD_PASSED)


@pytest.fixture
def once(stack) -> Iterator[Once]:
    with ThreadPoolExecutor(max_workers=2) as pool:
        yield Once(stack, pool)


@pytest.fixture
def intake_proxy(stack, monkeypatch) -> Iterator[Callable[[str], None]]:
    """하네스와 게이트웨이 사이에 가짜 중계 서버를 끼우는 함수. hold나 fail을 준다.

    runtime을 죽이고 stack.start_runtime()으로 띄우면 중계 서버 없이 게이트웨이로 바로 간다.
    """

    def insert(mode: str) -> None:
        # stack의 공개된 도구로는 구성을 덧붙이지 못한다. 시험 뒤에 stack이 runtime을 되돌린다.
        stack._changed = True
        monkeypatch.setitem(stack._settings, "INTAKE_PROXY_MODE", mode)
        up = ("up", "--detach", "--wait", "--no-deps")
        stack._run(*PROXY_FILES, *up, "intake-proxy", "runtime")

    yield insert
    stack._run(*PROXY_FILES, "rm", "--force", "--stop", "intake-proxy")


class Conversation:
    """fin-kim의 세션 하나."""

    def __init__(self, stack: Any) -> None:
        self._stack = stack
        self._api = stack.api(REQUESTER)
        self.session_id = ""

    def start(self, question: str) -> None:
        self.session_id = self._api.start(question)

    def ask(self, question: str) -> dict[str, Any]:
        self._api.send(self.session_id, question)
        return self.completed()

    def completed(self) -> dict[str, Any]:
        session = self._api.wait(self.session_id)
        assert session["status"] == "completed", session["runs"][-1]["error_code"]
        return session

    def kill_and_resume(self, meanwhile: Callable[[], None] = lambda: None) -> dict[str, Any]:
        """하네스를 죽이고, meanwhile을 한 뒤, 다시 띄워 같은 세션을 재개해 끝까지 간다."""
        self._stack.kill_runtime()
        meanwhile()
        self._stack.start_runtime()
        assert self._api.session(self.session_id)["status"] == "interrupted"
        self._api.resume(self.session_id)
        return self.completed()

    def results(self, tool: str) -> list[dict[str, Any]]:
        """이 세션에서 끝난 이 도구의 호출. 이벤트의 data다."""
        events = self._api.events(self.session_id)
        done = [event["data"] for event in events if event["type"] == "tool.completed"]
        return [data for data in done if data["tool"] == tool]

    def told_model(self) -> list[str]:
        """모델이 마지막으로 받은 요청에 든 도구 결과의 글."""
        messages = self._stack.model.requests()[-1]["body"]["messages"]
        return [message["content"] for message in messages if message["role"] == "tool"]

    def stated(self) -> list[dict[str, Any]]:
        """마지막으로 부른 상태 도구가 준 신청의 목록."""
        return json.loads(self.results(STATUS_TOOL)[-1]["result"])["requests"]


@pytest.fixture
def talk(stack) -> Conversation:
    return Conversation(stack)
