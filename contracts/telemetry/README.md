# 트레이스의 약속

하네스가 OpenTelemetry로 직접 스팬을 만들어 OTLP/HTTP로 보낸다. 받는 쪽은 Langfuse이고, 시험에서는 OTLP를 받는 가짜 서버다. 속성은 `span-attributes.schema.json`에 있다.

- **실행 하나가 트레이스 하나다.** 재개하면 새 트레이스가 생기고 `session.id`로 묶인다.
- **모든 스팬에 `session.id`와 `user.id`를 넣는다.** 강제 종료되면 뿌리 스팬은 끝나지 못해 전송되지 않는다. 자식 스팬만으로도 세션을 찾을 수 있어야 한다.
- **스팬은 끝나는 즉시 보낸다**(`SimpleSpanProcessor`). 모아 보내면 강제 종료 때 끝난 호출의 스팬까지 잃는다.
- 보내기의 시간 제한은 2초다. 받는 쪽이 없으면 스팬마다 약 1초 늦어지고, 실행은 실패하지 않는다. 전송은 이벤트 루프를 막으므로 PoC에서만 쓰는 방식이다.
- 도구 호출이 실패하면 스팬 상태를 `ERROR`로 하고 `error.type`을 넣는다.
- 예외를 스팬에 자동으로 기록하지 않는다(`record_exception=False`, `set_status_on_exception=False`). 예외의 글에 비밀이 섞일 수 있다.
- 하네스가 만든 스팬만 보낸다. `fastmcp` 같은 라이브러리가 만드는 스팬은 계측 범위(instrumentation scope)로 걸러 뺀다. 게이트웨이의 스팬은 M1에서 모으지 않는다.
- 외부로 나가는 원격 측정을 끈다: `LANGSMITH_TRACING=false`와 `LANGSMITH_TRACING_V2=false`(`LANGCHAIN_TRACING_V2`보다 먼저 읽힌다), Langfuse 서버의 `TELEMETRY_ENABLED=false`.

Langfuse 4.106.0의 수신 코드에서 `session.id`, `user.id`, `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`를 읽는 것을 확인했다. 서버를 띄워 화면으로 보지는 않았다.
