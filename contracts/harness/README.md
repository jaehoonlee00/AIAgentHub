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
7. **대화의 조회 조건을 붙인다.** 3번의 용어 정의 뒤에 `contracts/context/README.md`의 "대화의 조회 조건"을 붙인다. 넣는 자리와 남는 자리는 3번과 같다. 스팬의 정의 목록에는 넣지 않는다. 에이전트의 도구 목록에 `bindings.json`의 `transfer_arguments`에 있는 도구가 있으면 그 글에 전용 신청의 부서를 적는 줄이 붙을 수 있다(ADR-T114-01). 모델에게 주는 글일 뿐이고, 하네스는 그 줄과 도구의 입력을 견주지 않는다.
8. **물은 지표를 주지 않는 도구의 호출을 보내지 않는다**(ADR-T079-01). `bindings.json`의 `tool_outputs`에 있는 도구의 호출이면, 물은 지표(6번과 같은 것)가 모두 그 도구가 주는 지표(`tool_outputs`의 그 도구 항목의 값들)에 드는지 본다. 하나라도 들지 않으면 게이트웨이로 보내지 않고 `error_kind`가 `not_provided`인 실패로 돌려준다. 모델에게는 고정 문구를 준다. 이 도구는 사용자가 물은 지표를 주지 않는다는 것, 지표의 이름을 받는 조회 도구에 사용자가 쓴 말 그대로 넘겨 조회하라는 것, 이 도구가 주는 다른 지표의 값으로 대신 답하지 않는다는 것이다. 문구에 도구와 지표의 이름은 넣지 않는다.
   - 물은 지표가 비어 있으면 보낸다. 지표의 말이 한 번도 나오지 않은 세션의 "예산 현황 알려 줘"는 M1처럼 답한다.
   - 에이전트의 도구 목록에 `metric_arguments`의 도구가 하나도 없으면 견주지 않고 보낸다. 막아도 갈 곳이 없다.
   - 도구의 입력은 보지 않는다. 견주는 것은 사용자의 말과 도구의 이름뿐이다.
   - "잔액"이 가용 잔액을 가리키는 판에서 "얼마나 남았어?"의 물은 지표(가용 잔액, 편성, 집행, 약정)는 모두 `get_budget_status`가 주므로 보낸다. 집행 잔액을 가리키는 판에서는 집행 잔액을 주지 않으므로 보내지 않는다. "집행률은?"도 보내지 않는다. "왜 초과됐는지"(초과 집행액, 집행, 편성)는 두 판에서 모두 보낸다.

