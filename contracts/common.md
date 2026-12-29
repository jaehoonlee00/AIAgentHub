# 공통 규칙

## 오류 형식

HTTP 오류는 RFC 9457(`application/problem+json`)에 `code`를 더한 형식이다. 처리하지 못한 예외와 프레임워크가 만드는 검증 오류도 같은 형식으로 바꾼다. `detail`에는 사용자가 고칠 수 있는 내용만 적는다. 예외의 글, 접속 정보, 스택은 넣지 않는다.

| code | 상태 | 뜻 |
|---|---|---|
| `invalid_request` | 400 | 본문, 경로, 헤더의 형식이 틀렸다 (FastAPI의 기본 422 대신) |
| `missing_identity` | 401 | `X-User-Id`가 없거나 형식이 틀렸다. 다른 검사보다 먼저 본다 |
| `not_found` | 404 | 그런 경로가 없다 |
| `method_not_allowed` | 405 | 그 경로에서 쓸 수 없는 메서드다 |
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
| `DATABASE_URL` | 진입 API, 하네스, 판으로 패키지의 내용을 되찾는 명령(`python -m aiagenthub_db.context_package`. `db/README.md`) | 필수 | `runtime` 역할의 접속 주소 (비밀) |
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
| `TOOL_TIMEOUT_SECONDS` | 하네스 | `60` | 도구 호출 하나의 상한. 55보다 커야 한다 (아래 "시간 제한") |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | 하네스 | 없음 | OTLP/HTTP 주소. 없으면 보내지 않고 시작할 때 경고를 남긴다 |
| `OTEL_EXPORTER_OTLP_TRACES_HEADERS` | 하네스 | 없음 | Langfuse의 인증 헤더 (비밀) |
| `OTEL_SDK_DISABLED` | 하네스 | 없음 | 넣지 않는다. `true`(대소문자 무관)면 하네스가 `config.invalid`로 시작하지 않는다. 추적이 꺼지면 `trace_id`가 0이 되고 `traceparent`가 나가지 않아 감사 기록과 이을 수 없다 |
| `LEDGER_DATABASE_URL` | MCP 서버 | 필수 | `ledger_reader` 역할의 접속 주소 (비밀) |
| `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2` | 하네스 | `false`로 명시 | 외부 전송 끄기 |
| `TEST_DELAY_TOOL`, `TEST_DELAY_SECONDS` | MCP 서버 | 없음 | 시험에서만 (`tools/README.md`) |
| `AUDIT_LOG_PATH` | 게이트웨이 | 필수 | 감사 기록 파일 |
| `SESSION_KEY` | 게이트웨이 | 필수 | MCP 세션 id를 암호화하는 키. 16진수 64자 (비밀). 게이트웨이는 이 값이 없어도 뜨므로 `infra/`가 `${SESSION_KEY:?}`로 막는다 |
| `IPV6_ENABLED` | 게이트웨이 | `false` | agentgateway가 IPv6 주소로 여는지. `entrypoint.sh`가 기본값을 정한다 |
| `DATABASE_ADMIN_URL` | `migrate` | 필수 | 관리 역할의 접속 주소 (비밀) |
| `RUNTIME_DB_PASSWORD`, `LEDGER_READER_DB_PASSWORD` | `migrate` | 필수 | 두 접속 역할의 비밀번호 (비밀). 관리 역할의 것까지 셋이 서로 달라야 한다 |

M2에서 아래가 더해진다. 각 서비스의 구현 PR이 병합되면서 생기는 변수다.

| 변수 | 쓰는 곳 | 기본값 | 내용 |
|---|---|---|---|
| `CONTEXT_PACKAGES_DIR` | 하네스, MCP 서버, 검사 서비스 | `packages/context` | 컨텍스트 패키지의 디렉터리(`contracts/context/README.md`). 컨테이너에는 읽기 전용으로 붙인다. 시작할 때 한 번 읽는다 |
| `CONTEXT_PACKAGE` | MCP 서버 | 필수 | 원장 MCP 서버가 계산에 쓰는 패키지의 id. 예: `finance-budget` |
| `CONTRACT_CHECK_GATEWAY_CONFIG` | 검사 서비스 | 필수 | 게이트웨이의 설정 파일 경로. 시작할 때 `allow` 규칙을 읽고, `tools/call`의 물음마다 컨테이너가 보는 파일이 그때와 바이트까지 같은지 본다. 다르면 답하지 않는다(`gateway/README.md`의 "판정의 순서"). 게이트웨이에 붙인 것과 같은 파일을 읽기 전용으로 붙인다 |
| `CONTRACT_LOOKUP_URL` | 검사 서비스 | 필수 | 원장 MCP 서버의 주소. 예: `http://expense-ledger:9101/mcp` |
| `CONTRACT_DECISION_LOG_PATH` | 검사 서비스 | 필수 | 판정 기록 파일. 디렉터리를 볼륨으로 붙인다 |

