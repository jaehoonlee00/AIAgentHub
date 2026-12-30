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

## 컨텍스트 패키지

M2에서 더한다. 패키지의 형식, 고르는 규칙, 붙이는 글의 꼴은 `contracts/context/README.md`에 있다. 파이썬 인터페이스(`RunRequest`, `Harness`, `open_harness`)는 바뀌지 않는다. 진입 API는 고칠 것이 없다.

1. **`open_harness`가 패키지를 읽는다.** `CONTEXT_PACKAGES_DIR`의 패키지를 모두 읽어 검사하고, 패키지마다 `app.context_packages`에 판을 남긴다(이미 있으면 넣지 않는다). 넣은 뒤 그 판의 줄을 다시 읽어 `package_id`와 `content`가 읽은 패키지의 것과 글자까지 같은지 본다(`contracts/context/README.md`의 "판을 남기고 되찾기"). 디렉터리를 읽지 못하면 `config.invalid`, 패키지가 틀렸으면 `context.invalid` 로그를 남기고 예외를 낸다. 판을 남기지 못해도, 다시 읽지 못해도, 다시 읽은 줄이 다르면(`context.record_mismatch` 로그) 예외를 낸다. 도는 동안에는 패키지를 다시 읽지 않는다. 에이전트 정의는 M1처럼 실행마다 새로 읽는다.
2. **에이전트 정의의 `context`를 실행을 시작할 때 본다.** `context.package`가 읽은 패키지 가운데 없거나 `context.always`에 그 패키지에 없는 id가 있으면 `agent_definition_invalid`다. `context`가 없는 에이전트는 M1과 똑같이 돈다. 아래 3~8을 하지 않는다.
3. **모델을 부를 때마다 정의를 골라 지침 뒤에 붙인다.** 시스템 메시지에만 넣는다. 대화의 메시지로 넣지 않으므로 체크포인트에 남지 않는다. 재개한 실행에도 다시 붙는다. 붙인 글은 모델 호출 스팬의 `gen_ai.input.messages`에 들어 있어야 한다. Deep Agents의 `memory=`와 `skills=`는 쓰지 않는다(`docs/spikes/context-check.md`의 B).
4. **도구 결과의 판을 견준다.** 결과의 글이 JSON 객체이고 맨 위에 `context`가 있으면, 그 `package`와 `version`이 이 에이전트의 패키지와 하네스가 읽은 판과 같아야 한다. 다르면 그 결과를 버리고 `error_kind`가 `context_mismatch`인 실패로 돌려준다. 모델에게는 고정 문구를 준다. 버린 결과는 체크포인트, 이벤트, 스팬에 넣지 않는다. 실행은 실패가 아니다(위 4번).
5. **스팬에 판과 정의를 적는다**(`contracts/telemetry/README.md`의 "어떤 정의로 답했는지"). 모델 호출에는 붙인 정의를, 도구 호출에는 도구 결과의 `definitions`, `metric`, `scope`를 옮긴다. 모델의 출력에서 뽑지 않는다. 도구 결과도 믿지 않는 입력이다. `definitions`의 `id@해시`는 하네스가 읽은 패키지에서 계산한 것과 같은 것만 옮기고, 다른 것이 하나라도 있으면 4번처럼 `context_mismatch`로 다룬다.

