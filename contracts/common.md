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
| `LEDGER_DATABASE_URL` | MCP 서버 | `env`에서 필수 | `ledger_reader` 역할의 접속 주소 (비밀) |
| `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2` | 하네스 | `false`로 명시 | 외부 전송 끄기 |
| `TEST_DELAY_TOOL`, `TEST_DELAY_SECONDS` | MCP 서버 | 없음 | 시험에서만 (`tools/README.md`) |
| `AUDIT_LOG_PATH` | 게이트웨이 | 필수 | 감사 기록 파일 |
| `SESSION_KEY` | 게이트웨이 | 필수 | MCP 세션 id를 암호화하는 키. 16진수 64자 (비밀). 게이트웨이는 이 값이 없어도 뜨므로 `infra/`가 `${SESSION_KEY:?}`로 막는다 |
| `IPV6_ENABLED` | 게이트웨이 | `false` | agentgateway가 IPv6 주소로 여는지. `entrypoint.sh`가 기본값을 정한다 |
| `DATABASE_ADMIN_URL` | `migrate` | 필수 | 관리 역할의 접속 주소 (비밀) |
| `RUNTIME_DB_PASSWORD`, `LEDGER_READER_DB_PASSWORD` | `migrate` | 필수 | 두 접속 역할의 비밀번호 (비밀). 관리 역할의 것, M3의 두 역할의 것까지 다섯이 서로 달라야 한다 |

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

시작하지 못하면 진입 API와 같은 로그를 남기고 0이 아닌 코드로 끝난다. `env`에서 `LEDGER_DATABASE_URL`이 없거나 접속 주소의 형식이 아니면, 또 `TEST_DELAY_TOOL`이 있는데 도구 이름이 아니거나 `TEST_DELAY_SECONDS`가 없거나 유한한 양수가 아니면 `config.invalid`다. 포트가 이미 쓰이는 것 같은 그 밖의 이유는 `startup.failed`다.

M2부터 `CONTEXT_PACKAGE`가 없거나 그 id의 패키지가 디렉터리에 없으면 `config.invalid`이고, 컨텍스트 패키지를 읽지 못하거나 패키지가 검사에 실패하면 `context.invalid`를 남기고 끝난다(`contracts/context/README.md`의 "읽는 때"). 패키지 없이 뜨는 길은 없다. `CONTEXT_PACKAGES_DIR`을 빈 글로 주면 없는 것과 같아 기본값을 쓴다(패키지를 읽는 네 서비스, 곧 하네스, 원장 MCP 서버, 검사 서비스, 실행 서비스 모두). `CONTEXT_PACKAGE`가 없으면 디렉터리를 읽기 전에 `config.invalid`로 끝난다. 그래서 디렉터리에 틀린 패키지가 있어도 그때는 `context.invalid`가 함께 남지 않고, 변수를 채운 뒤에 드러난다. 서버가 자기 패키지를 더 보는 것은 `contracts/tools/README.md`의 "컨텍스트 패키지를 쓰는 도구"에 있다.

DB에 닿지 못하는 것은 틀린 비밀번호를 포함해 시작 실패가 아니다. 서버는 뜨고, 그동안의 조회는 `isError`로 끝나며 호출마다 `tool.failed`(`error`) 한 줄에 도구 이름과 예외의 종류, 위치가 남는다. 그래서 컨테이너가 떠 있는 것만으로는 원장에 닿는지 알 수 없다.

### 검사 서비스의 실행

M2에서 더한다. `python -m aiagenthub_contract_check`의 실행 주소, 시작 실패, 로그는 `gateway/README.md`의 "검사 서비스의 실행"에 있다. 진입 API, MCP 서버와 같은 규칙을 따른다. 기본은 루프백이고, 주소는 인자로만 받고, 시작하지 못하면 `config.invalid`, `context.invalid`, `startup.failed` 가운데 하나를 남기고 0이 아닌 코드로 끝난다.

### DB 준비

`db/`는 마이그레이션, 역할 만들기, 합성 데이터 넣기를 명령 하나 `python -m aiagenthub_db`로 제공한다. 이미지는 `runtime`과 같은 파이썬 이미지를 쓴다. 여러 번 돌려도 결과가 같다. `infra/`는 이 명령을 일회성 컨테이너 `migrate`로 돌리고, 끝난 뒤에 `runtime`, `expense-ledger`, `expense-ledger-writer`를 띄운다. 역할의 비밀번호는 `migrate`가 위 변수로 받아 정하고, `infra/`가 같은 값으로 `DATABASE_URL`과 `LEDGER_DATABASE_URL`을 만든다.

