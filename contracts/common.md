# 공통 규칙

## 오류 형식

HTTP 오류는 RFC 9457(`application/problem+json`)에 `code`를 더한 형식이다. 처리하지 못한 예외와 프레임워크가 만드는 검증 오류도 같은 형식으로 바꾼다. `detail`에는 사용자가 고칠 수 있는 내용만 적는다. 예외의 글, 접속 정보, 스택은 넣지 않는다.

| code | 상태 | 뜻 |
|---|---|---|
| `invalid_request` | 400 | 본문, 경로, 헤더의 형식이 틀렸다 (FastAPI의 기본 422 대신) |
| `missing_identity` | 401 | `X-User-Id`가 없거나 형식이 틀렸다. 다른 검사보다 먼저 본다 |
| `session_not_found` | 404 | 그런 세션이 없다 |
| `agent_not_found` | 404 | 그런 에이전트 정의가 없다 |
| `run_in_progress` | 409 | 이미 도는 실행이 있다 |
| `resume_required` | 409 | 중단되거나 실패한 세션이다. 먼저 재개한다 |
| `nothing_to_resume` | 409 | 완료된 세션이다 |
| `internal_error` | 500 | 그 밖 |

실행의 실패 코드(`run.failed`의 `error_code`)는 `harness/README.md`에 있다.

## 설정

- 설정은 환경 변수로만 받는다. 시작할 때 한 번 읽어 검사하고, 필수 값이 없으면 이름을 밝히고 끝낸다. 비밀의 값은 오류에 넣지 않는다.
- 비밀은 `SecretStr`처럼 출력해도 가려지는 형식으로 다룬다. 저장소에는 `.env.example`만 둔다.
- 로컬에서 쓰는 서명 키와 DB 비밀번호는 만들어 쓰고 커밋하지 않는다.

| 변수 | 쓰는 곳 | 기본값 | 내용 |
|---|---|---|---|
| `DATABASE_URL` | 진입 API, 하네스 | 필수 | `runtime` 역할의 접속 주소 (비밀) |
| `DEFAULT_AGENT_ID` | 진입 API | `expense-agent` | |
| `TOOL_TOKEN_PRIVATE_KEY_FILE` | 진입 API | 필수 | ES256 개인 키 PEM 파일의 경로 |
| `TOOL_TOKEN_KEY_ID` | 진입 API | `k1` | JWT의 `kid` |
| `MODEL_BASE_URL`, `MODEL_NAME` | 하네스 | 필수 | OpenAI 호환 엔드포인트 (`/v1`까지) |
| `MODEL_API_KEY` | 하네스 | 필수 | 비밀 |
| `MODEL_TIMEOUT_SECONDS` | 하네스 | `120` | 재시도는 2회 |
| `AGENT_MAX_MODEL_CALLS` | 하네스 | `20` | 실행 하나의 모델 호출 상한 |
| `AGENT_DEFS_DIR` | 하네스 | `packages/agent-defs` | |
| `TOOL_CONTRACTS_DIR` | 하네스 | `contracts/tools` | |
| `MCP_GATEWAY_URL` | 하네스 | 필수 | 예: `http://gateway:9102/mcp` |
| `TOOL_TIMEOUT_SECONDS` | 하네스 | `60` | |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | 하네스 | 없음 | OTLP/HTTP 주소. 없으면 보내지 않고 시작할 때 경고를 남긴다 |
| `OTEL_EXPORTER_OTLP_TRACES_HEADERS` | 하네스 | 없음 | Langfuse의 인증 헤더 (비밀) |
| `LEDGER_DATABASE_URL` | MCP 서버 | 필수 | `ledger_reader` 역할의 접속 주소 (비밀) |
| `AUDIT_LOG_PATH` | 게이트웨이 | 필수 | 감사 기록 파일 |

## 로깅

직접 만드는 서비스는 표준 출력에 JSON을 한 줄씩 쓴다.

```json
{"time":"2026-12-29T02:26:38.383Z","level":"info","service":"runtime","event":"run.finished","session_id":"…","run_id":"…","status":"completed"}
```

- 필수: `time`(UTC), `level`(`debug`, `info`, `warning`, `error`), `service`, `event`. 실행에 걸린 줄에는 `session_id`, `run_id`를 넣는다. `service`는 `runtime`(진입 API와 하네스) 또는 MCP 서버의 이름이다.
- 메시지 본문, 도구 입력과 결과, 헤더, 토큰, 키, 예외의 글을 넣지 않는다. 예외는 종류의 이름과 위치만 남긴다. 내용은 이벤트, 트레이스, 감사 기록에서 본다.
- 라이브러리의 로그도 같은 형식으로 모으고 `WARNING` 이상만 남긴다. HTTP 클라이언트의 디버그 로그는 헤더를 찍을 수 있어 켜지 않는다.
- MCP 서버는 도구가 불릴 때마다 아래 줄을 남긴다. 시험이 이 줄의 수를 센다.

```json
{"time":"…","level":"info","service":"expense-ledger","event":"tool.received","tool":"get_budget_status"}
```

## 식별자

| 이름 | 형식 | 만드는 곳 |
|---|---|---|
| 사용자, 에이전트 | `^[a-z0-9][a-z0-9._-]{0,63}$` | 사람 |
| `session_id`, `run_id` | UUID | 진입 API |
| `call_id` | UUID. 도구를 부를 때마다 새로 | 하네스 |
| `trace_id` | 32자리 16진수 | 하네스 (OpenTelemetry) |
