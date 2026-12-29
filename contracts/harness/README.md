# 진입 API와 하네스 사이의 약속

진입 API(`services/api/`)와 하네스(`services/harness/`)는 한 프로세스에서 돈다(ADR-T004-01). 진입 API는 하네스 패키지 `aiagenthub_harness`의 아래 이름만 쓴다. 하네스는 진입 API를 부르지 않는다.

```python
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class RunRequest:
    session_id: str                 # UUID. 체크포인터의 thread_id로 쓴다
    run_id: str                     # UUID
    message_id: str                 # 질문으로 시작한 실행의 run_id. 재개해도 바뀌지 않는다
    message: str                    # 질문. 재개면 원래 질문
    agent_id: str
    subject: str                    # 질문을 보낸 사용자
    tool_token: Callable[[], str] = field(repr=False)  # 부를 때마다 새 토큰을 만든다


@dataclass(frozen=True)
class HarnessEvent:
    type: str                       # event.schema.json의 type 가운데 "하네스"가 만드는 것
    data: dict[str, Any]


class HarnessError(Exception):
    # code: event.schema.json의 run.failed error_code
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Harness(Protocol):
    def has_agent(self, agent_id: str) -> bool: ...
    def run(self, request: RunRequest) -> AsyncIterator[HarnessEvent]: ...


def open_harness() -> AbstractAsyncContextManager[Harness]: ...
```

`open_harness`는 환경 변수(`contracts/common.md`)를 읽고 DB 연결과 체크포인터를 준비한다. 진입 API가 시작할 때 한 번 연다. 필요한 설정이 없거나 틀리면 `contracts/common.md`의 "진입 API의 실행"대로 `config.invalid` 로그를 남기고 예외를 낸다. 다른 이유로 시작하지 못하면 예외만 낸다. 진입 API는 예외의 글을 찍지 않으므로, 글에만 적은 원인은 보이지 않는다.

## 하네스가 지킬 것

1. **시작과 재개가 같은 함수다.** `session_id`의 저장된 상태를 보고 정한다.
   - 상태에 `message_id`를 id로 가진 사용자 메시지가 없으면, 그 메시지를 넣고 시작한다. 첫 체크포인트를 쓰기 전에 죽은 경우도 여기에 든다.
   - 있고 남은 단계가 있으면, 입력 없이 이어 돌린다. 저장된 도구 결과는 다시 조회하지 않는다.
   - 있고 남은 단계가 없으면, 모델을 부르지 않고 저장된 마지막 답으로 `message.assistant`를 낸다. 답을 저장한 뒤 이벤트를 쓰기 전에 죽은 경우다.
2. 체크포인트는 `durability="sync"`로 쓴다.
3. 이벤트 순서: `run.started`가 맨 앞이고, 정상으로 끝나면 `message.assistant` 하나가 맨 뒤다. 도구 호출마다 `tool.started`와 `tool.completed`가 같은 `call_id`로 짝을 이룬다. 여러 도구를 함께 부르면 짝끼리 섞여 나올 수 있다. 강제 종료되면 짝 없는 `tool.started`가 남는다. 재개해서 다시 부르면 새 `call_id`의 짝이 생긴다.
4. 정상으로 끝나면 반복이 끝난다. 실패하면 `HarnessError`를 낸다. 도구 호출의 실패는 실행의 실패가 아니다. 모델에게 오류 결과로 돌려주고 계속한다.
5. 모델 호출의 예외는 **체크포인터에 닿기 전에** `HarnessError`로 바꾼다. 원래 예외의 글은 어디에도 남기지 않고 상태 코드만 로그에 남긴다. 원래 예외는 `__cause__`와 `__context__`로도 따라가지 않게 `except` 블록 밖에서 새로 낸다. 모델 서버가 오류 글에 키를 되돌려주면 체크포인트의 오류 칸에 그대로 저장되는 것을 확인했다.

   | 상황 | code |
   |---|---|
   | HTTP 401, 403 | `model_auth_failed` |
   | 연결 실패, 시간 초과(서버가 알린 408 포함), 429, 5xx | `model_unavailable` |
   | 그 밖의 4xx, 해석할 수 없는 응답, 길이 제한에 잘린 응답(`finish_reason`이 `length`), 도구 호출도 글도 없는 빈 답 | `model_error` |
   | 모델 호출 수가 `AGENT_MAX_MODEL_CALLS`를 넘음 | `step_limit` |
   | 에이전트 정의가 스키마에 맞지 않거나 도구 정의가 없음 | `agent_definition_invalid` |
   | 그 밖 | `internal_error` |

6. 도구 호출의 실패도 예외의 글을 `result`에 넣지 않는다. 연결, 인증, 거부, 시간 초과, 토큰 생성의 실패는 `error_kind`별 고정 문구로 바꾼다. MCP 서버가 `isError`로 돌려준 글만 그대로 쓴다. `result`는 체크포인트, 이벤트, 스팬에 모두 저장된다.
7. 시작할 때 LangSmith 전송이 켜져 있으면(`langsmith.utils.tracing_is_enabled()`) 끝낸다. `LANGCHAIN_TRACING_V2`처럼 다른 이름의 변수로도 켜질 수 있다.
8. `asyncio.CancelledError`는 잡지 않고 그대로 올린다.

## 진입 API가 지킬 것

1. `run`이 낸 이벤트를 받을 때마다 저장한 뒤 다음 것을 받는다. 저장한 것만 스트림으로 보낸다.
2. 반복이 정상으로 끝나면 `run.completed`, `HarnessError`면 `run.failed`, 취소되면 `run.interrupted`를 쓴다. 그 밖의 예외는 `run.failed`에 `internal_error`다. 실행의 상태와 이 이벤트는 한 트랜잭션으로 쓴다.
3. 시작할 때 `running`으로 남은 실행을 모두 `interrupted`로 바꾸고 `run.interrupted`를 쓴다. 프로세스가 하나라는 전제다.
4. `message.user`는 메시지로 시작한 실행의 행과 한 트랜잭션으로, `run.started`보다 먼저 쓴다. 재개한 실행에는 쓰지 않는다.
5. `run.started`를 저장할 때 `app.runs.trace_id`를 함께 채운다. 조회의 `answer`는 그 실행의 `message.assistant`에서 읽는다.
6. 시험에서는 `Harness`를 구현한 가짜로 바꿔 끼운다.

## 알려진 한계

도구 결과를 체크포인트에 쓴 뒤 이벤트를 저장하기 전에 죽으면 그 `tool.completed`는 이벤트에 남지 않는다. 재개는 맞게 되고, 감사 기록에는 남는다.

실행 도중 DB에 쓰지 못하면 그 실행은 `running`으로 남고, 진입 API를 다시 띄울 때까지 새 요청이 409로 막힌다.