관리 역할, `runtime`, `ledger_reader`, `ledger_intake`, `ledger_writer`의 비밀번호는 서로 달라야 한다. 같으면 한 역할의 접속을 쥔 쪽이 다른 역할로 접속한다. `runtime`은 도구 경계를 거치지 않고 원장을 읽고, 접수 도구는 승인과 실행을 적을 수 있게 된다. `migrate`는 같은 값을 발견하면 DB에 접속하지 않고 `config.invalid`로 끝난다. 관리 역할의 비밀번호는 `DATABASE_ADMIN_URL`이나 `PGPASSWORD`에 있을 때만 비교하므로 `passfile` 같은 다른 방법으로 주지 않는다.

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
- 게이트웨이나 하네스가 끊은 호출은 실패로 전해져도 도구가 실행됐을 수 있다. 조회뿐인 M1에서는 받아들인다. 쓰기 도구를 열기 전에 이런 호출이 반영됐는지 아는 방법을 정한다. M3에서 정했다(아래 "M3에서 더하는 것"의 "시간 제한").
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

## M3에서 더하는 것

통제 계층(T-083)이 더하는 설정, 오류 코드, 시간 제한, 식별자다. 각 서비스의 구현 PR이 병합되면서 생긴다. 설계는 `docs/architecture/m3.md`에 있다.

### 설정
구성과 `.env.example`을 보는 시험(`infra/tests/test_compose.py`, `scripts/tests/test_env_example.py`)은 머리의 첫 두 칸이 `변수`와 `쓰는 곳`인 표 넷(M1, M2, M3, M4)을 읽는다. 그 머리의 글을 이 파일의 다른 곳에 그대로 적으면 표로 센다. 아래 표의 변수는 모두 구성에 들어 있다(T-095, T-115, T-108). 운영 콘솔의 변수는 아래 "M4에서 더하는 것"의 표에 있다.

| 변수 | 쓰는 곳 | 기본값 | 내용 |
|---|---|---|---|
| `AGENT_MAX_TOOL_CALLS_PER_RESPONSE` | 하네스 | `10` | 모델의 응답 하나에 든 도구 호출의 상한. 넘으면 그 응답의 호출을 하나도 보내지 않는다. 1 이상 50 이하 |
| `AGENT_HUMAN_TEXT_TOOLS` | 하네스 | `get_transfer_requests` | 사람이 쓴 글을 결과에 싣는 도구의 이름. 쉼표로 나눈다. 이 도구의 결과를 모델에게 준 실행에서는 쓰기 도구를 부르지 않는다(`contracts/harness/README.md`). 빈 값을 주면 `config.invalid`로 뜨지 않는다. **적은 값은 기본값에 더해지지 않고 기본값을 갈음한다.** `get_transfer_requests`를 뺀 값을 주면 그 도구에 대해서는 규칙이 조용히 꺼진다. 다른 도구를 더할 때는 `get_transfer_requests`를 함께 적는다. 구성 시험은 빈 글로 넘기는 것만 막는다 |
| `TOOL_TOKEN_JWKS_FILE` | 원장 MCP 서버 | 필수 | 도구 토큰의 공개 키(`jwks.json`). 게이트웨이가 읽는 것과 같은 파일을 읽기 전용으로 붙인다 |
| `LEDGER_INTAKE_DATABASE_URL` | 원장 MCP 서버 | `env`에서 필수 | `ledger_intake` 역할의 접속 주소 (비밀). 접수 도구만 쓴다 |
| `LEDGER_WRITER_DATABASE_URL` | 실행 서비스 | `env`에서 필수 | `ledger_writer` 역할의 접속 주소 (비밀). **이 변수를 받는 프로세스는 실행 서비스 하나다.** 읽기도 이 역할로 한다. 실행 서비스에는 다른 DB 접속 주소를 주지 않는다 |
| `CONTEXT_PACKAGES_DIR`, `CONTEXT_PACKAGE` | 실행 서비스 | 원장 MCP 서버와 같다 | 실행할 때 다시 보는 기준 지표의 식을 읽는다. 원장 MCP 서버와 같은 패키지를 붙인다 |
| `LEDGER_INTAKE_DB_PASSWORD`, `LEDGER_WRITER_DB_PASSWORD` | `migrate` | 필수 | 두 접속 역할의 비밀번호 (비밀). 다섯 역할의 것이 서로 달라야 한다 |
| `POLICY_URL` | 검사 서비스, 승인 창구 | 필수 | OPA의 주소. 예: `http://opa:8181` |
| `CONTROLS_FILE` | 검사 서비스 | 필수 | 통제 선언(`packages/policy/controls.yaml`). 읽기 전용으로 붙인다. 시작할 때 한 번 읽는다 |
| `APPROVAL_LOG_PATH` | 승인 창구 | 필수 | 승인 창구의 기록 파일. 디렉터리를 볼륨으로 붙인다 |
| `LEDGER_WRITER_URL` | 승인 창구 | 필수 | 실행 서비스의 주소. 예: `http://expense-ledger-writer:9104` |
| `IDENTITY_MODE` | 진입 API, 승인 창구 | **없다. 필수** | `header`(단계 1의 `X-User-Id`)나 `oidc`(로그인 토큰). 없거나 다른 값이면 `config.invalid`로 뜨지 않는다 |
| `LEDGER_CREDENTIALS_SOURCE` | 원장 MCP 서버, 실행 서비스 | **없다. 필수** | `env`(단계 1의 접속 주소)나 `vault`(금고). 없거나 다른 값이면 `config.invalid`로 뜨지 않는다 |
| `OIDC_ISSUER` | 진입 API, 승인 창구 | `oidc`에서 필수 | 로그인 토큰의 `iss`와 글자까지 견줄 값. 끝이 `/`이면 `config.invalid`다 |
| `OIDC_JWKS_URL` | 진입 API, 승인 창구 | `oidc`에서 필수 | 로그인 토큰의 공개 키를 읽는 주소 |
| `VAULT_ADDR` | 원장 MCP 서버, 실행 서비스 | `vault`에서 필수 | 금고의 주소. 끝에 `/`를 붙이지 않는다 |
| `VAULT_TOKEN_FILE` | 원장 MCP 서버, 실행 서비스 | `vault`에서 필수 | 그 서비스의 금고 토큰이 든 파일 (비밀). 서비스마다 다른 파일을 읽기 전용으로 붙인다 |
| `LEDGER_DATABASE_TARGET` | 원장 MCP 서버, 실행 서비스 | `vault`에서 필수 | 사용자와 비밀번호가 없는 접속 주소. 둘 수 있는 인자가 정해져 있다(`vault/README.md`의 "설정") |
| `LEDGER_ROTATOR_DB_PASSWORD` | `migrate` | 없음 | 금고가 DB에 붙는 역할 `ledger_rotator`의 처음 비밀번호 (비밀). **있을 때만 그 역할을 만든다. 없으면 앞서 만들어져 남은 역할을 닫는다**(로그인, `CREATEROLE`, 비밀번호, 소속을 거둔다). 돌 때마다 이 값으로 다시 정한다. 다른 다섯 역할의 것과 달라야 한다. 단계 1의 구성에는 주지 않는다 |
| `TEST_WRITER_PAUSE`, `TEST_WRITER_PAUSE_SECONDS` | 실행 서비스 | 없음 | 시험에서만. 종단 시험의 구성에만 넘긴다(`approvals/README.md`의 "실행 서비스"). 빈 글이면 꺼진 것이다 |

