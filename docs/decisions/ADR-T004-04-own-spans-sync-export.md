# ADR-T004-04: 트레이스는 하네스가 OpenTelemetry로 직접 만들고 끝나는 즉시 보낸다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: architect
- 수준: L1

## 맥락

AC-12는 강제 종료 전에 끝난 호출이 트레이스에 남기를 요구한다. AC-16은 비밀이 트레이스에 남지 않기를 요구한다. 관측 도구는 기준 스택의 Langfuse다.

## 결정

하네스의 미들웨어에서 실행, 모델 호출, 도구 호출의 스팬을 OpenTelemetry SDK로 만든다. 속성은 GenAI 이름을 쓰고 OTLP/HTTP로 Langfuse에 보낸다. 스팬은 끝나는 즉시 보낸다. 강제 종료 전에 끝난 스팬이 받는 쪽에 도착하는 것을 확인했다.

## 버린 대안

- Langfuse의 LangChain 콜백: 코드는 줄지만 무엇이 기록되는지를 우리가 정하지 못하고, 시험에 Langfuse가 필요해진다.
- 모아서 보내기: 강제 종료 때 끝난 호출의 스팬을 잃는다.

## 따를 것

- 관측 SDK로 `langfuse` 패키지를 넣지 않는다. `opentelemetry-sdk`와 `opentelemetry-exporter-otlp-proto-http`를 쓴다.
- 받는 쪽이 느리면 실행도 느려진다. 동시 사용자를 늘릴 때 전송 방식을 다시 정한다.
- 속성과 규칙은 `contracts/telemetry/`에 있다.