- 에이전트의 도구 목록에 없는 도구이면 `not_available`이 먼저다. 6번과 8번은 목록에 있는 도구만 본다. 그다음이 6번, 그다음이 8번이다. 지금은 `metric_arguments`와 `tool_outputs`에 함께 든 도구가 없어 한 호출에 둘이 함께 걸리지 않는다.
- 6번과 8번(8번은 T-080부터)에서 사용자의 메시지를 모으거나 물은 지표를 셈하다 예외가 나면 게이트웨이로 보내지 않고 `call_failed`로 돌려준다. 로그는 `tool.failed`다. 예외의 글은 `result`에 넣지 않는다("하네스가 지킬 것" 6번). 실행은 실패가 아니다.
- 6번이 견주는 것은 말이 아니라 풀린 지표다. "얼마나 남았어"에 모델이 "잔액"을 넘기든 "가용 잔액"을 넘기든 보낸다.
- 6번과 8번은 권한 통제가 아니다. 게이트웨이는 사용자의 말을 모르므로 이것을 볼 수 없다. 무엇을 불러도 되는지는 그대로 도구 경계가 정한다.
- 막은 호출도 `tool.started`와 `tool.completed`의 짝과 스팬을 남긴다. 게이트웨이의 감사 기록에는 없다. 6번은 `tool.not_asked`, 8번은 `tool.not_provided`(둘 다 `info`) 한 줄에 `session_id`, `run_id`, `call_id`를 남기고 지표의 이름은 넣지 않는다.
- `context_mismatch`는 세 서비스 가운데 한쪽만 다시 띄웠을 때 난다. 어긋난 판으로 낸 값이 답에 들어가지 않게 하려는 것이다.
- **견주는 범위.** 4번과 5번은 성공한 결과만 본다. MCP 서버가 `isError`로 돌려준 글과 연결, 거부, 시간 초과로 끝난 호출은 견주지 않는다. 값이 없는 결과라서다. `isError`의 글은 M1처럼 그대로 모델에게 간다.
- **꼴이 틀린 것도 어긋난 것이다.** 결과가 JSON 객체이고 맨 위에 `context`가 있는데 그 값이 객체가 아니거나, `definitions`가 목록이 아니거나, 그 항목이 글자열이 아니거나, 패키지에 없는 id이거나, 계약의 조항(`contract.*`)이면 `context_mismatch`다. 조항은 해시가 맞아도 그렇다. 조항은 계산에 쓰는 정의가 아니고 스팬에도 자리가 없다.
- **견주지 않고 지나가는 것.** JSON으로 읽히지 않는 결과, 객체가 아닌 결과, 맨 위에 `context`가 없는 결과는 M1처럼 글 그대로 모델에게 간다. `context`를 쓰지 않는 도구(`list_expenses` 등)와 `get_budget_status`의 `found: false`가 여기에 든다. 하네스가 JSON을 읽는 라이브러리가 읽지 못하는 꼴(4,300자리가 넘는 정수, 맨 앞의 BOM, 객체 뒤에 붙은 글, 아주 깊은 겹침)에 든 `context`도 견주지 않고 지나간다. `context`가 두 번 들면 뒤의 것을 견준다. **이 길은 닫지 않는다**(ADR-T059-01). 견주기는 한쪽만 다시 띄워 판이 어긋난 것을 알아채는 장치다. 판이 어긋난 정직한 서버는 읽히는 JSON에 자기 판을 적는다. 거짓말하는 도구는 맞는 판을 적으면 그만이라, 이 길을 닫아도 막지 못한다. 도구 결과가 믿을 만한지는 도구 경계의 허용 목록과 MCP 서버의 검토가 맡는다.
- 어긋난 결과를 버릴 때 `tool.context_mismatch`(`warning`) 한 줄에 `session_id`, `run_id`, `call_id`를 남긴다. 버린 결과의 내용은 넣지 않는다.
- 게이트웨이의 행동 계약 검사가 막은 호출은 도구의 오류 결과(`isError`)로 온다. M2까지 하네스는 M1처럼 그 글을 모델에게 돌려주었다(`contracts/gateway/README.md`). M3부터는 고정 문구로 바꾼다(아래 "경계가 거부한 호출의 글").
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
- PoC에서는 한도도, 메시지마다의 결과를 기억해 두는 것도 생략한다. 시연의 대화는 몇 차례라 닿지 않는다. M3의 설계(T-083)가 다시 보았고 그대로 둔다. 승인을 기다리는 동안 실행이 멈춰 있지 않고 세션에 메시지가 쌓이지도 않아서, M3의 시연이 세션을 길게 만들지 않는다(`docs/architecture/m3.md` 8절).

**사용자 메시지를 하나도 읽지 못하면 "컨텍스트 패키지"의 6번은 막고 8번은 보낸다.** 물은 지표가 비면 6번은 풀린 지표가 거기에 없으므로 막고, 8번은 "지표의 말이 한 번도 나오지 않은 세션"으로 보고 보낸다. 하네스는 "메시지가 없는 세션"과 "메시지를 읽지 못한 것"을 가르지 않는다. 실행은 사용자 메시지로 시작하므로 지금은 메시지가 없는 대화에서 도구가 불리는 길이 없다(PR 95의 검토에서 넘어왔다).