- 승인 창구에는 DB의 접속 주소나 비밀번호, 서명 키, 모델 키를 주지 않는다. 검사 서비스도 그대로 주지 않는다. OPA에는 환경 변수로 주는 값이 없다.
- `runtime`에는 위의 어느 변수도 주지 않는다(`AGENT_MAX_TOOL_CALLS_PER_RESPONSE`, `AGENT_HUMAN_TEXT_TOOLS`, `IDENTITY_MODE`와, `oidc`일 때의 `OIDC_ISSUER`, `OIDC_JWKS_URL`만 예외다). 특히 `POLICY_URL`, `LEDGER_WRITER_URL`을 주지 않고, 그 서비스들이 붙은 네트워크에 `runtime`을 붙이지 않는다.
- 원장 MCP 서버는 `TOOL_TOKEN_JWKS_FILE`이 없거나, `env`에서 `LEDGER_INTAKE_DATABASE_URL`이 없으면 `config.invalid`로 뜨지 않는다. 접수 도구만 못 쓰는 채로 뜨지 않는다.
- 단계 2에서 `LEDGER_CREDENTIALS_SOURCE`가 `vault`이면 원장의 세 접속 주소를 환경 변수로 주지 않고 금고에서 읽는다. 아래 "단계 2에서 더하는 것"과 `contracts/vault/README.md`에 있다.

### 프로세스와 네트워크

| 프로세스 | 실행 | 포트 | 붙는 네트워크 | 호스트에 여는 포트 |
|---|---|---|---|---|
| OPA | `opa run --server`(`contracts/policy/README.md`) | 8181 | `policy`, `policy-approval` | 없다 |
| 승인 창구 | `python -m aiagenthub_approvals` | 8010 | `policy-approval`, `approval`, `approvals-port` | 루프백의 8010 |
| 실행 서비스 | `python -m expense_ledger.writer` | 9104 | `approval`, `ledger-write` | 없다 |
| 검사 서비스 | 그대로 | 9103 | 그대로에 `policy`를 더한다 | 없다 |