6. **사용자가 묻지 않은 지표의 조회를 보내지 않는다**(ADR-T066-01). `bindings.json`의 `metric_arguments`에 있는 도구의 호출이면, 그 항목의 값을 패키지로 푼다("이름 풀기"). 풀린 지표가 물은 지표(`contracts/context/README.md`의 "물은 지표")에 없으면 게이트웨이로 보내지 않고 `error_kind`가 `not_asked`인 실패로 돌려준다. 모델에게는 고정 문구를 준다. 사용자가 쓴 말 그대로 조회하라는 것과, 그 말이 정의에 없으면 다른 지표로 바꾸지 말고 정의되어 있지 않다고 답하라는 것이다. 값이 풀리지 않거나 글자열이 아니면 견주지 않고 그대로 보낸다. 도구가 `undefined`나 입력 오류로 답한다.
7. **대화의 조회 조건을 붙인다.** 3번의 용어 정의 뒤에 `contracts/context/README.md`의 "대화의 조회 조건"을 붙인다. 넣는 자리와 남는 자리는 3번과 같다. 스팬의 정의 목록에는 넣지 않는다.
8. **물은 지표를 주지 않는 도구의 호출을 보내지 않는다**(ADR-T079-01). `bindings.json`의 `tool_outputs`에 있는 도구의 호출이면, 물은 지표(6번과 같은 것)가 모두 그 도구가 주는 지표(`tool_outputs`의 그 도구 항목의 값들)에 드는지 본다. 하나라도 들지 않으면 게이트웨이로 보내지 않고 `error_kind`가 `not_provided`인 실패로 돌려준다. 모델에게는 고정 문구를 준다. 이 도구는 사용자가 물은 지표를 주지 않는다는 것, 지표의 이름을 받는 조회 도구에 사용자가 쓴 말 그대로 넘겨 조회하라는 것, 이 도구가 주는 다른 지표의 값으로 대신 답하지 않는다는 것이다. 문구에 도구와 지표의 이름은 넣지 않는다.
   - 물은 지표가 비어 있으면 보낸다. 지표의 말이 한 번도 나오지 않은 세션의 "예산 현황 알려 줘"는 M1처럼 답한다.
   - 에이전트의 도구 목록에 `metric_arguments`의 도구가 하나도 없으면 견주지 않고 보낸다. 막아도 갈 곳이 없다.
   - 도구의 입력은 보지 않는다. 견주는 것은 사용자의 말과 도구의 이름뿐이다.
   - "잔액"이 가용 잔액을 가리키는 판에서 "얼마나 남았어?"의 물은 지표(가용 잔액, 편성, 집행, 약정)는 모두 `get_budget_status`가 주므로 보낸다. 집행 잔액을 가리키는 판에서는 집행 잔액을 주지 않으므로 보내지 않는다. "집행률은?"도 보내지 않는다. "왜 초과됐는지"(초과 집행액, 집행, 편성)는 두 판에서 모두 보낸다.

- 에이전트의 도구 목록에 없는 도구이면 `not_available`이 먼저다. 6번과 8번은 목록에 있는 도구만 본다. 그다음이 6번, 그다음이 8번이다. 지금은 `metric_arguments`와 `tool_outputs`에 함께 든 도구가 없어 한 호출에 둘이 함께 걸리지 않는다.
- 6번과 8번에서 사용자의 메시지를 모으거나 물은 지표를 셈하다 예외가 나면 게이트웨이로 보내지 않고 `call_failed`로 돌려준다. 예외의 글은 `result`에 넣지 않는다("하네스가 지킬 것" 6번). 실행은 실패가 아니다.
- 6번이 견주는 것은 말이 아니라 풀린 지표다. "얼마나 남았어"에 모델이 "잔액"을 넘기든 "가용 잔액"을 넘기든 보낸다.
- 6번과 8번은 권한 통제가 아니다. 게이트웨이는 사용자의 말을 모르므로 이것을 볼 수 없다. 무엇을 불러도 되는지는 그대로 도구 경계가 정한다.
- 막은 호출도 `tool.started`와 `tool.completed`의 짝과 스팬을 남긴다. 게이트웨이의 감사 기록에는 없다. 6번은 `tool.not_asked`, 8번은 `tool.not_provided`(둘 다 `info`) 한 줄에 `session_id`, `run_id`, `call_id`를 남기고 지표의 이름은 넣지 않는다.
- `context_mismatch`는 세 서비스 가운데 한쪽만 다시 띄웠을 때 난다. 어긋난 판으로 낸 값이 답에 들어가지 않게 하려는 것이다.
- **견주는 범위.** 4번과 5번은 성공한 결과만 본다. MCP 서버가 `isError`로 돌려준 글과 연결, 거부, 시간 초과로 끝난 호출은 견주지 않는다. 값이 없는 결과라서다. `isError`의 글은 M1처럼 그대로 모델에게 간다.
- **꼴이 틀린 것도 어긋난 것이다.** 결과가 JSON 객체이고 맨 위에 `context`가 있는데 그 값이 객체가 아니거나, `definitions`가 목록이 아니거나, 그 항목이 글자열이 아니거나, 패키지에 없는 id이거나, 계약의 조항(`contract.*`)이면 `context_mismatch`다. 조항은 해시가 맞아도 그렇다. 조항은 계산에 쓰는 정의가 아니고 스팬에도 자리가 없다.
- **견주지 않고 지나가는 것.** JSON으로 읽히지 않는 결과, 객체가 아닌 결과, 맨 위에 `context`가 없는 결과는 M1처럼 글 그대로 모델에게 간다. `context`를 쓰지 않는 도구(`list_expenses` 등)와 `get_budget_status`의 `found: false`가 여기에 든다. 하네스가 JSON을 읽는 라이브러리가 읽지 못하는 꼴(4,300자리가 넘는 정수, 맨 앞의 BOM, 객체 뒤에 붙은 글, 아주 깊은 겹침)에 든 `context`도 견주지 않고 지나간다. `context`가 두 번 들면 뒤의 것을 견준다. **이 길은 닫지 않는다**(ADR-T059-01). 견주기는 한쪽만 다시 띄워 판이 어긋난 것을 알아채는 장치다. 판이 어긋난 정직한 서버는 읽히는 JSON에 자기 판을 적는다. 거짓말하는 도구는 맞는 판을 적으면 그만이라, 이 길을 닫아도 막지 못한다. 도구 결과가 믿을 만한지는 도구 경계의 허용 목록과 MCP 서버의 검토가 맡는다.
- 어긋난 결과를 버릴 때 `tool.context_mismatch`(`warning`) 한 줄에 `session_id`, `run_id`, `call_id`를 남긴다. 버린 결과의 내용은 넣지 않는다.
- 게이트웨이의 행동 계약 검사가 막은 호출은 도구의 오류 결과(`isError`)로 온다. 하네스는 M1처럼 그 글을 모델에게 돌려준다. 고칠 것이 없다(`contracts/gateway/README.md`).
- 시험에서는 가짜 모델, 계약의 도구를 흉내 내는 MCP 서버, 임시 디렉터리의 패키지를 쓴다. 흉내 내는 서버가 `context.version`을 다르게 돌려주게 해서 4번을 본다.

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

