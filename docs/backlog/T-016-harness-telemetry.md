---
id: T-016
title: 하네스의 트레이스 전송
role: backend-dev
status: done
phase: 4
milestone: M1
depends_on: [T-013]
owns: [services/harness/]
---

## 목표

모델 호출과 도구 호출을 트레이스로 남겨, 중단된 실행까지 세션 ID로 찾을 수 있게 한다.

## 산출물

- `contracts/telemetry/`의 스팬과 속성 전부. 실행, 모델 호출, 도구 호출.
- OTLP/HTTP 전송. 끝나는 즉시 보내고 시간 제한은 2초다. 주소가 없으면 보내지 않고 경고를 남긴다.
- 하네스가 만든 스팬만 보내는 거르기.

## 완료 기준

- 시험 안의 가짜 OTLP 서버로 확인한다. 모든 스팬이 `span-attributes.schema.json`에 맞고 `session.id`와 `user.id`가 있다.
- 도구가 도는 도중에 SIGKILL로 죽여도 앞서 끝난 모델 호출과 도구 호출의 스팬이 도착해 있다. 재개하면 새 트레이스가 같은 세션 ID로 생긴다.
- 도구 스팬의 `aiagenthub.call_id`가 요청 헤더 `X-Tool-Call-Id`와 같고, 같은 요청의 `traceparent`가 그 스팬을 가리킨다.
- 실패한 도구 호출의 스팬이 `ERROR`다. 받는 쪽이 꺼져 있어도 실행이 끝난다.
- 모델 키, 도구 토큰, 예외의 글이 스팬에 없다. 라이브러리가 만든 스팬은 나가지 않는다.
- `security-reviewer` 검토를 받았다. `make check`와 `make check-integration`이 통과한다.

## 참고

- 채우는 수용 기준: AC-07, AC-12, AC-13, AC-16.

## 결과

**한 일.** 실행, 모델 호출, 도구 호출의 스팬에 계약의 속성을 모두 넣고 OTLP/HTTP로 보낸다. 속성과 전송은 `telemetry.py`에 있다. T-009의 제안대로 전송이 프록시 환경 변수를 따르지 않게 했다. T-015의 제안(도구 결과가 JSON인지 글인지)은 계약 PR 22에서 "모델에게 돌려준 글 그대로"로 정했다.

**검증.** 가짜 OTLP 서버가 받은 모든 스팬을 `span-attributes.schema.json`과 견준다. 진짜 PostgreSQL로 완료 기준을 모두 확인했다. `make check`와 `make check-integration`이 통과한다.

**정한 것.**

- 메시지는 OpenTelemetry GenAI의 형식(`role`과 `parts`)으로 적는다.
- 에이전트 정의를 읽지 못해도 해시는 필수 속성이다. 읽지 못한 파일은 빈 것으로 보고 해시한다. 이때 `error.type`은 `agent_definition_invalid`다. 폴더에 들어갈 권한이 없는 경우만 `internal_error`다.
- 모델이 만든 글에 UTF-8로 쓸 수 없는 글자가 있으면 `?`로 바꾼다. 그대로 두면 스팬을 통째로 잃는다.
- `OTEL_EXPORTER_OTLP_TRACES_HEADERS`의 형식이 틀리면 시작하지 않는다. 전송기가 틀린 헤더의 값을 경고에 적기 때문이다.
- 계약에 없는 `OTEL_EXPORTER_OTLP_HEADERS`가 있으면 시작하지 않는다. 전송기가 검사하지 않은 헤더를 대신 읽는다.
- 표본 추출과 스팬 속성의 한도를 바꾸는 환경 변수는 따르지 않는다. 스팬이나 필수 속성이 빠지면 AC-12를 채울 수 없다.
- 취소된 호출의 스팬은 `ERROR`가 아니고 결과가 없다.

**알려진 한계.** 시간 제한 2초는 전송 전체가 아니라 연결과 읽기마다 걸린다. 응답을 조금씩 흘려보내는 서버면 한도 없이 늦어지고, 그동안 진입 API도 멈춘다(보안 검토에서 스팬 하나에 12초를 쟀다). 받는 쪽이 내부의 Langfuse라는 전제로 받아들인다.

**새로 생긴 일.** `docs/backlog/inbox/T-016-trace-data-boundary.md`

**확인하지 못한 것.** Langfuse 화면에서 보이는 모습(T-008이 병합되지 않았다).