**8번은 "갈 곳이 있는가"를 에이전트의 도구 목록으로만 본다.** 목록에 `metric_arguments`의 도구가 있으면 막는다. 정책이 사용자에 따라 그 조회 도구를 거부하게 되면, 8번이 막은 뒤 모델이 갈 곳이 없어 답하지 못한다. M3의 정책은 전용 신청에만 걸리고 조회는 누구나 하므로(`docs/prd/prd-m3.md` 6절) M3에서는 나지 않는다. 조회에 정책을 거는 때에 다시 정한다(PR 95의 검토에서 넘어왔다).

**"그 세션의 사용자 메시지 전부"는 대화 요약이 꺼져 있다는 것에 기댄다**(ADR-T013-01). 하네스는 `HumanMessage`를 모두 사용자의 말로 읽는다.

- 지금은 꺼져 있다. 하네스의 프로필이 `SummarizationMiddleware`를 뺀다(`services/harness/src/aiagenthub_harness/runtime.py`의 `PROFILE`). T-078이 deepagents 0.7.58에서 이 프로필로 만든 에이전트의 미들웨어에 요약이 없는 것을 보았고, 그 줄을 지우자 `services/harness/tests/test_run.py`의 `test_long_conversation_reaches_the_model_unchanged`가 실패하는 것도 보았다.
- 요약을 다시 넣으면 이 전제가 깨진다. T-078이 같은 판에서 요약을 켠 임시 에이전트로 보니, 모델 호출 쪽에서는 앞의 사용자 메시지가 사라지고 요약이 `HumanMessage`로 들어왔다. 고르기와 조회 조건이 앞 질문의 말을 잃거나 모델이 쓴 요약의 말을 사용자의 말로 읽게 된다. 요약을 만드는 모델 호출에도 사용자의 말이 아닌 `HumanMessage`가 붙는다. 도구 호출 쪽은 요약되지 않은 원래 메시지를 보았다. 그래서 물은 지표와 붙인 글이 서로 다른 대화를 볼 수 있다. 요약을 다시 넣는 작업은 사용자의 말만 가려 읽는 방법을 먼저 정한다.

## 쓰기 도구를 부를 때 (M3부터)

M3에서 시연 에이전트가 전용 신청(`request_budget_transfer`)을 부른다. 하네스는 아래 다섯을 더 지킨다. 이유는 `docs/decisions/ADR-T083-02-identity-and-intake-key-reach-the-tool.md`와 `ADR-T083-06-call-limits.md`에 있다. T-088이 구현했다.

**쓰기 도구**는 도구 계약(`contracts/tools/`)의 `annotations.readOnlyHint`가 `true`가 아닌 도구다. 하네스는 이름이 아니라 이 값으로 가린다.

1. **모든 도구 호출에 `X-Tool-Step-Id`를 보낸다.** 값은 LangGraph가 그 도구 단계에 정한 id다(`langgraph_checkpoint_ns`의 `tools:<id>`에서 `<id>`. UUID). 같은 단계를 재개해 다시 부르면 같은 값이고, 모델이 새로 낸 호출이면 다른 값이다(T-082가 LangGraph 1.3.6에서 프로세스를 죽였다 살려 확인했다. `docs/spikes/control-check.md`).
   - `call_id`와 다르다. `call_id`는 부를 때마다 새로 만들고 감사 기록을 잇는 데 쓴다. `step_id`는 "같은 신청인가"를 가리는 데 쓴다.
   - 모델이 채우는 입력에 넣지 않는다. 이벤트와 모델에게 가는 글에도 넣지 않는다.
   - 이 값을 얻지 못했거나 UUID가 아니면 그 호출을 보내지 않고 `call_failed`로 돌려준다. 값을 지어내지 않는다.
   - LangGraph를 올리면 이 값이 재개에서 같게 나오는지 다시 확인한다. 달라지면 재개가 새 신청을 만든다.