- `policy`, `policy-approval`, `approval`, `ledger-write`는 새 네트워크이고 넷 다 `internal`이다. `runtime`과 게이트웨이는 어느 쪽에도 붙지 않는다. 그래서 에이전트의 프로세스에서 OPA, 승인 창구, 실행 서비스로 가는 길이 없다.
- OPA로 가는 길은 묻는 쪽마다 따로다(ADR-T095-01). `policy`에는 OPA와 검사 서비스만, `policy-approval`에는 OPA와 승인 창구만 붙는다. 하나로 두면 검사 서비스에서 승인 창구에 닿아, 단계 1에서는 요청에 적은 이름(`X-User-Id`)만으로 승인을 지어낼 수 있다.
- `approvals-port`는 승인 창구의 포트를 호스트의 루프백에 열려고 둔다. `internal` 네트워크에만 붙은 컨테이너는 포트를 열 수 없다. 승인 창구만 붙고, 주소 변환을 꺼서 바깥과 연결을 맺지 못하게 한다(`postgres-port`와 같다).
- `ledger-write`에는 실행 서비스와 `postgres`만 붙는다. 실행 서비스를 `db-ledger`에 붙이지 않는다. 거기에는 모델의 호출을 받는 원장 MCP 서버가 있고, 실행 서비스의 API에는 인증이 없다. 붙이면 원장 MCP 서버를 장악한 쪽이 신청을 넣고(`ledger_intake`) 승인까지 부를 수 있다. 구성 시험이 원장 MCP 서버의 컨테이너에서 실행 서비스의 이름이 풀리지 않는 것을 본다.
- 승인 창구와 실행 서비스의 실행 주소는 진입 API처럼 인자(`--host`, `--port`)로만 받는다. 시작 실패의 로그는 진입 API와 같다. `service`는 `approvals`와 `expense-ledger-writer`다.
- 승인 창구는 시작할 때 기록 파일을 이어 쓰게 열 수 없으면 `APPROVAL_LOG_PATH`의 `config.invalid`로 뜨지 않는다. OPA나 실행 서비스에 닿지 못하는 것은 시작 실패가 아니다. 그동안의 요청은 503이다.
- 실행 서비스는 DB에 닿지 못해도 뜬다(원장 MCP 서버와 같다). 패키지를 읽지 못하면 뜨지 않는다. 패키지의 전용 신청 도구(`request_budget_transfer`)의 계약에 기준 지표의 조항(`metric_at_least`)이 정확히 하나 있어야 하고, 없거나 여럿이면 `context.invalid`로 뜨지 않는다. 실행할 때 잔액을 다시 보지 않고 실행하는 길을 두지 않으려는 것이다(T-093).

### 오류 코드

승인 창구(`contracts/approvals/openapi.yaml`)가 "오류 형식"의 표에 더해 쓰는 코드다.

| code | 상태 | 뜻 |
|---|---|---|
| `not_permitted` | 403 | 정책이 거부했다. `reason`에 정책의 사유가 있다 |
| `request_not_found` | 404 | 그런 신청이 없다 |
| `already_decided` | 409 | 이미 반대로 끝난 신청이다(거절된 것의 승인, 승인된 것의 거절) |
| `policy_unavailable` | 503 | 정책의 판정을 받지 못했다. 아무것도 바뀌지 않았다 |
| `record_failed` | 503 | 승인 창구의 기록을 쓰지 못했다. 아무것도 바뀌지 않았다 |
| `ledger_unavailable` | 503 | 실행 서비스나 DB에 닿지 못했다. 아무것도 바뀌지 않았다. **승인을 적은 뒤에 실행을 마치지 못한 것은 이 코드가 아니다.** 그때는 200이고 `status`가 `approved`다(아래 "시간 제한"). **실행 서비스가 신청을 다시 읽지 못하거나, 다시 읽고도 커밋의 성패를 모르는 것도 이 코드가 아니다.** 그때 실행 서비스는 500 `internal_error`로 답하고, 승인 창구는 그것을 `execution_unknown`으로 전한다 |
| `execution_unknown` | 503 | 실행 서비스의 답을 받지 못했다. **반영됐을 수 있다.** 신청을 다시 읽으면 안다. 같은 승인을 다시 보내도 한 번만 실행된다 |
| `invalid_token` | 401 | 단계 2(`IDENTITY_MODE=oidc`). 로그인 토큰이 없거나 검증에 실패했다. 진입 API도 같은 코드를 쓴다(아래 "단계 2에서 더하는 것") |

### 시간 제한

전용 신청의 호출은 "행동 계약의 검사가 걸릴 때"의 구간 안에서 정책을 한 번 더 묻는다. 안쪽이 먼저 끝난다.

| 거는 곳 | 값 | 재는 것 | 넘기면 |
|---|---|---|---|
| 검사 서비스 | 1초 | OPA에 묻고 답을 받기까지 | `policy_timeout`. 판정을 받지 못한 것으로 거부한다 |
| 검사 서비스 | 5초 (그대로) | 판정 하나 전체. 정책 1초와 값 묻기 4초를 합친 것이다 | `lookup_timeout` |
| 원장 MCP 서버 | 15초 (그대로) | 접수 도구가 값을 읽고 줄을 넣기까지 | `isError` |

승인의 길에는 게이트웨이가 없다. 여기서도 안쪽이 먼저 끝난다: **DB의 문장 < 실행 서비스를 기다림 < 승인 창구를 부른 쪽.**