**긴 세션은 다른 실행까지 늦춘다.** `context`가 있는 에이전트에서 하네스는 그 세션의 사용자 메시지 전부에서 이름을 다시 찾는다. 모델 호출마다 고르기와 대화의 조회 조건을, `metric_arguments`나 `tool_outputs`에 있는 도구의 호출마다 물은 지표를 계산한다(위 "컨텍스트 패키지"의 3, 6, 7, 8번. 8번은 T-080부터). 메시지 하나는 8,000자까지지만(`contracts/api/openapi.yaml`) 세션의 메시지 수에는 한도가 없다. 이 계산은 이벤트 루프에서 동기로 돌아, 그동안 같은 프로세스의 다른 실행도 멈춘다.

- 8,000자 메시지 200개인 세션에서 `security-reviewer`가 잰 값은 `conversation_scope` 2.7초, `asked_metrics` 0.7초, `select` 0.6초다(PR 77의 검토. T-067이 남긴 제안에서 옮겼고 그 파일은 커밋 `1124fcc`가 지웠다). 같은 PR의 `security-reviewer` 재검토(커밋 `11178b9`)는 같은 크기의 세션이 20초에서 0.97초가 됐다고 적었다. 무엇을 합친 값인지는 적혀 있지 않다. T-078이 다른 글 둘로 다시 재자 차례로 0.3~0.7초, 0.1초 이하, 0.1~0.3초였다. 글과 기계에 따라 달라지므로 크기의 어림으로만 읽는다.
- PoC에서는 한도도, 메시지마다의 결과를 기억해 두는 것도 생략한다. 시연의 대화는 몇 차례라 닿지 않는다. 승인을 기다리는 긴 세션이 생기는 M3의 설계(T-083)가 다시 본다(`docs/architecture/m2.md` 8절).

**"그 세션의 사용자 메시지 전부"는 대화 요약이 꺼져 있다는 것에 기댄다**(ADR-T013-01). 하네스는 `HumanMessage`를 모두 사용자의 말로 읽는다.

- 지금은 꺼져 있다. 하네스의 프로필이 `SummarizationMiddleware`를 뺀다(`services/harness/src/aiagenthub_harness/runtime.py`의 `PROFILE`). T-078이 deepagents 0.7.58에서 이 프로필로 만든 에이전트의 미들웨어에 요약이 없는 것을 보았고, 그 줄을 지우자 `services/harness/tests/test_run.py`의 `test_long_conversation_reaches_the_model_unchanged`가 실패하는 것도 보았다.
- 요약을 다시 넣으면 이 전제가 깨진다. T-078이 같은 판에서 요약을 켠 임시 에이전트로 보니, 모델 호출 쪽에서는 앞의 사용자 메시지가 사라지고 요약이 `HumanMessage`로 들어왔다. 고르기와 조회 조건이 앞 질문의 말을 잃거나 모델이 쓴 요약의 말을 사용자의 말로 읽게 된다. 요약을 만드는 모델 호출에도 사용자의 말이 아닌 `HumanMessage`가 붙는다. 도구 호출 쪽은 요약되지 않은 원래 메시지를 보았다. 그래서 물은 지표와 붙인 글이 서로 다른 대화를 볼 수 있다. 요약을 다시 넣는 작업은 사용자의 말만 가려 읽는 방법을 먼저 정한다.
