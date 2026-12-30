# 트레이스의 약속

하네스가 OpenTelemetry로 직접 스팬을 만들어 OTLP/HTTP로 보낸다. 받는 쪽은 Langfuse이고, 시험에서는 OTLP를 받는 가짜 서버다. 속성은 `span-attributes.schema.json`에 있다.

- **실행 하나가 트레이스 하나다.** 재개하면 새 트레이스가 생기고 `session.id`로 묶인다.
- **모든 스팬에 `session.id`와 `user.id`를 넣는다.** 강제 종료되면 뿌리 스팬은 끝나지 못해 전송되지 않는다. 자식 스팬만으로도 세션을 찾을 수 있어야 한다.
- **스팬은 끝나는 즉시 보낸다**(`SimpleSpanProcessor`). 모아 보내면 강제 종료 때 끝난 호출의 스팬까지 잃는다.
- 보내기의 시간 제한은 2초다. 받는 쪽이 없으면 스팬마다 약 1초 늦어지고, 실행은 실패하지 않는다. 전송은 이벤트 루프를 막으므로 PoC에서만 쓰는 방식이다.
- 도구 호출이 실패하면 스팬 상태를 `ERROR`로 하고 `error.type`을 넣는다.
- 예외를 스팬에 자동으로 기록하지 않는다(`record_exception=False`, `set_status_on_exception=False`). 예외의 글에 비밀이 섞일 수 있다.
- 하네스가 만든 스팬만 보낸다. `fastmcp` 같은 라이브러리가 만드는 스팬은 계측 범위(instrumentation scope)로 걸러 뺀다. 게이트웨이의 스팬은 M1에서 모으지 않는다.
- 외부로 나가는 원격 측정을 끈다: `LANGSMITH_TRACING=false`와 `LANGSMITH_TRACING_V2=false`(`LANGCHAIN_TRACING_V2`보다 먼저 읽힌다), Langfuse 서버의 `TELEMETRY_ENABLED=false`, 그 저장소인 SeaweedFS의 `-master.telemetry=false`. 뒤의 둘은 기본값이 켜짐이다.

Langfuse 4.106.0의 수신 코드에서 `session.id`, `user.id`, `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`를 읽는 것을 확인했다. T-008에서 서버를 띄워 이 약속의 속성을 넣은 시험 스팬 셋(실행, 모델 호출, 도구 호출)을 보냈다. 세션 ID로 찾아 화면에서 세션과 스팬 셋을, API에서 입력과 출력을 보았다. 그때 시험 스팬의 메시지는 `role`과 `content`로 적은 것이었고, 지금은 스키마가 정한 `parts` 형식으로 보낸다(T-028). 하네스가 보낸 트레이스는 T-021에서 보았다. 세션 ID로 찾으면 강제 종료 전, 재개 뒤, 후속 질문의 실행이 한 세션에 나오고, `parts` 형식의 메시지는 지침, 질문, 도구 호출, 답으로 나뉘어 읽을 수 있게 나온다(`docs/prd/m1-verification.md`의 "Langfuse에서 본 것").

API로 읽을 때는 `/api/public/v2/observations?sessionId=...&fields=core,basic,io`를 쓴다(입력과 출력을 읽는 것을 확인한 형태다). 4.106.0을 빈 볼륨에서 띄우면 예전 조회 API(`/api/public/traces`, `/api/public/sessions`)는 404로 답한다. 띄우고 확인하는 명령은 `infra/langfuse/README.md`에 있다.

## 어떤 정의로 답했는지

M2에서 더한다(지점 E). 에이전트 정의에 `context`가 있을 때 하네스가 아래를 넣는다. 속성의 형식은 `span-attributes.schema.json`에 있다. 모두 있어도 되고 없어도 되는 속성이라 M1의 스팬은 그대로 맞는다.

| 스팬 | 넣는 것 | 값의 출처 |
|---|---|---|
| 실행, 모델 호출, 도구 호출 | 패키지의 id와 판 | 하네스가 시작할 때 읽은 패키지 |
| 모델 호출 | 그 요청에 붙인 정의의 `id@해시` | 하네스의 고르기(`contracts/context/README.md`) |
| 도구 호출 | 도구가 쓴 정의의 `id@해시`, 풀린 지표와 범위 | 도구 결과의 `definitions`, `metric`, `scope`. 결과에 `context`가 있는 도구만 |

- **값은 하네스와 도구가 적은 것이다.** 모델이 낸 글이나 모델이 채운 도구 입력에서 뽑지 않는다. 시험은 가짜 모델이 답에 엉뚱한 id와 판을 적게 하고, 스팬의 값이 그것이 아니라 고른 정의와 도구 결과의 것임을 본다.
- 판은 정의를 쓴 스팬마다 넣는다. 뿌리 스팬은 강제 종료되면 전송되지 못한다(`session.id`를 모든 스팬에 넣는 것과 같은 이유다).
- 모델에 보낸 글(`gen_ai.input.messages`)에는 붙인 정의가 그대로 들어 있다. 정의를 붙이는 일은 이 스팬을 만드는 미들웨어보다 바깥에서 하거나 같은 미들웨어 안에서 한다. 안쪽에서 하면 모델에는 가는데 스팬에는 남지 않는다.
- 도구가 하네스와 다른 판으로 계산했으면(`context_mismatch`) 도구 호출의 스팬은 `ERROR`이고 `error.type`이 `context_mismatch`다. `aiagenthub.context.version`에는 하네스의 판을 넣는다. 도구가 돌려준 판과 정의는 넣지 않는다.