| 거는 곳 | 값 | 재는 것 | 넘기면 |
|---|---|---|---|
| 승인 창구 | 1초 | OPA에 묻고 답을 받기까지 | 503 `policy_unavailable` |
| 승인 창구 | 3초 | 실행 서비스에서 신청을 읽는 시간(하나, 목록). 결정 앞의 읽기도 같다 | 503 `ledger_unavailable` |
| 실행 서비스 | 5초 | 보내는 칸의 잠금을 기다리는 시간(`lock_timeout`) | 실행하는 트랜잭션을 되돌린다. 승인은 이미 적혔으므로 **200으로 지금의 신청(`approved`, `applied: false`)을 돌려준다.** 다음 재실행이 마친다. 승인을 적는 트랜잭션에서 걸렸으면 503 `ledger_unavailable`이고 신청은 그대로다 |
| 실행 서비스 | 10초 | 문장 하나(`statement_timeout`). 트랜잭션 전체가 아니다. 문장이 여럿이라 한 요청이 승인 창구의 15초를 넘길 수 있고, 그때 승인 창구는 `execution_unknown`으로 답한다 | 위와 같다 |
| 승인 창구 | 15초 | 실행 서비스의 답을 기다리는 시간 | 503 `execution_unknown` |
| 승인 창구를 부르는 쪽(시험, 명령) | 25초 이상 | 요청 전체 | 부른 쪽이 끊는다. 승인 창구는 하던 일을 마친다 |

- "쓰기 도구를 열기 전에 이런 호출이 반영됐는지 아는 방법을 정한다"(위 "시간 제한")의 답은 이렇다. 접수는 같은 단계의 재호출이 같은 신청 번호를 돌려주고, 상태 도구가 신청의 유무를 보여 준다. 실행은 신청 줄의 `applied`가 원장의 실제다.
- 전용 신청의 호출은 조회보다 길다. 검사에 길게 5초, 도구에 길게 15초다. 게이트웨이와 하네스의 값은 바꾸지 않는다.

### 식별자

| 이름 | 형식 | 만드는 곳 |
|---|---|---|
| `step_id` | UUID | LangGraph(도구 단계의 id). 하네스가 `X-Tool-Step-Id`로 보낸다 |
| `request_id` | `^TRQ-[0-9A-HJKMNP-TV-Z]{8}$` | 원장 MCP 서버의 접수 도구 |
| `decision_id` | UUID | 승인 창구. 승인이나 거절의 요청마다 새로 |
| 역할 | `^[a-z][a-z0-9_]{0,39}$` | 정책의 자료(단계 2의 `oidc` 방식에서는 Keycloak) |

### 로깅

- `service`에 `approvals`, `expense-ledger-writer`가 더해진다. OPA의 로그는 OPA의 형식(JSON) 그대로 둔다.
- 승인 창구와 실행 서비스의 로그에 거절 사유의 글, 금액, 부서의 이름, 로그인 토큰을 넣지 않는다. 신청 번호, 사용자, `decision_id`, 결과의 이름은 넣는다.

## 단계 2에서 더하는 것

M3 단계 2(로그인과 금고, T-104)가 더하는 설정, 프로세스, 오류 코드, 시간 제한이다. `infra/compose.stage2.yaml`이 이대로 띄운다(T-108). 자세한 약속은 `contracts/identity/README.md`와 `contracts/vault/README.md`에 있고 여기는 한곳에서 보는 요약이다. 둘이 다르면 그쪽이 맞다.

### 설정

단계 2의 변수 여섯(`OIDC_ISSUER`, `OIDC_JWKS_URL`, `VAULT_ADDR`, `VAULT_TOKEN_FILE`, `LEDGER_DATABASE_TARGET`, `LEDGER_ROTATOR_DB_PASSWORD`)은 구성(`infra/compose.stage2.yaml`)에 들어가면서 위 "M3에서 더하는 것"의 "설정" 표로 옮겼다(T-108). 단계 1의 구성(`infra/compose.yaml`)에는 주지 않는다.

- **`oidc`인 구성의 OPA에는 `identity_source: token`의 자료를 붙인다.** 변수는 아니지만 같은 스위치다. 어긋나면 전용 신청은 검사 서비스에서, 승인과 거절, 신청의 조회와 목록은 승인 창구에서 판정을 받지 못한 것으로 거부된다(`contracts/policy/README.md`의 "자료의 방식을 확인하기"). 조회 도구는 정책을 묻지 않아 그대로 된다. 서비스는 어긋난 채로도 뜨므로, 띄우기 전에 알려 주는 것은 단계 2의 구성 시험이다.
- **방식을 고르는 두 변수에는 기본값이 없다.** 단계 1의 방식(`header`, `env`)은 약한 쪽이다. 변수가 빠졌을 때 약한 쪽으로 뜨는 일을 막는다.
- 두 변수(`IDENTITY_MODE`, `LEDGER_CREDENTIALS_SOURCE`)는 위 "M3에서 더하는 것"의 "설정" 표에 있다. 단계 1의 구성에는 `header`와 `env`로, 단계 2의 구성에는 `oidc`와 `vault`로 적혀 있다.
- `vault`에서는 `LEDGER_DATABASE_URL`, `LEDGER_INTAKE_DATABASE_URL`, `LEDGER_WRITER_DATABASE_URL`과 이름이 `PG`로 시작하는 변수를 원장의 두 서비스에 주지 않는다. 있으면 뜨지 않는다.
- `migrate`는 단계 2에서도 돌 때마다 접속 역할의 비밀번호를 변수의 값으로 정한다(위 "DB 준비"). 금고가 바꾼 값이 그때 처음 값으로 돌아가므로, **단계 2의 띄우는 명령은 `migrate`가 돈 뒤마다 금고의 준비를 다시 한다**(연결 설정, `rotate-root`, 세 역할의 교체. `contracts/vault/README.md`의 "다시 띄울 때"). 준비가 끝나면 변수의 값은 DB가 받지 않는 처음 값이다.
- `runtime`에는 `VAULT_ADDR`, `VAULT_TOKEN_FILE`을, 원장의 두 서비스에는 `OIDC_*`를 주지 않는다. 검사 서비스, 게이트웨이, OPA에는 위의 어느 것도 주지 않는다. 검사 서비스에는 신원의 방식을 알리는 설정이 없다. 도구 토큰에 실려 온 것만 본다(`contracts/gateway/README.md`의 "역할과 부서를 싣는 길").

