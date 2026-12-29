---
id: T-013
title: 하네스의 루프, 도구 호출, 재개
role: backend-dev
status: doing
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

(끝낼 때 채운다)