2. **응답 하나의 도구 호출 수를 센다.** 모델의 응답 하나에 든 도구 호출이 `AGENT_MAX_TOOL_CALLS_PER_RESPONSE`(기본 10)를 넘으면 **그 응답의 호출을 하나도 보내지 않는다.** 호출마다 `error_kind`가 `too_many_calls`인 실패로 돌려준다. 모델에게는 고정 문구를 준다. 한 번에 부를 수 있는 수와, 나눠서 다시 부르라는 것이다.
   - 호출 150개가 든 응답은 게이트웨이에 0개가 닿는다. 실행은 실패가 아니고 다음 모델 호출로 간다. 모델이 같은 일을 되풀이하면 `AGENT_MAX_MODEL_CALLS`(`step_limit`)에서 끝난다.
   - 실행 하나가 보낼 수 있는 도구 호출은 많아야 `AGENT_MAX_MODEL_CALLS` × 이 값(기본 200)이다.
3. **응답 하나에 쓰기 도구의 호출은 하나다.** 둘 이상이면 그 응답의 쓰기 호출을 **모두** 보내지 않고 `error_kind`가 `one_write_per_response`인 실패로 돌려준다. 같은 응답의 조회 호출은 보낸다. 모델에게는 고정 문구를 준다. 한 번에 한 건만 부를 수 있다는 것, 접수된 것이 없고 거부된 것도 아니라는 것, 답을 쓰지 말고 방금 함께 부른 것 가운데 사용자가 요청한 첫 건부터 이어서 한 건씩 부르라는 것, 그 앞에서 접수되거나 거부된 신청은 다시 부르지 말라는 것이다.
   - 같은 도구인지 같은 입력인지 가리지 않는다. 전용 신청 둘이 든 응답은 하나도 접수되지 않는다(AC-M3-11).
   - 사용자가 두 건을 말했고 모델이 응답 둘에 나눠 부르면, 단계가 다르므로 접수 키가 다르고 두 신청이 된다. 나눠 부르는 것은 모델의 동작이고 하네스가 보장하지 않는다. T-123이 두 건을 말한 문장 하나를 `gpt-5.4-mini`로 다섯 번 쟀을 때, 다섯 번 모두 처음에 둘을 함께 부르고 이 문구를 받은 뒤 나눠 불렀다. 문구에 "한 응답"이라고 적은 글로는 이어 부르지 않았다.
   - 모델이 이미 접수된 신청을 다시 부르면 하네스는 막지 않는다. 새 단계라 새 신청이 된다. 그래서 문구가 다시 부를 것을 방금 막힌 호출로 좁힌다.
4. **쓰기 도구의 호출이 결과 없이 끝나면 다른 고정 문구를 준다.** 연결이 끊겼거나 시간을 넘긴 `call_failed`다. 문구는 이 호출이 반영됐는지 알 수 없다는 것, 같은 호출을 다시 하지 말라는 것, 상태를 읽는 도구로 확인하라는 것이다. 조회 도구의 `call_failed` 문구("도구를 부르지 못했다…")는 그대로다.
   - 하네스는 실패한 호출을 스스로 다시 보내지 않는다(M1부터 그렇다). 게이트웨이도 다시 보내지 않는다.
   - 보내기를 시작한 뒤의 실패가 모두 여기에 든다(연결하지 못함, HTTP 오류, 시간 초과, 표에 없는 JSON-RPC 오류). 닿지 않은 것이 분명한 경우를 따로 가리지 않는다. 보내기 전에 끝난 것(도구 토큰을 만들지 못함, 1번의 값을 얻지 못함)은 조회와 같은 `call_failed` 문구다.