### 프로세스와 네트워크

| 프로세스 | 이미지 | 포트 | 붙는 네트워크 | 호스트에 여는 포트 |
|---|---|---|---|---|
| Keycloak(`keycloak`) | 공식 이미지 26.8.4 그대로(ADR-0016) | 8080 | `identity-api`, `identity-approval`, `identity-port` | 루프백의 한 포트. 사람이 로그인한다 |
| OpenBao(`openbao`) | 공식 이미지 2.7.4 그대로(ADR-0016) | 8200 | `vault-ledger`, `vault-writer`, `vault-db` | 없다 |
| 진입 API(`runtime`) | 그대로 | 그대로 | 그대로에 `identity-api`를 더한다 | 그대로 |
| 승인 창구 | 그대로 | 그대로 | 그대로에 `identity-approval`을 더한다 | 그대로 |
| 원장 MCP 서버 | 그대로 | 그대로 | 그대로에 `vault-ledger`를 더한다 | 그대로 |
| 실행 서비스 | 그대로 | 그대로 | 그대로에 `vault-writer`를 더한다 | 그대로 |
| `postgres` | 그대로 | 그대로 | 그대로에 `vault-db`를 더한다 | 그대로 |

- 네트워크의 이름은 이 표가 정한다. `identity-port`를 뺀 다섯은 `internal`이다. `identity-port`는 `approvals-port`처럼 포트를 호스트의 루프백에 열려고만 두고, Keycloak만 붙으며 바깥과 연결을 맺지 못하게 한다.
- **Keycloak으로 가는 길은 묻는 쪽마다 따로다.** `identity-api`에는 Keycloak과 `runtime`만, `identity-approval`에는 Keycloak과 승인 창구만 붙는다. 하나로 두면 `runtime`이 승인 창구에 닿는다. 로그인 토큰의 대상이 달라 승인은 못 하지만, 에이전트의 프로세스에서 승인 창구로 가는 길을 두지 않는 단계 1의 규칙을 지킨다.
- **금고로 가는 길도 묻는 쪽마다 따로다.** `vault-ledger`에는 금고와 원장 MCP 서버만, `vault-writer`에는 금고와 실행 서비스만, `vault-db`에는 금고와 `postgres`만 붙는다. 하나로 두면 원장 MCP 서버가 실행 서비스에 닿는다(위 "프로세스와 네트워크"의 `ledger-write`와 같은 까닭이다).
- `runtime`, 게이트웨이, 검사 서비스, 승인 창구, OPA는 금고가 붙은 네트워크에 붙지 않는다. 구성 시험이 `runtime`의 컨테이너에서 금고의 이름이 풀리지 않는 것을 본다.
- `runtime`은 Keycloak의 공개 키 주소만 읽는다. 그래도 같은 네트워크라 Keycloak의 다른 API(토큰 발급, 관리 API)에 닿는다. 받아들인다(`docs/architecture/m3.md` 6절).
- Keycloak의 `--hostname`은 사람이 로그인하는 주소로 고정한다. 그래야 `iss`가 부른 이름에 따라 달라지지 않는다.
- 두 서비스 모두 개발 모드로 띄운다(Keycloak `start-dev`, OpenBao `-dev`). 운영 모드(TLS, 봉인, 영속 저장)는 범위 밖이다. 금고의 감사 기록은 설정 파일로 켠다(`contracts/vault/README.md`).
- Keycloak이나 금고에 닿지 못하는 것은 어느 서비스에서도 시작 실패가 아니다.

### 오류 코드

| code | 상태 | 쓰는 곳 | 뜻 |
|---|---|---|---|
| `invalid_token` | 401 | 진입 API, 승인 창구 | `oidc`에서 로그인 토큰이 없거나 검증에 실패했다. 어느 것이 틀렸는지는 답에 없다 |
| `identity_unavailable` | 503 | 진입 API, 승인 창구 | 공개 키를 읽지 못해 토큰을 확인하지 못했다. 아무것도 바뀌지 않았다 |
| `not_session_owner` | 403 | 진입 API | 세션을 볼 수는 있지만 소유자만 할 수 있는 일이다(운영자의 후속 질문) |
| `credentials_unavailable` | 503 | 실행 서비스, 승인 창구 | 금고에서 DB의 자격증명을 받지 못했다. 아무것도 바뀌지 않았다. `ledger_unavailable`과 같은 보장이다 |

