"""contracts/harness/README.md의 정의 그대로다. 계약을 바꿀 때만 함께 고친다."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class RunRequest:
    session_id: str  # UUID. 체크포인터의 thread_id로 쓴다
    run_id: str  # UUID
    message_id: str  # 질문으로 시작한 실행의 run_id. 재개해도 바뀌지 않는다
    message: str  # 질문. 재개면 원래 질문
    agent_id: str
    subject: str  # 질문을 보낸 사용자
    tool_token: Callable[[], str] = field(repr=False)  # 부를 때마다 새 토큰을 만든다


@dataclass(frozen=True)
class HarnessEvent:
    type: str  # event.schema.json의 type 가운데 "하네스"가 만드는 것
    data: dict[str, Any]


class HarnessError(Exception):
    # code: event.schema.json의 run.failed error_code
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Harness(Protocol):
    def has_agent(self, agent_id: str) -> bool: ...
    def run(self, request: RunRequest) -> AsyncIterator[HarnessEvent]: ...