5. **사람이 쓴 글을 준 실행에서는 쓰기 도구를 부르지 않는다.** `AGENT_HUMAN_TEXT_TOOLS`(기본 `get_transfer_requests`)에 든 도구의 결과가 **사용자의 마지막 메시지 뒤에** 대화에 있으면 쓰기 도구의 호출을 보내지 않고 `error_kind`가 `write_after_human_text`인 실패로 돌려준다. 모델에게는 고정 문구를 준다. 접수된 것이 없다는 것과, 사용자가 다시 요청하면 신청할 수 있다는 것이다.
   - 까닭은 거절 사유다. 승인권자가 쓴 글이 상태 도구의 결과에 실려 모델에게 간다. 그 글이 "다시 신청하라"고 하면 모델이 사용자의 말 없이 신청할 수 있고, 그 신청은 신청자의 이름으로 정책을 지난다. "지시가 아니라 자료로 다룬다"를 지침에만 두지 않으려는 것이다.
   - 결과가 성공이든 오류든, 사유가 들어 있든 아니든 가리지 않는다. 그 도구를 보낸 때부터다. 같은 응답에 그 도구와 쓰기 도구가 함께 있으면 쓰기 호출을 보내지 않는다.
   - 하네스는 사용자의 마지막 메시지 뒤에 그 이름의 도구 호출이나 결과가 대화에 있는지를 본다. 그 호출을 하네스가 막았거나(2번, `not_available`) 호출이 실패해 오류 결과만 남은 때에도 쓰기를 막는다. 대화에 사용자의 메시지가 하나도 없으면 대화 전체를 본다.
   - 대화를 읽다 예외가 나면 2, 3, 5번 모두 그 호출을 보내지 않고 `call_failed`로 돌려준다("컨텍스트 패키지"의 6, 8번과 같다).
   - `AGENT_HUMAN_TEXT_TOOLS`의 이름이 도구 계약에 있는지는 하네스가 견주지 않는다. 없는 이름만 넣으면 이 규칙이 조용히 꺼진다. 기본값의 이름은 접수 도구와 상태 도구의 작업 전에는 도구 계약에 없고, 하네스는 정의를 요청마다 읽는다. 시작 실패는 빈 값뿐이다(`contracts/common.md`). 이름을 견주는 검사는 시연 에이전트에 두 도구를 넣는 작업이 `make check`에 둔다.
   - 대화의 메시지로 본다. 따로 적어 두는 상태가 없다. 그래서 사용자의 새 메시지가 오면 풀리고, 재개한 실행(새 `run_id`)에서는 풀리지 않는다.
   - 시연 흐름은 걸리지 않는다. 신청하는 실행은 상태 도구를 부르지 않고, 결과를 묻는 실행은 신청하지 않는다. "됐는지 보고 거절됐으면 다시 신청해 줘"는 한 번에 되지 않는다. 모델이 상태를 답하고 사용자가 다시 말해야 한다.
   - 4번과 이어진다. 쓰기 호출이 결과 없이 끝나 모델이 상태 도구로 확인했으면, 같은 실행에서 다시 신청하는 호출은 여기서 막힌다. 뜻한 동작이다.
   - 이 규칙은 쓰기 호출을 내는 대화가 상태 도구의 결과를 받은 그 대화라는 데 기댄다. 하위 에이전트는 꺼져 있다(M1부터). 켜면 주 모델이 사유를 읽고 일을 넘긴 하위 대화에는 그 결과가 없으므로 이 규칙을 다시 정한다.
   - 사람이 쓴 글을 결과에 싣는 도구가 늘면 이 목록에 더한다. 도구 계약의 설명에 "사람이 쓴 글"이라고 적힌 출력이 있는 도구가 대상이다.

보는 차례는 이렇다. 2번(수)이 맨 먼저다. 그다음 호출마다 `not_available`, 3번, 5번, "컨텍스트 패키지"의 6번, 8번이다. 3번에서 쓰기 호출을 세는 것은 에이전트의 도구 목록에 있는 도구뿐이다(없는 이름은 `not_available`이다). 다섯 모두 막은 호출에 `tool.started`와 `tool.completed`의 짝과 스팬을 남기고 게이트웨이의 감사 기록에는 없다. 로그는 `tool.too_many_calls`, `tool.one_write_per_response`, `tool.write_after_human_text`(셋 다 `warning`) 한 줄에 `session_id`, `run_id`, `call_id`를 남긴다.

### 경계가 거부한 호출의 글

