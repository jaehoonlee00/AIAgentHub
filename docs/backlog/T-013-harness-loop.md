---
id: T-013
title: 하네스의 루프, 도구 호출, 재개
role: backend-dev
status: done
phase: 4
milestone: M1
depends_on: [T-006]
owns: [services/harness/]
---

## 목표

에이전트 정의를 읽어 Deep Agents 루프를 돌리고, 도구를 게이트웨이로만 부르고, 중단된 자리에서 이어 가는 하네스를 만든다. 트레이스 전송은 T-016이 이어서 한다.

## 산출물

- `contracts/harness/README.md`의 `open_harness`와 `Harness` 구현. "하네스가 지킬 것" 1~8을 모두 따른다.
- 실행마다 에이전트 정의를 새로 읽기, `contracts/tools/`에서 도구 정의 읽기, 내장 도구 빼기(`docs/architecture/m1.md` 5절).
- 설정으로 바꾸는 모델 호출. Chat Completions만 쓴다.
- 도구 호출마다 새 연결, 새 토큰, 새 `call_id`. 헤더는 `contracts/gateway/README.md`를 따른다.
- `checkpoint` 스키마를 쓰는 비동기 체크포인터.
- 실행과 도구 호출의 스팬을 OpenTelemetry로 만들어 `run.started`의 `trace_id`와 `traceparent`에 쓴다. 밖으로 보내지는 않는다.

## 완료 기준

- 가짜 모델과 게이트웨이 자리의 가짜 MCP 서버, 진짜 PostgreSQL로 아래를 확인한다(`integration`).
  - 모델 호출 넷과 도구 호출 셋 뒤에 답이 나온다. 이벤트가 `contracts/harness/event.schema.json`에 맞고 순서가 계약과 같다.
  - 지침 파일을 고치면 다시 띄우지 않아도 다음 실행의 모델 요청에 반영된다. 모델 요청의 도구 목록이 정의와 정확히 같다.
  - 둘째 도구가 도는 동안 프로세스를 SIGKILL로 죽이고 새 프로세스에서 이어 가면 첫 도구는 다시 불리지 않고 끝난다. 여러 도구를 한꺼번에 부른 경우도 확인한다.
  - 계약의 재개 경우 셋(메시지 없음, 단계 남음, 단계 없음)이 각각 맞게 돈다. 후속 질문의 모델 요청에 앞선 질문과 답이 있다.
  - 게이트웨이에 닿지 못해도 도구 오류로 돌려주고 답까지 간다. 목록에 없는 도구는 `not_available`이고 게이트웨이로 나가지 않는다.
  - 오류 코드 표의 상황마다 맞는 `HarnessError`가 난다.
  - 모델이 401과 함께 키를 되돌려줘도 체크포인트, 이벤트, 로그, 예외의 연결에 키가 없다. 도구 토큰도 없다.
  - LangSmith 전송이 켜져 있으면(`LANGCHAIN_TRACING_V2` 포함) 시작하지 않는다. 취소하면 `CancelledError`가 그대로 올라온다.
- `security-reviewer` 검토를 받았다. `make check`와 `make check-integration`이 통과한다.

## 참고

- 채우는 수용 기준: AC-02, AC-03, AC-04, AC-07, AC-08, AC-09, AC-10, AC-16.
- 진입 API(T-014)와 동시에 진행한다. 약속은 `contracts/harness/`뿐이다.
- 재개, 내장 도구 빼기, 게이트웨이 호출은 T-003과 T-004에서 방법을 확인했다. `docs/spikes/harness-min/`과 ADR-T004-03을 먼저 본다.

## 결과

**한 일.** `open_harness`와 하네스를 `services/harness/`에 만들었다. 정의와 도구 계약은 실행마다 새로 읽고, 모델 호출과 도구 호출은 미들웨어 하나(`middleware.py`)가 감싼다. 이 미들웨어가 모델의 예외를 실패 코드로 바꾸고, 호출 수를 세고, 도구를 게이트웨이용으로 바꿔 끼우고, 이벤트와 스팬을 만든다.

**검증.** 가짜 모델, 가짜 MCP 서버, 진짜 PostgreSQL로 완료 기준을 모두 확인했다. 더해서 본 것:

- 체크포인터가 쓰기를 멈추는 자리를 하나씩 옮겨 가며 모두 재개했다. 이 시험이 오류 하나를 찾았다. LangGraph의 `state.next`는 결과까지 쓴 단계를 빼고 알려 주어, 결과를 상태에 합치기 전에 죽으면 끝난 실행처럼 보인다. 그래서 `state.tasks`로 남은 단계를 본다.
- 진짜 agentgateway와 `contracts/gateway/reference-config.yaml`로 토큰과 헤더가 통과하고, 감사 기록의 `audit.call_id`와 `trace.id`가 이벤트와 같다.

**정한 것.**

- (ADR-T013-01) Deep Agents의 대화 요약을 뺐다. 요약은 실패하면 모델을 따로 다시 부르는데, 이 호출은 예외를 바꾸고 호출 수를 세는 자리를 거치지 않는다. 대화가 모델의 한도를 넘으면 `model_error`로 끝난다. 큰 도구 결과를 파일로 옮기는 기능도 껐다.
- (ADR-T013-01) 모델 객체가 알려 주는 제공자 이름을 `aiagenthub`로 바꿨다. `openai`로 두면 `MODEL_NAME`에 따라 deepagents의 내장 프로필이 지침을 덧붙이고 게이트웨이를 거치지 않는 도구(`write_todos`)를 더한다.
- 빈 답, 길이 제한에 잘린 응답, JSON이 깨진 도구 입력, id 없는 도구 호출은 해석할 수 없는 응답(`model_error`)으로 본다. 408은 시간 초과로 보아 `model_unavailable`이다.
- 에이전트 정의의 스키마는 패키지 안에 사본을 둔다. 환경 변수로 받는 경로에 없기 때문이다. 시험이 계약과 같은지 본다.

- 게이트웨이 연결은 프록시 환경 변수를 따르지 않는다. 따르면 도구 토큰이 프록시로 나간다. 모델 연결은 따른다. 같은 설정이 `SSL_CERT_FILE`도 무시하게 하므로, 사설 CA로 https 게이트웨이를 쓸 때는 다시 정한다.
- `OTEL_SDK_DISABLED=true`면 시작하지 않는다. `trace_id`와 `traceparent`가 없어지기 때문이다.

**새로 생긴 일.** `docs/backlog/inbox/`의 도구 호출 수 상한, 쓰기 도구의 멱등 키, 계약에 더 적을 것.

**확인하지 못한 것.** 실제 모델(T-022). 스팬은 이름과 상태만 있고 속성과 전송은 T-016이 한다.