- `oidc`에서는 `missing_identity`를 쓰지 않는다. 그 코드는 `header` 방식의 것이다.
- 원장 MCP 서버의 도구는 금고에서 받지 못한 것을 모델에게 `isError`로만 알리고 사유는 로그(`tool.failed`의 `reason: credentials_unavailable`)에 남긴다.

### 시간 제한

| 거는 곳 | 값 | 재는 것 | 넘기면 |
|---|---|---|---|
| 진입 API, 승인 창구 | 3초 | Keycloak에서 공개 키를 읽는 시간. 모르는 `kid` 때문에 다시 읽는 것은 60초에 한 번(처음 담은 읽기는 세지 않는다), 담아 둔 키가 없을 때의 읽기는 5초에 한 번까지다 | 담아 둔 키가 없으면 503 `identity_unavailable`, 있으면 그 키로 본다 |
| 원장 MCP 서버, 실행 서비스 | 2초 | 금고에서 값 하나를 읽는 시간. 요청 하나에 역할마다 많아야 두 번 | `credentials.unavailable`의 `vault_unreachable` |
| 원장 MCP 서버, 실행 서비스 | 300초 | DB 접속 하나를 쓰는 길이 | 접속을 닫고 새로 맺는다 |
| Keycloak | 300초보다 몇 초 짧게 (저장소는 290초) | 로그인 토큰의 수명. Keycloak이 낸 토큰은 설정보다 1초 길 수 있다. 받는 쪽은 `exp - iat`가 300 이하이고 `iat`가 60초 넘게 앞서지 않는지 본다 | 다시 로그인한다 |
| OpenBao | 24시간 이하 | 세 접속 역할의 교체 주기(`rotation_period`) | 금고가 비밀번호를 바꾼다 |

- 금고 읽기는 역할 하나에 두 번(4초), 두 역할을 쓰는 접수 도구에서 네 번(8초)까지이고 접수 도구의 15초 안이다. 승인 창구가 신청을 읽는 3초와 검사 서비스가 값을 묻는 4초보다는 길 수 있다. 그때 승인 창구는 지금처럼 `ledger_unavailable`로, 검사 서비스는 `lookup_timeout`으로 답한다. 금고가 답 없이 멈춘 때에만 그렇고(연결이 거절되면 바로 끝난다), 원인은 원장의 두 서비스의 로그 `credentials.unavailable`에 있다. 어느 쪽이든 바뀐 것이 없고 거부하는 쪽으로 끝난다.
- 역할을 뺀 뒤에도 옛 권한이 남는 시간은 로그인 토큰의 300초에 도구 토큰의 300초를 더한 600초까지다(ADR-T104-01). Keycloak의 시계가 앞서 있으면 앞선 만큼 더 길다. 60초 넘게 앞서면 방금 로그인한 토큰이 거부되어 드러난다.

### 로깅

- 더해지는 사건: `identity.rejected`(`warning`, `reason`), `identity.unavailable`(`error`), `credentials.read`(`info`, `role`), `credentials.unavailable`(`error`, `role`, `reason`), `credentials.connect_failed`(`warning`, `role`, `error_type`. 새 접속을 맺지 못할 때마다 한 줄. 비밀번호를 교체한 뒤에는 이 줄 다음에 `credentials.read`가 오는 것이 정상이다).
- **로그인 토큰, 금고의 토큰, 금고에서 읽은 비밀번호는 어느 로그에도 넣지 않는다.** 로그인 토큰의 클레임 값과 금고의 답도 넣지 않는다.
- Keycloak과 OpenBao의 로그는 그 형식 그대로 둔다.

## M4에서 더하는 것

운영 콘솔(T-128)이 더하는 것이다. 단계 2의 구성(`infra/compose.stage2.yaml`)에만 붙는다. 단계 1의 구성은 그대로다. 자세한 약속은 `contracts/console/README.md`에 있고 여기는 요약이다. 둘이 다르면 그쪽이 맞다. 변수는 여기의 표가 원본이다.

### 설정

| 변수 | 쓰는 곳 | 기본값 | 내용 |
|---|---|---|---|
| `CONSOLE_ORIGIN` | 콘솔의 서버 | 필수 | 브라우저가 여는 출처. 예: `http://localhost:8020`. 브라우저가 `Origin`에 적는 꼴이어야 한다. 경로나 끝의 `/`, 대문자, 기본 포트(`:80`, `:443`)가 있으면 `config.invalid` |
| `OIDC_ISSUER` | 콘솔의 서버 | 필수 | 브라우저를 보낼 Keycloak의 주소. 진입 API와 승인 창구의 것과 같은 값 |
| `OIDC_BACKCHANNEL_URL` | 콘솔의 서버 | 필수 | 콘솔의 서버가 부르는 Keycloak의 주소. 예: `http://keycloak:8080/realms/aiagenthub` |
| `CONSOLE_API_URL` | 콘솔의 서버 | 필수 | `api-hop`의 주소. 예: `http://api-hop:8000` |
| `CONSOLE_APPROVALS_URL` | 콘솔의 서버 | 필수 | 승인 창구의 주소. 예: `http://approvals:8010` |
| `CONSOLE_WEB_DIR` | 콘솔의 서버 | `/app/console-web` | 화면의 빌드가 든 디렉터리. 이미지가 그 자리에 둔다 |
| `TRAIL_AUDIT_LOG_PATH`, `TRAIL_DECISION_LOG_PATH` | 승인 창구 | 없음 | 처리 기록이 읽을 파일(`contracts/approvals/README.md`의 "기록 파일을 읽는 권한"). 없어도 뜬다. 단계 1의 구성에는 주지 않는다 |