도구 경계가 거부한 호출은 도구의 오류 결과로 돌아온다(`contracts/gateway/README.md`의 "거부의 글"과 "감사 기록 읽기"). M2까지는 이 글을 그대로 모델에게 주었다. M3부터는 글에서 처음 나오는 아래 낱말로 가려 **고정 문구를 준다.** `error_kind`는 `boundary_denied`다. 낱말 뒤의 조항 id, 해시, 판은 모델에게 주지 않는다. 그것은 감사 기록과 판정 기록에 있다.

| 낱말 | 모델에게 주는 문구의 내용 |
|---|---|
| `policy_denied not_requester` | 이 사용자는 전용을 신청할 권한이 없다. 신청은 접수되지 않았다 |
| `policy_denied over_limit` | 금액이 건당 한도를 넘는다. 신청은 접수되지 않았다 |
| `policy_denied`(그 밖) | 권한이 없어 거부됐다. 접수되지 않았다 |
| `contract_violation` | 업무 규칙에 맞지 않아 거부됐다(없는 부서나 비목, 같은 부서, 보내는 쪽의 잔액 부족 가운데 하나다). 접수되지 않았다 |
| `policy_unchecked`, `contract_unchecked`, `guardrail check failed` | 지금은 확인할 수 없어 접수되지 않았다. 권한이나 규칙의 문제라고 말하지 않는다 |
| `control_denied` | 이 도구는 쓸 수 없다. 접수되지 않았다 |
| `rate limit exceeded` | 이 실행에서 낼 수 있는 신청의 수를 넘었다. 접수되지 않았다. 이 실행에서는 다시 신청하지 않는다 |

**이벤트의 `denial`** (M4부터. ADR-T128-05). `boundary_denied`의 `tool.completed`에 위 표의 어느 줄이었는지를 이름으로 싣는다. 화면이 고정 문구를 읽어 까닭을 짐작하지 않게 하려는 것이다.

| 낱말 | `denial` |
|---|---|
| `policy_denied not_requester` | `not_requester` |
| `policy_denied over_limit` | `over_limit` |
| `policy_denied`(그 밖) | `policy_denied` |
| `contract_violation` | `contract_violation` |
| `policy_unchecked`, `contract_unchecked`, `guardrail check failed` | `unchecked` |
| `control_denied` | `not_allowed` |
| `rate limit exceeded` | `rate_limited` |

- 이벤트에만 싣는다. **모델에게 주는 글은 한 글자도 바꾸지 않는다.** 스팬에도 더하지 않는다.
- 세션의 이벤트를 읽는 사람은 지금도 `result`의 문구로 같은 것을 안다. 새로 드러나는 것이 없다.
- M3에서 저장된 이벤트에는 없다. 읽는 쪽은 없으면 까닭을 모르는 거부로 본다.