**값이 비는 때.** 속성이 없는 것과 빈 목록은 뜻이 다르다. 스팬을 읽는 시험과 검증은 아래대로 읽는다.

| 스팬 | 때 | `aiagenthub.context.definitions` | `aiagenthub.context.resolved` |
|---|---|---|---|
| 모델 호출 | 고른 정의가 하나도 없다(글을 붙이지 않았다) | `[]` | 없다(이 스팬에는 늘 없다) |
| 도구 호출 | 결과에 `context`가 없다(`context`를 쓰지 않는 도구, `get_budget_status`의 `found: false`), 결과가 JSON으로 읽히지 않거나 객체가 아니다, 또는 호출이 실패했다(`isError`, 거부, 시간 초과, `context_mismatch`, `not_asked`, `not_provided`) | 없다 | 없다 |
| 도구 호출 | 결과에 `context`는 있고 `definitions`가 없다(`query_budget_metric`의 `undefined`) | 없다 | 없다 |
| 도구 호출 | 결과에 `definitions`는 있고 `metric`도 `scope`도 없다(`get_budget_status`의 `found: true`) | 그 목록 | 없다 |
| 도구 호출 | 결과에 `metric`이나 `scope`가 있다(`query_budget_metric`의 `ok`, `not_found`, `not_computable`) | 결과에 `definitions`가 있으면 그 목록 | 둘 가운데 있는 것만 담은 객체 |

- 패키지의 id와 판은 위의 어느 때에도 세 스팬 모두에 있다.
- 읽히지 않는 결과는 하네스가 견주지 않고 지나가게 둔다(`contracts/harness/README.md`의 "견주지 않고 지나가는 것"). 그 스팬은 `ERROR`가 아니다. 그래서 `context`를 쓰는 도구의 결과가 정의 없이 지나간 것은 스팬의 속성만으로는 `context`를 쓰지 않는 도구와 가릴 수 없다. 도구의 이름과 `gen_ai.tool.call.result`를 함께 본다. 알려진 한계다.
- 모델 호출의 `[]`는 "정의를 고르는 일을 했고 고른 것이 없다"는 뜻이다. `context`가 없는 에이전트의 스팬에는 이 속성이 없다. `langfuse.observation.metadata.context_definitions`는 이때 빈 글이고 정의마다의 키는 없다.
- `resolved`의 `metric`과 `scope`는 도구가 준 것을 꼴을 보지 않고 옮긴다. `definitions`와 달리 하네스가 스스로 계산해 견줄 것이 없다. 계약의 도구는 `outputSchema`에 맞는 값만 낸다(`contracts/tools/README.md`의 "값을 내지 못하는 때"). 다른 서버가 JSON에 없는 수(`NaN`)를 주면 이 속성은 엄격한 JSON이 아닐 수 있다. 읽는 쪽은 읽히지 않으면 없는 것으로 다룬다.

### Langfuse에서 찾기

같은 값을 두 이름으로 넣는다. `aiagenthub.context.*`가 약속의 이름이고, `langfuse.observation.metadata.*`는 Langfuse의 화면과 API에서 찾으려고 한 번 더 넣는 것이다(`docs/decisions/ADR-T034-04-compiler-and-trace.md`). Langfuse는 접두사가 없는 속성을 `metadata.attributes.<이름>` 아래에 두는데, 그 자리는 화면의 검색으로 찾아지지 않았다(`docs/spikes/context-check.md`의 E).

| 찾는 것 | 화면의 검색창 | API(`/api/public/v2/observations`의 `filter`) |
|---|---|---|
| 어느 판을 쓴 실행 | `metadata.context_version:<판 64자>` | 메타데이터 키 `context_version`이 그 값과 같음 |
| 어느 정의의 어느 해시를 쓴 실행 | `metadata.context_def_metric_available_balance:<해시>` | 메타데이터 키 `context_def_metric_available_balance`가 그 값과 같음 |

- 정의마다 키 하나를 두는 것은 Langfuse의 검색이 "같음"으로 찾기 때문이다. 쉼표로 이은 `context_definitions`는 한 스팬에 쓰인 정의를 한눈에 보는 용도다.
- 4.106.0에서 확인한 것이다. T-033이 시험 스팬으로 정의마다 키를 두는 방법을 확인했고, T-053이 하네스가 실제로 보낸 스팬을 `context_version`과 `context_def_term_balance`로 찾았다. 화면의 검색 결과와 API로 센 스팬의 수가 같았다(AC-M2-13, `docs/prd/m2-verification.md`의 "Langfuse에서 본 것").
- Langfuse를 다른 것으로 바꾸면 `langfuse.*` 이름만 버리면 된다. 시험은 `aiagenthub.context.*`로 판정한다.