- 콘솔을 여는 포트는 구성의 변수 `CONSOLE_PORT`(기본 8020) 하나다. `CONSOLE_ORIGIN`, 호스트에 여는 포트, Keycloak이 받는 돌아올 주소가 모두 여기서 온다. 브라우저는 80번 포트를 출처에 적지 않으므로 80은 쓸 수 없다.
- 콘솔의 변수에는 비밀이 없다. `api-hop`은 변수를 받지 않고 이을 곳을 인자로 받는다.

### 프로세스와 네트워크

| 프로세스 | 실행 | 포트 | 붙는 네트워크 | 호스트에 여는 포트 |
|---|---|---|---|---|
| 콘솔의 서버(`console`) | `python -m aiagenthub_console` | 8020 | `console-hop`, `console-approval`, `identity-console`, `console-port` | 루프백의 8020(`CONSOLE_PORT`로 바꾼다) |
| 중계(`api-hop`) | `python -m aiagenthub_console.hop` | 8000 | `console-hop`, `console-api` | 없다 |
| 진입 API(`runtime`) | 그대로 | 그대로 | 그대로에 `console-api`를 더한다 | 그대로 |
| 승인 창구 | 그대로 | 그대로 | 그대로에 `console-approval`을 더한다 | 그대로 |
| Keycloak | 그대로 | 그대로 | 그대로에 `identity-console`을 더한다 | 그대로 |

- `console-port`를 뺀 넷은 `internal`이다. `console-port`는 `approvals-port`처럼 포트를 루프백에 열려고만 두고 콘솔만 붙으며 바깥과 연결을 맺지 못하게 한다.
- **`runtime`과 콘솔이 함께 붙는 네트워크는 없다.** 콘솔은 승인 창구로 가는 길을 갖고 있어서, 에이전트의 프로세스가 콘솔에 닿으면 단계 1부터 지킨 "에이전트 쪽에서 승인으로 가는 길이 없다"가 한 겹 얇아진다. `console-api`에는 `runtime`과 `api-hop`만, `console-hop`에는 콘솔과 `api-hop`만, `console-approval`에는 콘솔과 승인 창구만, `identity-console`에는 콘솔과 Keycloak만 붙는다. 구성 시험이 넷의 구성원을 이 표와 견주고, `runtime`의 컨테이너에서 `console`의 이름과 주소에 닿지 않는 것을 본다.
- 콘솔과 `api-hop`에는 비밀, 볼륨, DB의 주소, 모델 키를 주지 않는다. 읽기 전용 파일 시스템이고 권한을 모두 뗀다(다른 서비스와 같다).
- 콘솔은 사람이 `http://localhost:8020`으로 연다. Keycloak, Langfuse, 두 서비스의 주소는 지금처럼 `127.0.0.1`이다. 쿠키가 포트를 가리지 않아서 이름을 나눈다(ADR-T128-02).

### 오류 코드

| code | 상태 | 쓰는 곳 | 뜻 |
|---|---|---|---|
| `login_required` | 401 | 콘솔의 서버 | 콘솔의 세션이 없거나 로그인이 끝났다. 바뀐 것이 없다. 넘기고 있던 조회가 로그아웃으로 끊긴 때에도 쓴다 |
| `page_outdated` | 403 | 콘솔의 서버 | 이 페이지를 연 뒤에 다시 로그인했거나 사람이 바뀌었다. 아무것도 넘기지 않았다 |
| `not_from_console` | 403 | 콘솔의 서버 | 콘솔의 페이지가 보낸 요청이 아니다. 아무것도 넘기지 않았다 |
| `service_unreachable` | 503 | 콘솔의 서버 | 서비스에 연결하지 못했거나 조회의 답을 받지 못했다. 바뀐 것이 없다 |
| `result_unknown` | 504 | 콘솔의 서버 | 바꾸는 요청을 넘긴 뒤 답을 받지 못했다. **반영됐을 수 있다** |

### 시간 제한

사람의 요청은 안쪽이 먼저 끝난다: 승인 창구의 일(길게 20초 안팎) < 콘솔이 기다리는 30초. 나머지는 `contracts/console/README.md`의 "넘기기"에 있다. 처리 기록의 조회는 실행 서비스 3초, 정책 1초, 기록 읽기 5초를 차례로 쓴다.