검사 서비스에는 DB의 접속 주소나 비밀번호, 서명 키, 모델 키를 주지 않는다. 새 비밀은 없다.

컨테이너에는 표의 "쓰는 곳"에 맞는 변수만 하나씩 넘긴다. `.env`를 `env_file`로 통째로 넘기지 않는다. 특히 `runtime`에는 `ledger_reader`와 관리 역할의 비밀번호나 접속 주소를 주지 않는다. 같은 DB에 닿으므로 그 값이 있으면 도구 경계를 거치지 않고 원장을 읽을 수 있다.

### 진입 API의 실행

`python -m aiagenthub_api`는 `127.0.0.1:8000`에서 요청을 받는다. 컨테이너 안에서는 `--host 0.0.0.0`을 붙이고, 포트를 호스트의 루프백에만 연다. 포트는 `--port`로 바꾼다. 실행 주소만 환경 변수가 아니라 명령의 인자로 받는다. 실수로 인증 없는 API를 밖에 열지 않게 기본을 루프백으로 두려는 것이다. `0.0.0.0`으로 열면 `runtime`과 네트워크를 함께 쓰는 컨테이너도 이 API에 닿는다. M1에서는 받아들인다.

시작하지 못하면 로그를 남기고 0이 아닌 코드로 끝난다. 설정이 없거나 틀리면 변수마다 `config.invalid`(`error`) 한 줄에 이름을 `variable`로 남긴다. 값은 남기지 않는다. 진입 API와 하네스가 각자 읽는 변수에 대해 남긴다. 그 밖의 이유(DB 연결 실패 등)면 진입 API가 `startup.failed`(`error`) 한 줄에 예외의 종류와 위치를 남긴다.

### MCP 서버의 실행

`python -m expense_ledger`는 `127.0.0.1:9101`에서 요청을 받는다. 컨테이너 안에서는 `--host 0.0.0.0`을 붙이고, 포트를 호스트에 열지 않는다. 포트는 `--port`로 바꾼다. MCP 서버는 신원을 확인하지 않으므로, 게이트웨이 밖에서 닿는 자리에 실수로 열지 않게 기본을 루프백으로 둔다.

실행 주소는 진입 API처럼 환경 변수가 아니라 인자로만 받는다. `0.0.0.0`으로 열면 `db-ledger`를 함께 쓰는 `postgres`와 `migrate`도 게이트웨이를 거치지 않고 닿는다. M1에서는 받아들인다. `runtime`과는 네트워크를 함께 쓰지 않는다.

시작하지 못하면 진입 API와 같은 로그를 남기고 0이 아닌 코드로 끝난다. `LEDGER_DATABASE_URL`이 없거나 접속 주소의 형식이 아니면, 또 `TEST_DELAY_TOOL`이 있는데 도구 이름이 아니거나 `TEST_DELAY_SECONDS`가 없거나 유한한 양수가 아니면 `config.invalid`다. 포트가 이미 쓰이는 것 같은 그 밖의 이유는 `startup.failed`다.

M2부터 `CONTEXT_PACKAGE`가 없거나 그 id의 패키지가 디렉터리에 없으면 `config.invalid`이고, 컨텍스트 패키지를 읽지 못하거나 패키지가 검사에 실패하면 `context.invalid`를 남기고 끝난다(`contracts/context/README.md`의 "읽는 때"). 패키지 없이 뜨는 길은 없다. `CONTEXT_PACKAGES_DIR`을 빈 글로 주면 없는 것과 같아 기본값을 쓴다(세 서비스 모두). `CONTEXT_PACKAGE`가 없으면 디렉터리를 읽기 전에 `config.invalid`로 끝난다. 그래서 디렉터리에 틀린 패키지가 있어도 그때는 `context.invalid`가 함께 남지 않고, 변수를 채운 뒤에 드러난다. 서버가 자기 패키지를 더 보는 것은 `contracts/tools/README.md`의 "컨텍스트 패키지를 쓰는 도구"에 있다.