- 문구는 하네스의 코드에 둔다. 사용자 이름, 부서 이름, 금액, 한도의 값을 넣지 않는다.
- 모두 "접수되지 않았다"를 담는다. 모델이 거부된 신청을 접수됐다고 답하지 않게 하려는 것이다(AC-M3-04, AC-M3-21).
- **게이트웨이를 거친 글이 오는 꼴**(T-088이 agentgateway 1.8.1에 하네스를 붙여 확인했다. `services/harness/tests/test_gateway.py`). 검사 서비스가 답한 거부는 도구의 오류 결과(`isError`)로, **앞에 붙는 글 없이** `reason` 그대로 온다. `mcp: mcpGuardrails rejected: `는 감사 기록에만 붙는다. `guardrail check failed`는 `isError`가 아니라 JSON-RPC 오류(`-32603`)의 글로 온다. 하네스는 `isError`의 글에서는 표의 낱말을 모두, 글의 어디에 있어도 찾는다. JSON-RPC 오류의 글에서는 `guardrail check failed` 하나만 찾는다. 그 자리로 오는 것이 확인된 낱말이 그것뿐이고, 다른 JSON-RPC 오류는 쓰기 호출이 닿은 뒤에 난 것일 수 있어 "접수되지 않았다"고 말할 수 없다(그런 것은 4번의 문구를 받는다). JSON-RPC 오류의 글은 낱말을 찾는 데만 쓰고 모델에게 주지 않는다("하네스가 지킬 것" 6번). `guardrail check failed`에서 "접수되지 않았다"가 참인 것은 검사가 요청에만 걸리기 때문이다(기준 설정의 `tools/call: request`). 응답에 검사를 거는 변경은 이 표를 함께 본다.
- **`rate limit exceeded`는 게이트웨이가 스스로 낸 글이다**(T-113). 실행 하나의 전용 신청이 게이트웨이의 상한(`localRateLimit`, 5개. ADR-T083-06)을 넘으면 검사 서비스에 묻기 전에 게이트웨이가 `isError`로 `rate limit exceeded (retry after …s; limit 5, remaining 0)`를 준다(`contracts/gateway/README.md`의 "감사 기록 읽기"). 그 호출은 MCP 서버에 닿지 않았으므로 "접수되지 않았다"가 참이다. M3의 첫 판에서는 이 글이 그대로 모델에 갔다. "접수되지 않았다"가 없고 "retry after"가 있어 모델이 다시 신청하거나 흐리게 답할 수 있었다. 기다릴 시간과 상한의 값은 모델에게 주지 않는다. 통은 한 시간에 하나씩만 다시 찬다(기준 설정의 `fillInterval`). 그래서 "이 실행에서는 다시 신청하지 않는다"고 말한다. 사용자가 새로 요청하면 새 실행이고 새 통이다.
- 표에 없는 `isError`의 글은 M1처럼 그대로 준다.
- **MCP 서버가 스스로 낸 `isError`의 글에 표의 낱말이 있어도 고정 문구로 바뀐다.** 하네스는 그 글이 경계에서 왔는지 MCP 서버에서 왔는지 가릴 수 없다. 원장 MCP 서버의 오류 글은 이 낱말을 쓰지 않는다. **이 문구가 맞는 것은 그 약속 하나에 기댄다.** 쓰게 되면 모델이 "접수되지 않았다"를 받는데, 접수 도구의 `isError`가 모두 접수되지 않은 것은 아니다. 줄을 넣는 문장을 보낸 뒤 끊기면 서버는 `isError`로 "접수됐는지 알 수 없다"는 글을 준다(`server.py`의 `UNKNOWN`). 원장 MCP 서버의 오류 글을 고치는 PR은 이 표의 낱말이 들어가지 않는지 본다.
- 로그는 `tool.boundary_denied`(`info`) 한 줄에 `session_id`, `run_id`, `call_id`를 남긴다. 거부의 글은 넣지 않는다.
- 이 표는 도구 경계의 글에 기댄다. 경계의 글을 바꾸는 PR은 이 표를 함께 바꾼다.

### 결정이 대화에 들어오는 길

승인을 기다리는 동안 실행은 멈춰 있지 않다. 전용 신청의 호출은 접수되면 바로 끝나고, 모델이 접수됐다고 답하고, 실행은 `completed`가 된다(ADR-T083-01). 승인이나 거절은 대화 밖에서 일어난다. 하네스는 그것을 대화에 넣어 주지 않는다. 사용자가 같은 세션에서 다시 물으면 모델이 `get_transfer_requests`를 불러 지금의 상태를 읽는다.

- 그 도구는 입력이 없고 `bindings.json`의 `metric_arguments`와 `tool_outputs`에 없다. "컨텍스트 패키지"의 6번과 8번에 걸리지 않는다.
- "전용 됐어? 영업3팀 지금 얼마 남았어?"에서 `get_budget_status`가 막히지 않는 것을 `aiagenthub_context.asked_metrics`로 셈해 보았다(`docs/architecture/m3.md` 10절). 첫 판에서 물은 지표는 가용 잔액과 그 기초 지표이고 모두 그 도구가 준다.
- 거절 사유는 사람이 쓴 글이고 도구의 결과에 실려 모델에게 간다. 200자 한 줄이다. 하네스는 글을 고치거나 가리지 않는다. 대신 그 결과를 준 실행에서는 쓰기 도구를 부르지 않는다(위의 5번).
