---
id: T-016
title: 하네스의 트레이스 전송
role: backend-dev
status: doing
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

(끝낼 때 채운다)