DB에 닿지 못하는 것은 틀린 비밀번호를 포함해 시작 실패가 아니다. 서버는 뜨고, 그동안의 조회는 `isError`로 끝나며 호출마다 `tool.failed`(`error`) 한 줄에 도구 이름과 예외의 종류, 위치가 남는다. 그래서 컨테이너가 떠 있는 것만으로는 원장에 닿는지 알 수 없다.

### 검사 서비스의 실행

M2에서 더한다. `python -m aiagenthub_contract_check`의 실행 주소, 시작 실패, 로그는 `gateway/README.md`의 "검사 서비스의 실행"에 있다. 진입 API, MCP 서버와 같은 규칙을 따른다. 기본은 루프백이고, 주소는 인자로만 받고, 시작하지 못하면 `config.invalid`, `context.invalid`, `startup.failed` 가운데 하나를 남기고 0이 아닌 코드로 끝난다.

### DB 준비

`db/`는 마이그레이션, 역할 만들기, 합성 데이터 넣기를 명령 하나 `python -m aiagenthub_db`로 제공한다. 이미지는 `runtime`과 같은 파이썬 이미지를 쓴다. 여러 번 돌려도 결과가 같다. `infra/`는 이 명령을 일회성 컨테이너 `migrate`로 돌리고, 끝난 뒤에 `runtime`과 `expense-ledger`를 띄운다. 역할의 비밀번호는 `migrate`가 위 변수로 받아 정하고, `infra/`가 같은 값으로 `DATABASE_URL`과 `LEDGER_DATABASE_URL`을 만든다.

관리 역할, `runtime`, `ledger_reader`의 비밀번호는 서로 달라야 한다. 같으면 `runtime`이 다른 역할로 접속해 도구 경계를 거치지 않고 원장을 읽을 수 있다. `migrate`는 같은 값을 발견하면 DB에 접속하지 않고 `config.invalid`로 끝난다. 관리 역할의 비밀번호는 `DATABASE_ADMIN_URL`이나 `PGPASSWORD`에 있을 때만 비교하므로 `passfile` 같은 다른 방법으로 주지 않는다.

설정이 틀리면 변수마다 `config.invalid`(`error`) 한 줄을 남기고 0이 아닌 코드로 끝난다. `variable`에 이름이, `reason`에 이유가 붙는다. 값은 남기지 않는다.

| `config.invalid`의 `reason` | 뜻 |
|---|---|
| `missing` | 값이 없다 |
| `malformed` | `DATABASE_ADMIN_URL`이 접속 주소의 형식이 아니다 |
| `reused` | 역할의 비밀번호가 다른 역할의 것과 같다 |

DB 접속 실패 같은 그 밖의 이유는 `migrate.failed`(`error`) 한 줄에 예외의 종류와 위치를 남긴다. DB가 낸 오류면 `sqlstate`가, 마이그레이션 파일의 문제면 `migration`(파일 이름)과 `reason`(`failed`, `changed`, `unknown`)이 더 붙는다.

### 서명 키

`infra/`의 명령이 키 쌍을 만들어 `infra/.local/keys/`에 둔다. 이 디렉터리는 커밋하지 않는다.

| 파일 | 내용 | 붙이는 곳 |
|---|---|---|
| `tool-token.pem` | ES256 개인 키 (PKCS#8 PEM) | `runtime` |
| `jwks.json` | 공개 키. `kid`는 `TOOL_TOKEN_KEY_ID`와 같다 | `gateway`의 작업 디렉터리 |

개인 키 파일은 `runtime`의 실행 사용자만 읽게 한다. 두 파일은 디렉터리째가 아니라 하나씩 읽기 전용으로 붙인다.

종단 시험은 시험 구성에서 새로 만든 키 쌍을 쓴다. 같은 명령에 디렉터리를 `infra/.local/test-keys/`로 주어 만들고, `evals/`는 `TEST_TOOL_TOKEN_PRIVATE_KEY_FILE`로 그 경로를 받는다. `evals/`는 그 개인 키로 게이트웨이를 직접 부르는 토큰(클레임이 빠진 것, `expense-tester`의 것)을 만든다. 배포한 환경의 키로 시험하지 않는다.

## 시간 제한

도구 호출 하나에는 제한이 셋 걸린다. 안쪽이 먼저 끝나야 바깥쪽에 실패의 까닭이 제대로 남는다. 그래서 값은 안쪽부터 커진다: **도구 < 게이트웨이 < 하네스.**

| 거는 곳 | 값 | 재는 것 | 넘기면 |
|---|---|---|---|
| MCP 서버 | 15초 | 도구가 자기 일(원장 조회)을 하는 시간 | 서버가 `isError`로 돌려준다. 모델은 그 글을 받는다 |
| 게이트웨이 | 25초씩 두 구간, 합쳐 50초까지 | MCP 서버를 기다리는 시간. 응답 헤더를 받기까지 25초, 그 뒤로 결과를 받기까지 25초 | 게이트웨이가 끊는다. 하네스에는 실패한 호출(`call_failed`)이다 |
| 하네스 | `TOOL_TIMEOUT_SECONDS` (기본 60초) | 연결을 여는 것부터 결과를 받기까지 호출 전체 | 하네스가 끊는다. `call_failed`이고, 감사 기록에는 `DownstreamDisconnect`가 남는다 |

- 게이트웨이의 두 구간이 언제 바뀌는지는 MCP 서버가 응답 헤더를 보내는 때에 달렸다. 지금의 서버(파이썬 `mcp` SDK)와 하네스의 연결 방식에서는 오래 걸리는 도구가 **40초**에 끊긴다. 서버가 15초에 첫 핑과 함께 헤더를 보내고, 게이트웨이가 거기서 25초를 더 기다리기 때문이다. 15초는 SDK가 쓰는 `sse-starlette`의 기본 핑 간격이고, `uv.lock`으로만 고정돼 있다. 자세한 것은 `gateway/README.md`의 "시간 제한"에 있다.
- 도구가 15초 안에 끝나면 어느 구간에도 걸리지 않는다. 게이트웨이의 한 구간(25초)이 도구의 제한보다 10초 길다.
- "합쳐 50초까지"는 도구 호출의 요청 하나에 대한 것이다. 하네스는 호출마다 연결을 새로 열고, 그 요청(`server/discover`)에도 게이트웨이의 제한이 따로 걸린다. 연결을 여는 데 10초 넘게 걸리면 하네스가 먼저 끊을 수 있다. 지금의 원장은 이 요청에 바로 답한다.
- 게이트웨이의 값은 설정 파일에 있고 `make check`가 그 값인지 본다. 바꾸려면 이 표, 기준 설정, 두 설정, 설정 검사, 시험을 한 PR에서 함께 고친다. 한 구간은 15초(도구의 제한이자 SDK의 핑 간격)보다 길고, 두 구간의 합은 `TOOL_TIMEOUT_SECONDS`의 기본값보다 짧아야 한다. agentgateway의 기본값(헤더까지 10초)은 15초보다 짧아서, 하네스의 연결 방식에서는 10초를 넘기는 도구가 모두 끊겼다.
- `TOOL_TIMEOUT_SECONDS`를 55 이하로 두면 하네스가 게이트웨이보다 먼저 끊을 수 있다. 그러면 감사 기록에는 `DownstreamDisconnect`만 남는다. 게이트웨이의 두 구간 50초에, M2에서 그 앞에 생기는 검사의 5초를 더한 값이다(아래 "행동 계약의 검사가 걸릴 때"). 검사가 들어가기 전에는 50이 하한이지만, 값을 두 번 바꾸지 않으려고 지금부터 55로 적는다. **하네스는 이 순서를 검사하지 않는다.** M2에서도 검사를 넣지 않는다. 하한은 이 글과 기본값 60으로만 지킨다.
- 새 MCP 서버도 도구의 일을 15초 안에 끝내거나 그 안에 `isError`로 돌려준다. 진행 알림을 보내 시간을 늘리는 것은 허용하지 않는다. 알림 같은 MCP 메시지가 오면 게이트웨이의 둘째 구간이 다시 시작되므로, 그런 서버는 게이트웨이가 아니라 하네스가 끊게 되어 이 순서가 깨진다.
- 게이트웨이나 하네스가 끊은 호출은 실패로 전해져도 도구가 실행됐을 수 있다. 조회뿐인 M1에서는 받아들인다. 쓰기 도구를 열기 전에 이런 호출이 반영됐는지 아는 방법을 정한다.
- 호출 하나가 게이트웨이와 MCP 서버의 연결을 잡는 시간이 10초에서 40초(길게는 50초)로 늘었다. 감사 기록은 호출이 끝난 뒤에 쓰이므로(ADR-T004-02), 실행 중인데 기록이 아직 없는 동안도 그만큼 길다.
- `TEST_DELAY_SECONDS`의 지연은 MCP 서버의 15초 밖에서 돈다. 40초를 넘기면 게이트웨이가 끊는다.

### 행동 계약의 검사가 걸릴 때

M2에서 게이트웨이가 도구 호출을 MCP 서버로 넘기기 전에 검사 서비스에 묻는다(`gateway/README.md`의 "행동 계약의 검사"). 위의 셋 앞에 구간이 하나 더 생긴다. 여기서도 안쪽이 먼저 끝난다: **값 묻기 < 검사 서비스 < 게이트웨이의 기다림.**

| 거는 곳 | 값 | 재는 것 | 넘기면 |
|---|---|---|---|
| 검사 서비스 | 4초 | 원장 MCP 서버에 값을 묻고 답을 받기까지 | `lookup_timeout`. 검사하지 못한 것으로 답한다 |
| 검사 서비스 | 5초 | 판정 하나 전체 | 위와 같다 |
| 게이트웨이 | 10초 | 검사 서비스의 답을 기다리는 시간 | 게이트웨이가 그 호출을 넘기지 않는다(`guardrail check failed`) |

- 게이트웨이의 10초는 agentgateway 1.8.1의 기본값이고 설정에 적지 않았다. 40초 동안 답하지 않는 검사 서비스를 붙여 10초에 끊기는 것을 확인했다. agentgateway를 올리면 다시 확인한다.
- 이 구간은 MCP 서버를 기다리는 두 구간(25초씩)보다 앞에 따로 있다. 통과한 호출은 길게는 5초 + 50초가 걸린다. 그래서 `TOOL_TIMEOUT_SECONDS`는 55보다 커야 하네스가 게이트웨이보다 먼저 끊지 않는다(위 "시간 제한"의 하한이 이 값이다). 기본값 60은 그대로 둔다.
- 값을 묻는 조회(`query_budget_metric`)에도 도구의 15초가 걸리지만 검사 서비스가 4초에 먼저 그만둔다. 그 조회가 원장에서 계속 돌 수 있다. 읽기뿐이라 받아들인다.
- 검사가 막은 호출은 MCP 서버에 닿지 않았으므로 "실행됐을 수 있다"에 들지 않는다.

## 로깅

직접 만드는 서비스는 표준 출력에 JSON을 한 줄씩 쓴다.

```json
{"time":"2026-12-29T02:26:38.383Z","level":"info","service":"runtime","event":"run.finished","session_id":"…","run_id":"…","status":"completed"}
```

- 필수: `time`(UTC), `level`(`debug`, `info`, `warning`, `error`), `service`, `event`. 실행에 걸린 줄에는 `session_id`, `run_id`를 넣는다. `service`는 `runtime`(진입 API와 하네스), `migrate`(DB 준비), `contract-check`(M2의 검사 서비스), 또는 MCP 서버의 이름이다.
- 메시지 본문, 도구 입력과 결과, 헤더, 토큰, 키, 예외의 글을 넣지 않는다. 예외는 종류의 이름과 위치만 남긴다. 내용은 이벤트, 트레이스, 감사 기록에서 본다.
- 라이브러리의 로그도 같은 형식으로 모으고 `WARNING` 이상만 남긴다. HTTP 클라이언트의 디버그 로그는 헤더를 찍을 수 있어 켜지 않는다.
- `runtime`의 표준 출력은 진입 API가 맡는다.
  - 진입 API가 `open_harness`를 열기 전에 파이썬 표준 `logging`의 뿌리에 JSON 처리기를 달고, `aiagenthub_api`와 `aiagenthub_harness` 로거를 `INFO`로, 나머지를 `WARNING`으로 둔다. 하네스는 처리기와 수준을 건드리지 않고 표준 출력에 직접 쓰지 않는다.
  - 하네스는 `aiagenthub_harness`로 시작하는 로거에 `logger.warning("model.failed", extra={"session_id": …, "run_id": …, "status_code": 401})`처럼 남긴다. 메시지가 `event`가 되고 `extra`가 그 줄의 필드가 된다. 메시지에 값을 끼워 넣지 않는다.
  - `extra`에 `time`, `level`, `service`, `event`와 `LogRecord`의 기본 속성 이름(`name`, `message`, `args`, `module` 등)을 쓰지 않는다. 기본 속성 이름을 쓰면 파이썬이 `KeyError`를 낸다.
  - 처리기는 모든 로거에서 예외의 글과 스택을 버리고 `error_type`(종류)과 `error_at`(위치)만 남긴다. 위의 두 로거 밖에서 온 줄은 글도 버린다. `event`는 `library.log`이고 `logger`(로거 이름)와 `at`(위치)이 붙는다.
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
