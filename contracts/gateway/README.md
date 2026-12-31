# 도구 경계의 약속

하네스는 게이트웨이의 `MCP_GATEWAY_URL`(경로 `/mcp`, Streamable HTTP)로만 도구를 부른다. 게이트웨이는 agentgateway 1.8.1이고, 기준 설정은 `reference-config.yaml`이다. 아래의 동작은 이 설정을 실제로 띄워 확인했다(ADR-T004-02, 03).

## 요청에 싣는 것

| 헤더 | 값 | 만드는 곳 |
|---|---|---|
| `Authorization` | `Bearer <JWT>`. 클레임은 `token.schema.json` | 진입 API가 서명한다. 하네스는 호출할 때마다 `tool_token()`으로 받는다 |
| `X-Tool-Call-Id` | `call_id`(UUID). 호출마다 새로 만든다 | 하네스 |
| `traceparent` | 이 도구 호출 스팬의 W3C 문맥 | 하네스 |

- 신원은 토큰에만 있다. 도구 입력에 사용자 이름이 있어도 신원으로 쓰지 않는다.
- 하네스는 토큰을 모델, 이벤트, 로그, 트레이스, 체크포인트에 넣지 않는다.
- 서명 키는 진입 API만 갖는다. 게이트웨이는 공개 키(JWKS)만 갖는다. 게이트웨이는 토큰을 MCP 서버로 넘기지 않아도 되고, MCP 서버는 신원을 쓰지 않는다. M3부터는 넘기고, 신원을 쓰는 도구가 생긴다(아래 "정책의 검사와 통제 선언"의 "요청에 더 싣는 것"). 단계 2에서는 토큰에 역할과 부서의 선택 클레임이 실린다(아래 "역할과 부서를 싣는 길").

## 허용

- 판정은 게이트웨이의 `allow` 규칙만으로 한다. 에이전트 정의의 `tools`는 모델에게 무엇을 보일지 정할 뿐 권한이 아니다.
- 규칙은 에이전트마다 한 줄이고 모양은 기준 설정과 같다. `make check`에서 아래를 검사한다.
  - `mode: strict`, `require` 규칙 하나, `allow` 규칙이 하나 이상 있다. `deny`는 쓰지 않는다.
  - 관리, 상태, 준비 확인 포트가 `off`다. 설정 파일에 `session.key`가 없다.
  - `packages/agent-defs/`의 모든 에이전트에 규칙이 있고, 정의의 `tools`가 허용 목록 안에 있다.
  - 운영 설정의 `allow`가 여는 에이전트와 도구가 기준 설정의 것과 같다. 더 열지도 덜 열지도 않는다. M2까지는 "운영 설정의 어떤 규칙에도 `request_budget_transfer`가 없다"를 보았다. M3에서 시연 에이전트에게 전용 신청과 신청 조회를 열면서 바꿨다(아래 "설정 검사가 더 보는 것").
  - `mcp.policies.timeout`의 `backendRequestTimeout`과 `responseIdleTimeout`이 `25s`다(아래 "시간 제한"). `mcp.policies.timeout`에 다른 키가 없고 `mcp.targets[]`에 `policies`가 없다. 이 둘은 기준 설정까지 함께 바꿔도 막는다. 검사가 보는 자리는 이 둘뿐이다. `mcp.policies.http`나 최상위 `policies` 같은 다른 자리의 값은 기준 설정을 바꾸는 diff의 검토에서 본다.
  - `config.dns.maxTtl`이 `0s`다. 게이트웨이가 MCP 서버와 검사 서비스의 이름을 그리로 보내는 요청마다 다시 푼다. 기준 설정까지 함께 바꿔도 막는다. 값이 없으면 agentgateway는 이름을 푼 주소를 DNS가 준 시간(Docker는 600초) 동안 쓰고, 그동안 주소가 바뀌면 그 주소를 새로 받은 다른 컨테이너로 요청을 보낸다(ADR-T069-01, 아래 "게이트웨이를 붙여 확인한 것").
  - 설정 파일에 `$` 글자가 없다. 기준 설정에 있는 정규식의 끝(`$"`)만 예외다. agentgateway는 YAML을 읽기 전에 주석까지 포함해 `$이름`과 `${이름}`을 환경 변수로 바꾸므로, `"request_${X:-budget}_transfer"`처럼 다른 검사를 지나칠 수 있다.
  - `allow` 규칙 말고는 기준 설정과 값이 같다. 주석은 달라도 된다. 대상 주소와 공개 키의 경로도 바꾸지 않는다. `integration` 시험이 만드는 임시 사본만 예외이고, `config.test.yaml`은 예외가 아니다.
- 시험용 에이전트 `expense-tester`와 `expense-baseline`의 규칙은 시험 설정에만 둔다. 시험 설정은 운영 설정에 아래 `allow` 두 줄을 더한 것이고, 그 밖에는 글자까지 같다. `expense-tester`의 정의도 이 네 도구를 쓴다. `expense-baseline`은 M2 기준선 구성의 시험용 에이전트이고 정의는 `evals/agent-defs/`에만 둔다.

```yaml
- allow: 'jwt.act.sub == "expense-tester" && mcp.tool.name in ["get_budget_status", "list_expenses", "check_expense_policy", "request_budget_transfer"]'
- allow: 'jwt.act.sub == "expense-baseline" && mcp.tool.name in ["get_budget_status", "list_expenses", "check_expense_policy"]'
```

- 운영 설정의 어떤 규칙에도 `expense-tester`와 `expense-baseline`이 없다. 행동 계약의 검사(`mcpGuardrails`)에 관해 `make check`가 보는 것은 아래 "설정 검사가 검사에 관해 보는 것"에 있다.

## 시간 제한

게이트웨이는 MCP 서버를 두 구간으로 나눠 25초씩 기다린다. 세 제한의 값과 순서(도구 < 게이트웨이 < 하네스)는 `common.md`의 "시간 제한"에 있다. 기준 설정의 `mcp.policies.timeout`에 건다. 이 절의 동작은 agentgateway 1.8.1을 띄워 확인했다. 값을 4초로 낮춘 사본으로만 본 것은 그렇게 적었다.

| 설정 | 재는 것 | 이 값이 없으면 |
|---|---|---|
| `backendRequestTimeout: 25s` | MCP 서버에 요청을 보내고 응답 헤더를 받기까지 | 10초에 끊는다 |
| `responseIdleTimeout: 25s` | 헤더를 받은 때부터 첫 MCP 메시지까지, 그 뒤로는 메시지와 메시지 사이 | 끝없이 기다린다 |

- 도구 호출의 응답에는 MCP 메시지가 보통 결과 하나뿐이다. 그래서 호출 하나는 헤더까지 25초, 헤더부터 결과까지 25초, 합쳐 50초 안에 끝나거나 끊긴다.
- SSE의 핑(`: ping` 주석)은 MCP 메시지가 아니다. 둘째 구간을 다시 시작시키지 못한다. 진행 알림 같은 MCP 메시지는 다시 시작시킨다(4초 사본에서 확인). 메시지를 계속 보내는 서버의 상한은 하네스의 `TOOL_TIMEOUT_SECONDS`다.
- 파이썬 `mcp` SDK 2.4.1의 서버가 헤더를 보내는 때는 연결 방식에 따라 다르다. 핑은 SDK가 쓰는 `sse-starlette` 5.0.0의 기본값(15초)으로 나간다. 이 패키지는 `uv.lock`으로만 고정돼 있다. 그래서 오래 걸리는 도구가 끊기는 때도 다르다. `integration` 시험이 두 경우를 모두 확인한다.

| 연결 방식 | SDK의 서버가 헤더를 보내는 때 | 오래 걸리는 도구가 끊기는 때 |
|---|---|---|
| 새 방식 (프로토콜 `2026-07-28`, `server/discover`). 하네스가 쓴다 | 첫 핑(15초)이나 결과 가운데 먼저 오는 것과 함께 | 40초 (15초 + 25초) |
| 옛 방식 (`initialize`로 세션을 연다) | 바로 | 25초 |

- agentgateway의 기본값(헤더까지 10초)에서는 새 방식의 호출이 첫 핑보다 먼저 10초에 끊겼다. 원장의 조회 제한(15초)도, 하네스의 제한(60초)도 듣지 않았다.
- 연결을 여는 요청(`server/discover`, `initialize`)에도 같은 설정이 요청마다 걸린다. 이것은 agentgateway의 소스에서 읽은 것이고 따로 시험하지 않았다.
- `timeout.requestTimeout`과 대상마다 두는 `targets[].policies`는 쓰지 않는다. `requestTimeout`만으로는 10초를 늘리지 못한다(15초로 두어도 10초에 끊겼다). 대상의 `http.requestTimeout`은 `backendRequestTimeout`과 같은 일을 한다(4초 사본에서 확인). 둘 다 기준 설정에 없는 키라서 넣으면 `make check`가 실패한다.
- 제한을 넘긴 호출은 아래처럼 남는다. 하네스는 둘 다 `call_failed`로 다룬다. 모델에게 고정 문구를 돌려주고(`harness/README.md`) `tool.failed` 로그를 남긴다.

| 끊긴 구간 | 하네스가 받는 것 | 감사 기록 | 아래 "읽기" 표로 |
|---|---|---|---|
| 헤더를 기다리다 | HTTP 500 | `reason: MCP`, `error`가 `upstream call timeout`으로 끝난다, `http.status: 500`, `audit.is_error` 없음 | 허용, 실패 |
| 헤더를 받은 뒤 결과를 기다리다 | HTTP 200 뒤에 끊긴 본문 | `reason` 없음, `error`가 `response idle timeout`으로 끝난다, `http.status: 200`, `audit.is_error` 없음 | 허용, 알 수 없음 |

- 지금의 서버와 하네스에서는 오래 걸리는 도구가 둘째 줄로 남는다. 첫째 줄은 서버가 25초 동안 헤더조차 보내지 못할 때다.
- 어느 쪽이든 호출은 MCP 서버에 닿았다. "실패"는 하네스가 결과를 받지 못했다는 뜻이지 도구가 실행되지 않았다는 뜻이 아니다. 게이트웨이가 연결을 끊으면 SDK의 서버는 돌던 도구를 취소한다(4초 사본에서 확인). 어디까지 했는지는 기록에 남지 않는다.

## 게이트웨이 컨테이너

이미지와 붙이는 일은 `infra/`가, 붙는 파일은 `services/gateway/`가 만든다.

- 작업 디렉터리는 `/etc/agentgateway`다. 아래 셋이 모두 그 자리에 놓인다. 이미지에 넣지 않고, 디렉터리째가 아니라 하나씩 읽기 전용으로 붙인다.

| 컨테이너의 파일 | 가져오는 곳 |
|---|---|
| `entrypoint.sh` | `services/gateway/entrypoint.sh` |
| `config.yaml` | `services/gateway/config.yaml`. 시험 구성에서는 `services/gateway/config.test.yaml`을 이 이름으로 붙인다. 기본 구성에 운영 설정이 읽기 전용으로 붙는지는 `infra/`의 구성 시험이 확인한다 |
| `jwks.json` | `infra/`의 명령이 만든 공개 키 (`contracts/common.md`의 "서명 키") |

- 시작 명령은 `/etc/agentgateway/entrypoint.sh`다. 작업 디렉터리의 `config.yaml`로 게이트웨이를 띄우고, 게이트웨이의 표준 출력을 컨테이너의 표준 출력과 `AUDIT_LOG_PATH`에 함께 쓴다. 파일은 이어 쓴다. 시작 오류는 JSON이 아닌 글로 표준 오류에 나오므로 파일에 섞지 않는다. 이미지에 셸(`/bin/sh`)과 `env`, `tee`, `mkfifo`, `rm`이 있어야 한다. 데비안과 알파인의 기본 이미지에는 모두 있다.
- `entrypoint.sh`는 `SESSION_KEY`나 `AUDIT_LOG_PATH`가 비어 있거나 감사 기록 파일에 이어 쓸 수 없으면 게이트웨이를 띄우지 않고 0이 아닌 코드로 끝난다. 키 없이 띄우면 agentgateway가 키를 만들어 설정 파일에 써 넣는다. 띄운 뒤에 기록이 실패하는 것은 막지 않는다(ADR-T004-02).
- `entrypoint.sh`는 SIGTERM을 게이트웨이에 넘기고, 게이트웨이의 종료 코드로 끝난다. 단순히 `agentgateway | tee`로 쓰면 시작에 실패해도 0으로 끝나고 `docker stop`에 바로 멈추지 않는다.
- `entrypoint.sh`는 `IPV6_ENABLED`가 없거나 비어 있으면 `false`로 두고 내보낸다. IPv6가 없는 커널에서는 이 값이 없으면 게이트웨이가 시작하다 끝난다. `infra/`는 넘기지 않아도 된다.
- `entrypoint.sh`는 게이트웨이에 환경 변수 `PATH`, `SESSION_KEY`, `IPV6_ENABLED`만 넘긴다. agentgateway에는 설정 파일보다 앞서는 변수가 있기 때문이다. `ADMIN_ADDR`, `STATS_ADDR`, `READINESS_ADDR`는 설정이 `"off"`여도 포트를 열고, `LOCAL_XDS_PATH`는 다른 설정으로 띄우고, `RUST_LOG=off`는 감사 기록을 끈다. 관리 포트를 열지 않으므로 ADR-T003-01의 `UI_READ_ONLY`는 필요 없다.
- `entrypoint.sh`는 실행 권한(755)으로 커밋한다. 컨테이너는 root가 아닌 사용자로 돈다. `AUDIT_LOG_PATH`의 디렉터리는 `infra/`가 만들고 그 사용자가 쓸 수 있게 한다. 파일 하나가 아니라 디렉터리를 볼륨으로 붙인다. `entrypoint.sh`가 시작할 때 그 자리에 이름 있는 파이프를 잠깐 만든다.
- `entrypoint.sh`는 `AGENTGATEWAY_BIN`이 있으면 그 실행 파일을, 없으면 `PATH`의 `agentgateway`를 쓴다. 이미지에는 `PATH`에 둔다. 컨테이너 없이 시험할 때는 세 파일을 둔 디렉터리에서 `AGENTGATEWAY_BIN`을 주고 돌린다.
- agentgateway의 버전과 SHA-256은 `scripts/agentgateway.env`에 있다. 이미지와 시험이 같은 파일을 읽는다.

## 행동 계약의 검사

M2에서 더했다. 기준 설정의 `mcpGuardrails`가 이 검사를 건다. 이유와 버린 대안은 `docs/decisions/ADR-T034-03-contract-check-at-gateway.md`에 있다. 아래의 게이트웨이 동작은 agentgateway 1.8.1에 `mcpGuardrails`의 `remote` 처리기를 걸고 시험용 검사 서비스를 붙여 확인했다(`docs/architecture/m2.md` 10절). 진짜 검사 서비스와 가짜 검사 서비스를 붙여 다시 확인한 것은 아래 "게이트웨이를 붙여 확인한 것"에 있다.

게이트웨이는 `tools/call`마다 **검사 서비스**(`contract-check`)에 묻고, 검사 서비스가 통과라고 답한 호출만 MCP 서버로 넘긴다. 검사 서비스는 컨텍스트 패키지의 행동 계약(`contracts/context/`)을 읽어 판정한다. 계약은 "이 호출이 업무 규칙에 맞는가"만 본다. 누가 부를 수 있는지는 여전히 `allow` 규칙이 정한다.

### 게이트웨이와 검사 서비스 사이

- 프로토콜은 agentgateway의 `agentgateway.dev.ext_mcp.ExtMcp`(gRPC, 평문)의 `CheckRequest`다. 정의는 agentgateway 저장소의 `crates/protos/proto/ext_mcp.proto`(v1.8.1, Apache-2.0)에 있다. 검사 서비스는 이 파일의 사본에서 코드를 만든다. `CheckResponse`는 쓰지 않는다.
- 게이트웨이가 보내는 것: `method`(`tools/call`), `mcp_request`(JSON-RPC의 `params`. 도구 이름과 입력), `metadata_context`(아래 다섯 값), `headers`(`traceparent`만).

| `metadata_context`의 키 | 값 |
|---|---|
| `user`, `agent`, `session_id`, `run_id` | 토큰의 `sub`, `act.sub`, `sid`, `run_id` |
| `call_id` | `X-Tool-Call-Id` 헤더 |

- 토큰에 그 클레임이 없으면 그 키가 빠진 채로 온다. 게이트웨이는 `Authorization` 헤더를 검사 서비스에 넘기지 않는다. 기준 설정의 `requestHeaders.allowed`가 비면 모든 헤더가 넘어가므로 비우지 않는다.
- 검사 서비스의 답: 통과면 `pass`, 아니면 `error`에 아래 "거부의 글"을 `reason`으로 담는다. `mutated`, `header_mutation`, `metadata`, `mcp_error`는 쓰지 않는다. 통과에 실어 보낸 `metadata`는 감사 기록에서 읽히지 않았고, `mcp_error`는 클라이언트에 전해지지 않았다.
- `failureMode`는 `failClosed`다. 검사 서비스가 내려가 있거나, gRPC 오류를 내거나, 10초 안에 답하지 않으면 게이트웨이는 그 호출을 넘기지 않는다. **이때는 계약이 없는 조회 도구의 호출도 실행되지 않는다.** 도구 경계가 검사 서비스에 기대게 되는 것이고, M2에서 받아들인다.

### 판정의 순서

**이 검사는 `mcpAuthorization`의 `require`와 `allow`보다 먼저 돈다.** 토큰의 서명과 만료(`jwtAuth`)만 그보다 앞선다. 그래서 허용되지 않은 에이전트의 호출도 검사 서비스에 온다. 검사 서비스가 그런 호출에 계약의 판정을 답하면, 그 도구를 쓸 수 없는 에이전트가 거부의 글로 원장의 사정(잔액이 신청액 이상인가)을 알아낼 수 있다. 그래서 검사 서비스는 아래 순서로 보고, 3번까지는 **계산하지 않고 통과로 답한다.** 그런 호출은 게이트웨이의 `require`나 `allow`가 M1과 똑같이 거부한다.

1. 그 도구에 계약이 없다 → 통과. 판정 기록을 남기지 않는다.
2. `metadata_context`의 다섯 값 가운데 없는 것이 있거나 형식(아래 "다섯 값의 형식")이 틀렸다 → 통과. 기록 없음.
3. 그 에이전트에게 그 도구를 허용하는 `allow` 규칙이 없다 → 통과. 기록 없음. 원장에 묻지 않는다.
4. 계약의 조항을 패키지에 적힌 목록의 순서대로 본다. 처음 어기거나 보지 못한 조항에서 멈춘다. 판정 기록을 남기고 답한다.

**다섯 값의 형식.** 2번은 게이트웨이의 `require` 규칙(기준 설정)과 **글자까지 같은 정규식**으로 본다. 더 좁게도 넓게도 보지 않는다.

| 값 | 정규식 |
|---|---|
| `user`, `agent` | `^[a-z0-9][a-z0-9._-]{0,63}$` |
| `session_id`, `run_id`, `call_id` | `^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$` |

- UUID의 버전과 변형 자리를 보지 않는다. 대문자와 중괄호, 하이픈 없는 꼴은 받지 않는다. UUID를 읽는 라이브러리의 형(버전 4만 받는 형, 대문자를 받는 형)으로 가리지 않는다.
- 값 전체가 맞아야 한다. 파이썬에서는 `re.fullmatch`를 쓴다. `re.match`나 `re.search`의 `$`는 끝의 줄 바꿈 앞에서도 맞는다.
- 2번이 통과로 답해도 되는 까닭은 `require`가 같은 호출을 거부하기 때문이다. 검사 서비스가 더 좁게 보면, 게이트웨이는 받고 검사 서비스는 2번으로 넘긴 호출이 **계약의 검사 없이 실행된다**(버전 4만 받는 구현에 `00000000-0000-0000-0000-000000000000`을 보내는 경우). 더 넓게 보면 게이트웨이가 거부할 호출에 계약의 판정을 답해 원장의 사정을 알려 준다.
- 검사 서비스의 시험은 이 표의 정규식이 설정 파일(`CONTRACT_CHECK_GATEWAY_CONFIG`가 가리키는 것과 같은 모양의 기준 설정)의 `require`에 글자 그대로 들어 있는지 견준다. 기준 설정의 정규식을 바꾸는 PR은 이 표와 검사 서비스를 함께 바꾼다.

- 2번이나 3번으로 넘긴 호출이 계약이 있는 도구의 것이면 `contract.deferred`(`info`) 로그 한 줄에 `tool`과 `call_id`를 남긴다. 판정 기록은 아니다. 허용된 감사 기록인데 판정 기록이 없는 호출을 뒤에서 찾는 데 쓴다.
  - `call_id`는 받은 값이 위 표의 정규식에 맞을 때만 적는다. 없거나 형식이 틀리면 그 키를 빼고 줄은 남긴다. 2번으로 넘긴 호출은 `call_id`가 바로 그 없거나 틀린 값일 수 있고, 부른 쪽이 정한 글을 그대로 로그에 옮기지 않으려는 것이다. 나머지 네 값(`user`, `agent`, `session_id`, `run_id`)은 적지 않는다.
  - `tool`은 계약이 걸린 도구의 이름과 글자까지 같은 값이므로 그대로 적는다.
  - `call_id`가 없는 줄은 감사 기록과 이을 수 없다. 그런 호출은 게이트웨이가 `X-Tool-Call-Id`를 같은 정규식으로 보고 거부하므로(아래 "감사 기록") 허용된 감사 기록 쪽에는 짝이 없다.

- 검사 서비스는 `allow` 규칙을 게이트웨이와 **같은 설정 파일**에서 읽는다(`CONTRACT_CHECK_GATEWAY_CONFIG`). 규칙의 모양은 "허용" 절의 것만 받고, 다른 모양이 있으면 시작하지 않는다. 시작할 때 한 번 읽으므로, 설정을 바꾸면 게이트웨이와 검사 서비스를 함께 다시 띄운다. `infra/`는 두 컨테이너에 같은 파일을 붙이고, 띄우는 명령(`make up`)을 부를 때마다 둘을 함께 새로 만든다.
- **agentgateway는 도는 동안 설정 파일이 바뀌면 다시 띄우지 않아도 새 규칙을 쓴다**(1.8.1에서 1초 안. 읽기 전용으로 붙인 파일도 호스트에서 그 자리에 고치면 그렇다. 둘 다 PR 59의 보안 검토가 실행 파일과 컨테이너로 한 번 확인한 것이고 저장소의 시험이 보는 것은 아니다). 검사 서비스가 옛 규칙으로 계속 답하면, 새로 허용된 에이전트의 계약 걸린 호출을 3번의 "게이트웨이가 거부할 호출"로 보고 넘겨 검사 없이 실행된다. 그래서 검사 서비스는 `tools/call`의 물음마다 설정 파일을 다시 읽어 시작할 때 읽은 것과 바이트까지 같은지 본다. 다르거나 읽지 못하면 계약이 없는 도구의 호출에도 gRPC 오류로 답하고 `config.changed`(`error`) 로그를 남긴다. 게이트웨이가 모든 도구 호출을 `guardrail check failed`로 막는다. 둘을 함께 다시 띄우거나 파일을 그 자리에서 같은 내용으로 되돌리면 풀린다(`git checkout`으로 되돌리면 컨테이너에 보이지 않아 풀리지 않는다). 주석 한 줄만 바뀌어도 막힌다.
- 남는 틈: 검사 서비스가 물음에 답한 뒤 게이트웨이가 `allow`를 보기 전의 짧은 사이에 파일이 바뀌고 게이트웨이가 그것을 읽은 경우는 막지 못한다. 설정 파일을 고칠 수 있는 사람만 만들 수 있는 틈이다. 파일을 고쳤다가 같은 내용으로 되돌린 직후도 같다. 검사 서비스는 다음 물음부터 바로 답하는데 게이트웨이는 되돌린 파일을 읽기까지 고친 규칙을 들고 있을 수 있다(추정이고 확인하지 않았다). 또 하나는 파일을 **바꿔치기**(새 파일을 만들어 이름을 옮김. `git checkout`과 여러 편집기가 이렇게 쓴다)한 뒤 게이트웨이만 다시 띄운 경우다. 파일 하나를 붙인 컨테이너는 다시 띄울 때까지 옛 파일을 계속 보므로 검사 서비스는 바뀐 것을 알 수 없고, 다시 띄운 게이트웨이만 새 규칙을 쓴다. 컨테이너를 새로 만들지 않고 다시 시작만(`docker restart`) 해도 새 파일이 붙는다(Docker 29.10.2에서 작은 컨테이너로 확인). 거꾸로 검사 서비스만 다시 띄우면 새 파일에서 `allow`가 지워진 에이전트를 게이트웨이는 옛 규칙으로 허용하고 검사 서비스는 새 규칙으로 넘긴다(코드로 본 것이고 돌려 보지 않았다). 표준 명령 `make up`(`infra/tools/up.sh`)은 한쪽만 다시 만드는 일이 없다. 부를 때마다 게이트웨이를 먼저 멈추고 둘을 지운 뒤 함께 새로 만든다(T-065가 실제 구성으로 확인했고 `infra/tests/test_compose.py`가 본다). 둘을 만드는 몇 초 사이에 파일이 또 바꿔치기되면 둘이 다른 파일을 붙들고 뜨는데, 띄운 뒤에(띄우다 실패한 때에도) 두 컨테이너가 보는 파일의 내용을 견줘 다르면 게이트웨이를 멈춘다(PR 67의 보안 검토가 실제 구성으로 한 번 확인했고, 저장소의 시험은 가짜 명령으로 본다). 견주기 전의 몇 초 동안은 게이트웨이가 갈린 규칙으로 떠 있다. 견주는 것은 내용이라, 그 사이에 같은 내용의 새 파일로 바꿔치기된 것은 지나간다. 하나만 손으로 다시 띄우는 경우는 그대로 남는다. 그래서 "둘을 함께 다시 띄운다"는 운영 규칙은 그대로 남는다(`infra/README.md`). M2에서 남은 경우는 이 규칙으로만 막는다. 업무 데이터를 바꾸는 도구를 열기 전이나 폐쇄망 배치에서 설정을 바꾸는 절차를 정할 때 구조로 닫는다(ADR-T045-01).

### 조항을 보는 방법

| `check` | 통과 | 어긴 것(`reason`) | 보지 못한 것(`reason`) |
|---|---|---|---|
| `defined` | 입력의 값이 그 축의 `values` 가운데 하나와 **글자까지 같다** | `not_defined`, `invalid_argument` | |
| `distinct` | 두 값이 글자 그대로 견줘 다르다 | `same_value`, `invalid_argument` | |
| `metric_at_least` | 그 칸의 지표 값이 입력의 금액 이상이다 | `below`, `no_cell`(그 칸의 예산이 없다), `not_defined`(부서나 비목이 축의 값이 아니다), `undefined_name`(조회가 이름을 정의에서 찾지 못했다. 방어용이다. 아래), `invalid_argument` | `lookup_failed`, `lookup_timeout`, `version_mismatch` |

- **조항은 입력을 맞추지 않고 글자 그대로 견준다.** 조회 도구의 "맞추는 꼴"(공백 떼기, NFC, 소문자)을 쓰지 않는다. `"영업1팀 "`(끝에 공백)이나 NFD로 적은 같은 이름은 `not_defined`다. 통과한 입력이 그대로 MCP 서버에 가서 실행되므로, 검사가 본 값과 실행되는 값이 같아야 한다. 맞춰서 견주면 `"영업1팀"`과 `"영업1팀 "`이 두 `defined`와 `distinct`를 모두 지나 같은 부서 사이의 신청이 실행된다.
- 묶음의 이름("영업본부", "출장비")은 축의 값이 아니다. `defined`에서 `not_defined`다.
- `metric_at_least`는 **칸 하나**만 본다. `cell`의 부서와 비목이 축의 `values`에 글자까지 같게 있는지를 스스로 다시 보고, 아니면 원장에 묻지 않고 `not_defined`로 답한다. 패키지의 검사(규칙 7의 다)가 앞선 `defined` 조항을 요구하지만 거기에 기대지 않는다.
- 입력의 형은 도구 파일이 아니라 조항의 종류로 가린다. 검사 서비스는 도구 파일을 읽지 않는다. `defined`와 `distinct`가 가리키는 항목과 `cell`의 부서, 비목은 글자열이고 길이가 1 이상 50 이하여야 한다. 길이는 유니코드 코드 포인트의 수로 센다(JSON Schema의 `maxLength`와 같다. 파이썬의 `len()`). 바이트나 UTF-16 단위, 눈에 보이는 글자의 수가 아니다. 맞추지 않은 값 그대로 센다. `cell`의 분기는 `^[0-9]{4}-Q[1-4]$`에 끝까지 맞는 글자열이어야 한다. `at_least`의 금액은 JSON의 수이고 정수 값이며 1 이상 9,007,199,254,740,991(2^53 - 1) 이하여야 한다. 게이트웨이가 입력을 배정밀도 실수로 넘기므로, 그보다 큰 수는 검사가 본 값과 실행되는 값이 다를 수 있어 받지 않는다. 어느 것이든 어기면 `invalid_argument`다.

- `invalid_argument`는 조항이 가리키는 입력 항목이 없거나 위의 형이 아닌 것이다(금액이 글자, 분기가 `2026-Q4` 꼴이 아님). 검사 서비스는 MCP 서버의 입력 검사보다 먼저 돈다.
- `metric_at_least`의 값은 원장 MCP 서버의 `query_budget_metric`을 직접 불러 얻는다(`CONTRACT_LOOKUP_URL`. 게이트웨이를 거치지 않고 토큰도 없다). 입력은 지표의 키, 부서, 비목, 분기에서 뗀 연도와 `Q1`~`Q4`다. 결과가 `ok`이고, `scope.missing`이 비어 있고, **결과의 `scope`가 물은 부서 하나, 비목 하나, 분기 하나와 같고 `metric.ref`가 `metric.<조항의 metric>`과 같을 때만** 값을 견준다. `not_found`이거나 빠진 칸이 있으면 `no_cell`, `undefined`면 `undefined_name`이다. 0원으로 보지 않는다. `scope`가 물은 칸과 다르거나 `metric.ref`가 물은 지표와 다르면 `lookup_failed`다(조회가 이름을 다르게 풀었다는 뜻이고, 견주지 않는다). `not_computable`이거나 결과를 읽을 수 없어도 `lookup_failed`다. 사유가 겹칠 때는 아래 순서에서 먼저 걸리는 것이다.
- **결과를 읽는 순서.** 위에서부터 처음 걸리는 줄의 사유로 답한다.

| 순서 | 조건 | 사유 |
|---|---|---|
| ① | 묻지 못했다(`isError`, 연결 실패). 4초 안에 답이 없다 | `lookup_failed`, `lookup_timeout` |
| ② | 결과를 읽을 수 없다. JSON 객체가 아니다. `context.version`이 없거나 64자리 16진수가 아니다. `status`가 네 값 밖이다. `ok`나 `not_found`인데 `metric.ref`나 `scope`가 없거나 형이 틀리다. `ok`인데 `value`가 정수가 아니다 | `lookup_failed` |
| ③ | `context.version`이 검사 서비스가 읽은 판과 다르다 | `version_mismatch` |
| ④ | `status`가 `undefined` | `undefined_name` |
| ⑤ | `status`가 `not_computable` | `lookup_failed` |
| ⑥ | `status`가 `ok`나 `not_found`인데 `metric.ref`가 물은 지표와 다르거나, `scope`의 부서, 비목, 분기가 물은 것 하나씩과 다르다 | `lookup_failed` |
| ⑦ | `status`가 `not_found`이거나 `scope.missing`이 비어 있지 않다 | `no_cell` |
| ⑧ | 값이 입력의 금액보다 작다 | `below` |

- `status`가 무엇이든 판을 먼저 본다(③). 다른 판의 정의로 낸 `not_found`나 `undefined`를 이 판의 계약 위반(`no_cell`, `undefined_name`)으로 적지 않으려는 것이다. ②는 판정에 쓰는 항목만 본다. 검사 서비스는 도구 파일을 읽지 않으므로 출력 전체를 스키마로 검사하지 않는다.
- `undefined_name`은 방어용이다. 패키지의 검사(규칙 7의 나)가 조항의 `metric`이 지표의 키임을 보고, 부서와 비목은 이 조항이 묻기 전에 스스로 보고, 판이 같음을 ③에서 보았으므로, 검사를 통과한 패키지에서는 조회가 `undefined`로 답할 길이 없다. 그래도 그렇게 답하면 이 사유로 실행을 막는다. **종단 시험과 통합 시험은 이 사유를 기대값으로 삼지 않는다.** 조회 도구를 흉내 내는 서버로 하는 검사 서비스의 단위 시험만 본다. `scope`와 `metric.ref`가 달라서 나는 `lookup_failed`(⑥)도 같다. 실제 원장 MCP 서버로는 그 결과를 만들 수 없으므로, 견주는 코드를 망가뜨려도 종단 시험은 실패하지 않는다. 그 망가뜨림은 단위 시험이 잡는다.
- 묻지 못했거나(`isError`, 연결 실패) 4초 안에 답이 없으면 `lookup_failed`, `lookup_timeout`이다. 결과의 `context.version`이 검사 서비스가 읽은 판과 다르면 `version_mismatch`다(위의 ③). **보지 못한 호출은 실행하지 않는다.**
- 검사 서비스는 원장의 DB에 닿지 않고 DB의 자격증명도 갖지 않는다. 값은 조회 도구와 같은 정의, 같은 코드로 계산된 것을 받는다.
- 이 조회는 MCP 서버의 `tool.received` 로그에 한 줄로 남지만 게이트웨이의 감사 기록에는 없다. 그래서 `tool.received`의 수는 "MCP 서버에 닿은 허용된 감사 기록의 수 + 판정 기록의 `lookups`의 합"이다. 계약이 걸린 도구를 부르지 않는 실행(시연 에이전트의 대화)에서는 M1과 같다.
  - `lookups`는 조회를 **시작한** 횟수다. 원장에 닿지 못한 조회와 4초에 그만둔 조회도 센다. 원장이 받았는지 검사 서비스는 알 수 없어서다. 그래서 위의 셈이 맞는 것은 원장 MCP 서버가 떠 있고 끊긴 물음이 없을 때다. 원장에 닿지 못하는 동안에는 `lookups`의 합이 더 크다. 반대로 조회를 시작한 뒤 게이트웨이가 물음을 끊으면(10초) 판정 기록 없이 `tool.received`만 남는다.
- 검사는 호출 하나에 5초 안에 답한다. 넘기면 `lookup_timeout`으로 답한다(`contracts/common.md`의 "시간 제한").

### 거부의 글

`error.reason`은 아래 꼴의 한 줄이다. 낱말 사이는 공백 하나다. 게이트웨이는 이 글을 감사 기록의 `error`에 `mcp: mcpGuardrails rejected: ` 뒤에 붙여 남기고, 부른 쪽에는 도구의 오류 결과(`isError`)로 돌려준다. M2까지는 하네스를 거친 호출이면 모델이 이 글을 받았다. M3부터(T-088) 하네스가 고정 문구로 바꿔 준다(`contracts/harness/README.md`의 "경계가 거부한 호출의 글"). 원장의 값과 입력의 값은 넣지 않는다.

| 판정 | 글 |
|---|---|
| 계약 위반 | `contract_violation <조항의 id>@<해시> <패키지 id>@<판>` |
| 검사하지 못함 | `contract_unchecked <reason> <조항의 id>@<해시> <패키지 id>@<판>` |
| 검사하지 못함(조항을 가리키지 않는 오류. 아래 "판정 기록") | `contract_unchecked internal_error` 또는 `contract_unchecked record_failed` |

감사 기록의 `error`는 이렇게 읽는다.

| `mcp: mcpGuardrails rejected: ` 뒤의 글 | 뜻 |
|---|---|
| `contract_violation`으로 시작 | 계약 위반. 어긴 조항과 판이 이어진다 |
| `contract_unchecked`로 시작 | 검사하지 못함. 검사 서비스가 답했다 |
| `guardrail check failed` | 검사하지 못함. 검사 서비스가 답하지 못했다(내려감, 오류, 10초 초과, 설정 파일이 시작할 때와 달라짐). 감사 기록으로는 이 넷을 가릴 수 없고 검사 서비스의 로그(`config.changed`, `check.failed`)로 가린다. 이때는 판정 기록도, 조항과 판도 없다 |

- `guardrail check failed`에는 검사 서비스가 **읽을 수 없는 물음**에 gRPC 오류로 답한 것도 든다. 도구의 이름을 읽을 수 없는 `tools/call`(`params`가 객체가 아니다, `name`이 글자열이 아니다)과 같은 키가 두 번 든 `params`다. 계약이 없는 도구의 호출이어도 그렇다. 256KB를 넘는 물음도 gRPC 오류다. 게이트웨이를 거친 호출에서는 앞의 둘이 생기지 않는다(아래 "게이트웨이를 붙여 확인한 것"). 게이트웨이가 보내는 꼴이 달라졌을 때 검사가 조용히 사라지지 않게 하려는 것이다.
- 검사 서비스가 답한 거부(`contract_violation`, `contract_unchecked`)는 부른 쪽에 도구의 오류 결과(`isError`)로 가고, `guardrail check failed`는 JSON-RPC 오류(`-32603`, 글은 `guardrail check failed`)로 간다. 감사 기록에는 둘 다 `mcp: mcpGuardrails rejected: ` 뒤에 그 글이 남고 HTTP 200이다.
- 검사는 신원을 보는 `require`보다 먼저 돈다. 그래서 검사가 막은 호출의 감사 기록에는 신원의 필드(`audit.session_id` 등)가 빠져 있을 수 있다. 진짜 검사 서비스는 신원이 빠진 호출을 계산 없이 넘기므로, 그런 기록은 `guardrail check failed`일 때만 생긴다. `audit-record.schema.json`은 `error`가 `mcp: mcpGuardrails rejected: guardrail check failed`인 기록에만 신원의 필드를 요구하지 않는다. 검사 서비스가 답한 거부(`contract_violation`, `contract_unchecked`)의 기록에는 다섯 값이 모두 있어야 한다.

### 판정 기록

검사 서비스는 4번까지 간 호출마다 `CONTRACT_DECISION_LOG_PATH`의 파일에 JSON 한 줄을 이어 쓴다. 형식은 `contract-decision.schema.json`이다. 통과한 호출이 어느 조항, 어느 판으로 통과했는지는 이 기록에만 있다.

- 감사 기록과는 `call_id` = `audit.call_id`로 잇는다. 트레이스의 도구 호출과도 같은 값으로 이어진다. `call_id`는 부른 쪽이 정한다. 하네스는 호출마다 새 값을 쓰지만, 직접 부르는 쪽이 같은 값을 다시 쓰면 한 `call_id`에 판정 기록이 여러 줄 생긴다. 잇는 쪽은 여러 줄을 견딘다.
- 답하기 **전에** 쓴다. 쓰지 못하면 통과시키지 않고 `contract_unchecked record_failed`로 답한다.
- 4번에서 예상하지 못한 오류가 나면 `contract_unchecked internal_error`로 답하고, 이때도 답하기 전에 판정 기록을 쓴다. `outcome`은 `unchecked`, `reason`은 `internal_error`, `package`와 `version`은 읽어 둔 패키지의 것, `clauses`는 빈 목록(오류가 나기 전에 본 조항도 적지 않는다), `lookups`는 그때까지 조회를 시작한 횟수다. 이 기록도 쓰지 못하면 `record_failed`다. 1~3번에서 난 오류는 `internal_error`가 아니다. gRPC 오류로 답해 게이트웨이가 `guardrail check failed`로 막게 하고 판정 기록을 쓰지 않는다. 4번에 닿기 전이라 계약의 판정을 답하지 않는 것이다(2번까지는 다섯 값을, 3번에서는 허용된 에이전트인지를 아직 모른다). `reason`이 있는 기록의 `outcome`과 빈 `clauses`는 스키마가 강제한다.
- 본 조항마다 id, 해시, 결과가 있고 패키지의 id와 판이 있다. 도구의 입력과 원장의 값은 넣지 않는다. 입력은 감사 기록에 있다.
- 줄은 `\n`으로만 나눈다. 파일은 검사 서비스를 다시 띄워도 남는다.

### 검사 서비스의 실행

`python -m aiagenthub_contract_check`는 `127.0.0.1:9103`에서 gRPC 요청을 받는다. 컨테이너 안에서는 `--host 0.0.0.0`을 붙이고 포트를 호스트에 열지 않는다. 포트는 `--port`로 바꾼다. 검사 서비스는 부르는 쪽을 확인하지 않으므로 `runtime`이 닿지 않는 네트워크(`tools`)에 둔다. 지금 `tools`에는 `gateway`와 원장 MCP 서버가 있다. 이 네트워크에 붙은 것은 모두 신원을 지어내 판정을 물을 수 있고 판정 기록을 쓰게 할 수 있다. MCP 서버가 늘어 그것을 믿을 수 없게 되면 게이트웨이와 검사 서비스 사이에 네트워크를 따로 둔다. gRPC는 평문이다. 검사 서비스는 `tools`에서 원장 MCP 서버의 모든 도구에 토큰 없이 닿는다. 값 하나만 묻는 것은 검사 서비스의 코드가 지키는 것이고 경계가 지키는 것이 아니다.

- 설정은 `contracts/common.md`의 표에 있다. 필수 값이 없으면 `config.invalid`, 패키지가 검사에 실패하면 `context.invalid`, 설정 파일의 `allow` 규칙을 읽지 못하면 `CONTRACT_CHECK_GATEWAY_CONFIG`의 `config.invalid`, 그 밖에는 `startup.failed`를 남기고 0이 아닌 코드로 끝난다.
- 패키지를 읽지 못하거나 디렉터리에 패키지가 하나도 없으면 뜨지 않는다. 그러면 게이트웨이가 모든 도구 호출을 `guardrail check failed`로 막는다.
- 계약이 하나도 없는 패키지로는 뜬다(**M2까지.** M3부터는 통제 선언에 든 도구의 계약이 패키지에 없으면 뜨지 않는다. 아래 "정책의 검사와 통제 선언"의 "판정의 순서"). 모든 호출에 통과로 답한다. **계약을 지운 패키지와 처음부터 계약이 없는 패키지를 검사 서비스는 가리지 못한다.** 어느 도구에 계약이 있어야 하는지를 적어 둔 곳이 M2에 없다. 계약을 지우는 패키지 변경은 리뷰(`security-reviewer`)가 막는다. 시작할 때 `contract.loaded`(`info`) 한 줄에 계약이 걸린 도구의 목록(`tools`)을 남겨, 무엇이 걸려 있는지는 로그로 알 수 있게 한다.
- 설정 파일에 `$`가 들어 있으면 `CONTRACT_CHECK_GATEWAY_CONFIG`의 `config.invalid`로 뜨지 않는다. agentgateway는 환경 변수를 채운 뒤의 글을 보고 검사 서비스는 파일의 글을 그대로 보므로, 둘이 다른 규칙을 읽게 된다.
- 설정 파일의 `require`가 하나가 아니거나, 그 식이 공백의 수만 빼고 기준 설정의 것과 글자까지 같지 않으면 같은 `config.invalid`로 뜨지 않는다. 다섯 정규식만이 아니라 식 전체를 견준다(`|| true`를 붙이거나 `&&`를 `||`로 바꾼 것을 받지 않는다). 설정 파일에 눈에 보이지 않는 글자(유니코드 범주 Cc, Cf, Zl, Zp, Cs. 줄 바꿈 `\n`과 탭은 뺀다)가 있어도, `mcp.targets[]`에 `policies`가 있어도 같다. `\r`도 거부하므로 CRLF로 저장한 설정 파일로는 뜨지 않는다.
- 판정 기록 파일을 이어 쓰게 열 수 없으면 `CONTRACT_DECISION_LOG_PATH`의 `config.invalid`로 뜨지 않는다. 디렉터리가 먼저 있어야 하고, 그 자리가 심볼릭 링크면 따라가지 않는다.
- 원장 MCP 서버에 닿지 못하는 것은 시작 실패가 아니다. 그동안 `metric_at_least` 조항은 `lookup_failed`다.
- 로그는 `contracts/common.md`의 형식이고 `service`는 `contract-check`다. 판정마다 `contract.checked`(`info`) 한 줄에 `call_id`, `tool`, `outcome`을 남긴다.

### 설정 검사가 검사에 관해 보는 것

`make check`의 설정 검사(`services/gateway/check_config.py`)가 운영 설정과 시험 설정에서 본다. "허용" 절의 항목에 더하는 것이다.

- `mcpGuardrails.processors`가 기준 설정과 같다(`allow` 말고는 같아야 한다는 항목에 든다).
- 아래 넷은 **기준 설정까지 함께 바꿔도** 막는다.
  - 처리기가 하나다.
  - 그 처리기의 `kind`가 `remote`, `failureMode`가 `failClosed`다.
  - `methods`가 `tools/call: request` 하나다.
  - `requestHeaders.allowed`가 비어 있지 않고 `authorization`이 없다(대소문자를 가리지 않는다).
- 검사 서비스의 주소(`host`)와 넘기는 값(`metadata`)은 기준 설정과 같은지만 본다. 기준 설정을 바꾸는 diff의 검토에서 본다.

### 게이트웨이를 붙여 확인한 것

agentgateway 1.8.1에 저장소의 설정을 걸고 확인했다. `services/gateway/tests/test_gateway.py`의 `integration` 시험이 가짜 검사 서비스로, 종단 시험이 진짜 검사 서비스로 본다. agentgateway를 올리면 다시 확인한다.

| 확인한 것 | 결과 |
|---|---|
| 검사 서비스가 받는 `mcp_request` | JSON-RPC의 `params` 객체다. `name`은 글자열, `arguments`는 객체다. 새 연결 방식(`server/discover`)의 클라이언트가 보낸 호출에는 `_meta`가 함께 온다. 검사 서비스는 `name`과 `arguments`만 읽는다 |
| 묻는 때 | `tools/call` 하나에 물음 하나다. 연결을 여는 요청과 도구 목록에는 묻지 않는다 |
| 같은 키가 두 번 든 입력 | 게이트웨이가 `params`를 읽어 **다시 써서** 넘긴다. 검사 서비스와 MCP 서버에 뒤의 값 하나만 간다. 검사가 본 값과 실행되는 값이 같다. 감사 기록의 `audit.arguments`도 그 값이다 |
| `params`의 `name`이 두 번 든 요청 | 게이트웨이가 읽지 못해 HTTP 500으로 끝낸다. 검사 서비스에 묻지 않고 MCP 서버에 넘기지 않는다 |
| JSON-RPC의 묶음 요청(배열) | 게이트웨이가 HTTP 400으로 받지 않는다. 묶음으로 검사를 건너뛰는 길이 없다 |
| `X-Tool-Call-Id` 헤더가 둘 | 검사 서비스의 `metadata_context.call_id`와 `require`가 같은 값(두 글자열의 **목록**)을 본다. 검사 서비스는 글자열이 아니라서 형식이 틀린 것으로 보고 넘기고(2번), `require`가 거부한다(HTTP 400, `reason: Authorization`). 두 값이 같아도 그렇다. 이때 감사 기록의 `audit.call_id`는 글자열의 목록이다. `audit-record.schema.json`은 실행되지 않은 호출 가운데 `reason: Authorization`과 `guardrail check failed`인 기록에서 이 꼴을 받는다(아래 "감사 기록") |
| 토큰에 없는 값 | `metadata_context`에서 그 키가 빠진 채로 온다 |
| 검사 서비스가 내려갔다 돌아옴 | 내려간 동안 모든 `tools/call`이 막히고, 돌아오면 게이트웨이를 다시 띄우지 않아도 통과한다 |
| 도는 동안 설정 파일의 `allow`를 그 자리에서 고침 | 게이트웨이는 다시 띄우지 않아도 1초 안에 새 규칙을 쓴다(손으로 확인. 아래 시험은 검사 서비스의 수정을 빼면 이체가 닿아 실패하는 것으로만 이것을 본다). 진짜 검사 서비스는 그때부터 모든 `tools/call`에 gRPC 오류로 답해, 새로 허용된 에이전트의 전용 신청도 계약이 없는 조회도 실행되지 않는다(`test_rules_changed_while_running_stop_every_tool_call`) |
| MCP 서버와 검사 서비스의 주소가 서로 바뀜 | 둘을 멈추고 반대 순서로 띄우면 Docker가 주소를 맞바꿔 준다. `config.dns.maxTtl: 0s`가 있으면 바로 다음 호출이 검사를 거쳐 원장에 닿는다(종단 시험 `test_gateway_follows_services_to_new_addresses`). 없으면 게이트웨이가 처음 이름을 푼 때부터 600초가 될 때까지 모든 호출이 `Connect: Connection refused`로 끝나고, 그 뒤 저절로 돌아온다(손으로 확인, T-069). 그동안 원장으로 갈 요청은 검사 서비스가 새로 받은 주소로 간다. 두 서비스의 포트가 달라(9101, 9103) 연결이 거절될 뿐이다 |
| 도구 이름의 다른 꼴 | 대상이 하나인 지금의 설정에서 게이트웨이는 도구 이름에 접두사를 붙이지 않고, 검사 서비스와 `allow`와 MCP 서버가 같은 글자열을 본다. 대상을 늘리거나 agentgateway를 올리면 이름에 대상의 접두사가 붙는지 다시 확인한다. 붙으면 검사 서비스가 계약이 없는 도구로 보고 넘긴다 |
| 검사 서비스가 내려간 동안 하네스를 거친 호출 | M2까지 하네스는 `call_failed`로 다루었다. M3부터(T-088) `boundary_denied`이고, 모델에게 가는 고정 문구는 `contracts/harness/README.md`의 "경계가 거부한 호출의 글"을 따른다("지금은 확인할 수 없어 접수되지 않았다…"). 실행은 끝까지 간다. 감사 기록은 `guardrail check failed`다. 종단 시험 `evals/e2e/contract/test_contract_check_edges.py`의 `test_question_goes_on_while_the_check_is_down`이 실행이 끝까지 가는 것, 감사 기록, 모델에게 간 고정 문구를 본다 |
| 진짜 검사 서비스가 거부한 전용 신청 | 부른 쪽이 "거부의 글"을 도구의 오류 결과로 받는다. 판정 기록에 `violation` 한 줄이 남고 원장 MCP 서버에는 잔액의 조회만 닿는다. 허용되지 않은 에이전트의 같은 신청은 M2까지 `contract.deferred` 로그만 남기고 `reason: Authorization`으로 거부됐다. M3부터는 검사 서비스가 `control_denied not_allowed`로 스스로 거부한다(아래 "게이트웨이를 붙여 확인한 것 (M3)") |
| 하네스에서 게이트웨이와 원장 MCP 서버를 거친 `query_budget_metric` | 정의에 그 도구를 넣은 임시 사본으로 한 번 확인했다. 결과가 `ok`로 돌아오고 감사 기록은 허용, 성공이다. `expense-agent`의 정의에는 T-046이 넣었고, 그 뒤로 `evals/e2e/context/`의 종단 시험이 이 길을 지난다 |

## 정책의 검사와 통제 선언 (M3부터)

M3에서 전용 신청이 진짜 쓰기 도구가 되면서 검사 서비스가 하는 일이 셋 늘어난다. 정책에 묻는다. 통제 선언에 든 도구는 넘기지 않고 스스로 거부한다. 판정 기록에 정책의 판정과 본 값을 남긴다. T-094가 구현했고 기준 설정(`reference-config.yaml`)도 이 판이다. 통제 선언에 없는 도구에는 위의 "행동 계약의 검사"가 그대로 맞다. 이유는 `docs/decisions/ADR-T083-05-policy-engine-and-control-declaration.md`에, 정책의 약속은 `contracts/policy/README.md`에 있다.

### 요청에 더 싣는 것

| 헤더 | 값 | 만드는 곳 |
|---|---|---|
| `X-Tool-Step-Id` | 접수 키(UUID). LangGraph가 도구 단계마다 정하는 id다. 같은 단계를 재개해 다시 부르면 같은 값이고, 모델이 새로 낸 호출이면 다른 값이다 | 하네스. 모든 도구 호출에 보낸다 |

- 게이트웨이는 이 헤더를 MCP 서버에 그대로 넘긴다(1.8.1에서 확인). 감사 기록에는 `audit.step_id`로, 검사 서비스에는 `metadata_context.step_id`로 간다. 헤더가 없으면 두 자리에서 필드가 빠지고 호출은 그대로 간다.
- 게이트웨이의 `require`는 이 헤더를 보지 않는다. 직접 부르는 M1, M2의 시험이 보내지 않기 때문이다. 있어야 하는 도구는 통제 선언이 정하고 검사 서비스가 본다.
- **게이트웨이는 도구 토큰을 MCP 서버에 그대로 넘긴다**(`backendAuth`의 `passthrough`). "요청에 싣는 것"의 마지막 줄("넘기지 않아도 되고, MCP 서버는 신원을 쓰지 않는다")은 M3에서 바뀐다. 원장 MCP 서버는 넘겨받은 토큰을 스스로 다시 검증해 신청한 사람을 읽는다(`contracts/tools/README.md`의 "신원을 쓰는 도구").
- 이 값은 모델이 채우는 입력에 없다. 모델이 같은 입력으로 두 번 신청하면 두 신청이고, 하네스가 같은 단계를 다시 실행하면 한 신청이다.

### 판정의 순서

통제 선언에 **없는** 도구는 위의 순서(1~4) 그대로다. 통제 선언에 **있는** 도구(지금은 `request_budget_transfer`)의 호출은 아래 순서로 보고, 어느 단계에서도 "통과로 넘기기"를 하지 않는다.

| 순서 | 보는 것 | 걸리면 | 거부의 글 | 판정 기록의 `outcome` |
|---|---|---|---|---|
| 1 | `metadata_context`의 다섯 값과 `step_id`가 있고 형식이 맞는다. 단계 2부터 `roles`, `owns`가 둘 다 없거나, 둘 다 있고 그 형식도 맞는다("역할과 부서를 싣는 길") | 거부 | `control_denied identity` | 기록 없음. `control.denied`(`warning`) 로그 |
| 2 | 그 에이전트에게 그 도구를 허용하는 `allow` 규칙이 있다 | 거부 | `control_denied not_allowed` | 기록 없음. `control.denied` 로그 |
| 3 | 정책이 허용한다 | 거부 | `policy_denied <사유>` | `denied` |
| | 정책의 판정을 받지 못했다. 단계 2부터 `roles`, `owns`가 실려 왔는데 판정에 쓴 자료가 `token`이 아닌 것도 든다 | 거부 | `policy_unchecked <사유>` | `unchecked` |
| 4 | 계약의 조항을 목록의 순서대로 본다 | 거부 | `contract_violation …`, `contract_unchecked …` (위와 같다) | `violation`, `unchecked` |
| 5 | 판정 기록을 쓰고 디스크까지 내린다 | 거부 | `contract_unchecked record_failed` | 기록 없음 |
| 6 | 통과 | | | `pass` |

- **넘기지 않는 까닭.** M2에서는 허용되지 않아 보이는 호출을 통과로 답하고 게이트웨이의 `allow`가 거부하게 했다. 두 서비스가 다른 규칙을 보게 되면(파일을 바꿔치기한 뒤 한쪽만 다시 띄움. 위 "남는 틈") 검사 없이 실행되는 호출이 생긴다. 조회뿐일 때는 받아들였다. 선언된 도구는 **두 서비스가 모두 허용해야** 실행된다. 검사 서비스가 허용하지 않으면 여기서 거부되고, 게이트웨이가 허용하지 않으면 `allow`가 거부한다.
- 1번과 2번의 글에는 원장의 사정이 없다. 정책에 묻지 않고 계약도 계산하지 않고 원장에도 묻지 않는다. 그래서 허용되지 않은 에이전트가 거부의 글로 알 수 있는 것은 M2와 같이 없다. 다만 감사 기록의 `reason`은 `Authorization`이 아니라 `MCP`가 된다(검사가 먼저 돌기 때문이다). 허용 목록의 거부인지는 글의 `control_denied not_allowed`로 읽는다(아래 "감사 기록 읽기").
- 3번이 4번보다 먼저다. 권한이 없는 사람이 신청액을 바꿔 가며 거부의 글로 남의 칸의 잔액을 좁혀 아는 길을 막는다. 정책이 거부한 호출에는 계약을 계산하지 않고 원장에 묻지 않는다.
- 정책에 넣는 물음은 `contracts/policy/input.schema.json`의 `request`다. `subject.id`는 `metadata_context.user`, `agent`는 `metadata_context.agent`, `arguments`는 도구 호출의 것 그대로다.
- 정책을 기다리는 시간은 1초이고 판정 전체의 5초에 든다. 값을 묻는 4초와 합쳐 5초다(`contracts/common.md`의 "시간 제한").
- 3번의 사유는 `not_requester`, `over_limit`, `not_permitted`이고, 받지 못한 판정의 사유는 `policy_unavailable`, `policy_timeout`, `policy_invalid`다.
- 검사 서비스는 시작할 때 통제 선언을 읽는다(`CONTROLS_FILE`). 읽지 못하거나, 형식이 틀렸거나, 선언된 도구의 계약이 패키지에 없으면 **뜨지 않는다**. 거꾸로 패키지에 행동 계약이 있는 도구가 선언에 없어도 뜨지 않는다. 그래서 계약이 걸린 도구는 모두 위 표의 순서로 보이고, 위 "판정의 순서"의 2번과 3번(계약이 있는 도구를 통과로 넘기기)에 걸리는 호출은 이제 없다. `CONTROLS_FILE`이나 `POLICY_URL`이 없거나 틀려도 같다(`config.invalid`). 그러면 게이트웨이가 모든 도구 호출을 막는다(`failClosed`). 시작할 때 OPA에 닿는지는 보지 않는다. OPA가 없으면 선언된 도구의 호출만 `policy_unchecked`로 거부되고 조회는 된다.

### 판정 기록에 더하는 것

`contract-decision.schema.json`에 선택 항목을 더했다. M2의 기록은 그대로 맞는다.

| 항목 | 내용 |
|---|---|
| `step_id` | 접수 키. 통제 선언에 든 도구의 기록에만 있다 |
| `policy` | 정책의 판정. `outcome`(`allow`, `deny`, `unchecked`), 거부나 받지 못한 사유, 자료의 판(`data_version`) |
| `outcome`의 `denied` | 정책이 거부했다. `clauses`는 빈 목록이고 `lookups`는 0이다 |
| 조항의 `observed` | `metric_at_least`를 보느라 원장에서 읽은 값(정수). 판정의 근거다. 읽지 못했으면 없다 |

새 항목이 든 기록의 예(통과, 정책의 거부, 판정을 받지 못함)는 스키마의 `examples` 뒤쪽 셋이다. `evals/`의 읽는 코드(`aiagenthub_evals.decisions`)가 그 예를 그대로 읽는다. 예의 `data_version`은 저장소의 정책 자료(`packages/policy/data/`)에서 OPA가 계산한 값(`b17ab522cdc281da8768f38cf9bf25c2c2797b4f9ac10b972cbdf8ab73fd4f29`)이다. 자료를 고치면 달라진다.

- 정책의 판정을 받지 못한 기록은 `outcome`이 `unchecked`이고 `policy.outcome`이 `unchecked`이며 `clauses`가 빈 목록이다. `reason`(`internal_error`)과는 다른 자리다.
- **`observed`를 넣으면 판정 기록에 원장의 값이 남는다.** M2에서는 넣지 않았다(`docs/architecture/m2.md` 8절의 "판정의 근거가 된 값의 기록"). 전용 신청에서는 감사가 "그때 얼마가 있었기에 통과시켰는가"를 답해야 한다(AC-M3-14). 판정 기록의 파일을 읽을 수 있는 사람은 신청마다 보내는 칸의 값을 알게 된다. 거부의 글에는 여전히 값을 넣지 않는다.
- 접수 도구도 같은 값을 스스로 한 번 더 읽어 신청 줄에 적는다(`available_at_intake`). 두 값은 읽은 때가 달라 다를 수 있다. 승인권자에게 보이는 것은 신청 줄의 값이다.
- 기록이 없는 거부가 있다. 검사 서비스가 뜨지 않았거나 내려가 있을 때(`guardrail check failed`), 판정 기록을 쓰지 못했을 때(`record_failed`), 위 표의 1번과 2번이다. 이런 호출의 흔적은 게이트웨이의 감사 기록과 검사 서비스의 로그에 있다. `docs/prd/prd-m3.md`의 AC-M3-07이 "판정 기록마다 조항의 id와 판이 있다"고 한 것은 **남은 기록마다**로 읽는다.

### 감사 기록 읽기

"감사 기록"의 읽기 표에서 `error`가 `mcp: mcpGuardrails rejected:`로 시작하는 줄을 M3부터 아래처럼 가린다. 모두 "거부, 실행 안 됨"이다.

| `mcp: mcpGuardrails rejected: ` 뒤의 글 | 뜻 | PRD의 말 |
|---|---|---|
| `control_denied not_allowed` | 그 에이전트에게 허용되지 않은 도구다(통제 선언에 든 도구일 때) | 허용 목록의 거부 |
| `control_denied identity` | 신원이나 접수 키가 없거나 형식이 틀렸다. 실려 온 역할이나 부서의 형식이 틀렸거나 둘 가운데 하나만 실려 왔다(단계 2) | 허용 목록의 거부 |
| `policy_denied`로 시작 | 정책이 거부했다. 사유가 이어진다 | 정책의 거부 |
| `policy_unchecked`로 시작 | 정책의 판정을 받지 못했다 | 판정을 받지 못함 |
| `contract_violation`으로 시작 | 계약 위반 | 행동 계약의 거부 |
| `contract_unchecked`로 시작 | 계약을 검사하지 못했다 | 판정을 받지 못함 |
| `guardrail check failed` | 검사 서비스가 답하지 못했다 | 판정을 받지 못함 |

- 통제 선언에 없는 도구의 허용 목록 거부는 M1처럼 `reason: Authorization`이다. **AC-08은 이것으로 본다.** 시연 에이전트의 신원으로 `approve_transfer_request`를 부른다. 게이트웨이 뒤에 그런 도구는 없고 허용 규칙에도 없다. HTTP 400, `reason: Authorization`으로 거부되고 MCP 서버에 닿지 않는 것을 확인했다(`docs/architecture/m3.md` 10절). 승인이나 실행을 뜻하는 이름을 모델이 불러도 경계에서 거부되는지(AC-M3-06)도 같은 호출로 본다.
- 실행 하나의 전용 신청이 `localRateLimit`의 값을 넘으면 그 호출은 도구의 오류 결과 `rate limit exceeded (retry after …s; limit 5, remaining 0)`로 끝나고 감사 기록은 `reason: RateLimit`, `error: mcp: rate limit exceeded`, HTTP 200이다. MCP 서버에 닿지 않았고 검사 서비스에도 묻지 않았다. 읽는 쪽은 `reason`이 `RateLimit`인 줄을 "거부, 실행 안 됨"으로 읽는다(아래 "감사 기록"의 읽기 표 첫 줄).
- **수를 넘겨 막힌 줄에는 `audit.method`, `audit.tool`, `audit.arguments`가 없다**(1.8.1에서 확인). 게이트웨이가 이 필드를 채우기 전에 세기 때문이다. 이 까닭은 1.8.1의 소스에서 읽었고 돌려 보지는 않았다. `localRateLimit`은 HTTP 요청의 정책 단계에서 걸리고, 도구의 이름과 입력은 그 뒤에 `crates/agentgateway/src/mcp/session.rs`가 기록에 싣는다. agentgateway를 올리면 이 순서도 다시 본다. 신원의 네 값과 `audit.call_id`, `audit.step_id`, `trace.id`는 있다. 그래서 "고르기"가 `reason`이 `RateLimit`인 줄도 감사 기록으로 고른다. 수를 세는 도구는 `request_budget_transfer` 하나뿐이라 어느 도구의 호출이었는지는 기준 설정의 조건으로 안다. `audit-record.schema.json`의 셋째 꼴이 이 줄이다.
- **입력의 형식이 틀린 금액은 정책의 거부로 남는다.** 재무 담당이 `amount`를 글자열(`"1000"`)이나 `true`로 보내면 답과 기록이 `policy_denied not_permitted`다. 권한이 없어서가 아니라 정책이 금액을 수인지부터 보고 아니면 기본값으로 거부하기 때문이다(`contracts/policy/README.md`의 "규칙"). 정책이 계약과 MCP 서버의 입력 검증보다 먼저라 그렇다. 닫히는 쪽이고 접수되지 않는다. 감사에서 이 사유를 "권한 없는 사람의 신청"으로만 읽지 않는다.
- **금액은 게이트웨이가 넘긴 뒤의 값으로 본다.** agentgateway 1.8.1은 도구 입력의 수를 배정밀도 실수로 읽은 뒤에 검사 서비스와 MCP 서버에 넘긴다. `amount`를 글 그대로 `2999999.9999999999999999999`나 `3000000.0000000000000000001`로 보내면 둘 다 3,000,000으로 판정되고 3,000,000으로 접수된다. 판정한 값과 접수된 값이 같아 통제가 뚫리지는 않는다. 정수가 아닌 금액을 받지 않는다는 검사 서비스의 약속(`services/gateway/contract-check/README.md`)은 배정밀도로 읽어도 정수가 아닌 값(`0.5`, `2999999.5`)에서만 게이트웨이를 거쳐 성립한다. 종단 시험 `evals/e2e/contract/test_contract_check_edges.py`가 본다(T-113).
- `audit.step_id`는 접수 키다. 헤더가 없으면 없고, 헤더가 둘 이상이면 글자열의 목록이다. 목록은 접수 키로 쓰지 않는다. 통제 선언에 든 도구라면 검사 서비스가 `control_denied identity`로 거부한다.
- 접수된 신청은 감사 기록에서 "허용, 성공"이다. **그 뒤의 승인과 실행은 게이트웨이의 감사 기록에 없다.** 게이트웨이를 지나지 않기 때문이다. 신청 번호로 잇는 방법은 `contracts/approvals/README.md`의 "기록을 잇는 방법"에 있다.
- "기록을 쓰지 못해도 호출을 막지 않는다"는 게이트웨이의 감사 기록에 대한 것이고 M3에서도 그대로다. agentgateway는 기록을 호출이 끝난 뒤에 쓴다. 쓰기 도구에서 실행 앞에 남기고 실패하면 막는 기록은 검사 서비스의 판정 기록(접수 앞)과 승인 창구의 기록(실행 앞)이다(ADR-T083-07).

### 설정 검사가 더 보는 것 (M3부터)

`services/gateway/check_config.py`가 운영 설정과 시험 설정에서 아래를 더 본다(T-094). 3, 4, 6번은 기준 설정까지 함께 바꿔도 막는다. 4번은 정책이 있는지까지가 그렇고, 값은 기준 설정과 견준다.

1. `mcp.policies.backendAuth`가 `passthrough`다.
2. `mcp.targets`가 하나이고 이름이 `expense-ledger`다. 대상을 늘리면 도구 토큰이 그 서버에도 가므로 이 검사를 고치는 PR이 `security-reviewer` 검토를 받는다.
3. `retry` 정책이 어디에도 없다. 쓰기 도구의 호출이 다시 보내지면 안 된다. 설정의 어느 깊이에서든 키 `retry`와 `retries`를 찾는다.
4. `localRateLimit`의 조건과 값이 기준 설정과 같다.
5. 운영 설정의 `allow`에 든 에이전트와 도구는 기준 설정의 것과 같다. "운영 설정에 `request_budget_transfer`가 없다"를 보던 M2의 검사는 뺀다. 시험용 에이전트(`expense-tester`)는 시험 설정에만 있다는 검사는 그대로 둔다.
6. `audit.step_id`와 검사 서비스에 넘기는 `step_id`가 있고 값이 `request.headers["x-tool-step-id"]`다.

### 게이트웨이를 붙여 확인한 것 (M3)

agentgateway 1.8.1에 **기준 설정 그대로**(주소 둘만 바꾼 사본)를 걸고 확인했다. `services/gateway/tests/test_gateway.py`의 `integration` 시험이 본다. agentgateway를 올리면 다시 확인한다.

| 확인한 것 | 결과 |
|---|---|
| 시연 에이전트의 `approve_transfer_request` | HTTP 400, `reason: Authorization`, `error: mcp: authorization denied for tool: approve_transfer_request`. 가짜 MCP 서버에 그 이름의 도구를 두어도 닿지 않는다. 검사 서비스에는 먼저 오고(통제 선언에 없는 도구라 통과로 답한다) 허용 규칙이 막는다 |
| 시연 에이전트의 전용 신청과 신청 조회 | 검사 서비스가 통과로 답하면 MCP 서버에 닿는다. `get_transfer_requests`에는 수의 제한이 걸리지 않는다 |
| `localRateLimit`과 검사의 순서 | **수를 세는 것이 `mcpGuardrails`보다 먼저다.** 수를 넘긴 호출은 검사 서비스에 오지 않는다. 그래서 그 호출에는 판정 기록도 `control.denied` 로그도 없다 |
| 거부된 신청 | 센다. 검사 서비스가 거부한 신청(`policy_denied` 등) 다섯 뒤의 여섯째는 통과할 신청이어도 `RateLimit`이다. 허용 규칙이 거부한 에이전트의 신청도 센다 |
| 통의 열쇠 | `jwt.run_id`다. 같은 실행이면 세션이나 사용자가 달라도 같은 통이다(실행 id는 진입 API가 서명한 값이라 부르는 쪽이 고르지 못한다). 다른 실행은 처음부터 센다. 같은 실행의 조회는 수를 넘긴 뒤에도 된다 |
| 게이트웨이를 다시 띄움 | 통이 메모리에 있어 처음부터 센다(ADR-T083-06이 받아들인 것) |
| 실패한 전용 신청 | 도구의 오류 결과나 응답 헤더를 기다리다 끊긴 호출을 게이트웨이가 다시 보내지 않는다. MCP 서버는 한 번만 받는다 |
| `X-Tool-Step-Id` | 검사 서비스의 `metadata_context.step_id`와 감사 기록의 `audit.step_id`에 같은 값으로 간다. 헤더가 없으면 두 자리에서 빠지고 게이트웨이는 막지 않는다. 헤더가 둘이면 두 자리 모두 글자열의 목록이다(두 값이 같아도). `require`는 이 값을 보지 않으므로 막는 것은 검사 서비스다 |
| 통제 선언에 든 도구를 허용되지 않은 에이전트가 부름 | 진짜 검사 서비스가 `control_denied not_allowed`로 스스로 거부한다. 감사 기록은 `reason: MCP`다. M2까지는 `contract.deferred` 로그를 남기고 `reason: Authorization`이었다 |

통의 열쇠를 `jwt.sid`(세션)로 바꾸는 것을 구현하면서 따져 보았고 `jwt.run_id`로 두었다. ADR-T083-06의 상한은 "실행 하나"에 거는 것이고, 재개된 실행은 같은 접수 키를 다시 보내 새 신청을 만들지 않는다. 세션으로 묶으면 긴 대화에서 정당한 신청이 막히고, 실행을 새로 여는 것을 막지도 못한다(세션도 새로 열 수 있다). 사람 한 명이 낼 수 있는 신청의 수를 묶는 것은 이 정책의 일이 아니다.

## 역할과 부서를 싣는 길 (M3 단계 2부터)

단계 2에서 사용자의 역할과 책임지는 부서는 정책의 자료가 아니라 로그인 토큰에서 온다(`contracts/identity/README.md`). 신청을 판정하는 검사 서비스는 도구 토큰만 본다. 그래서 진입 API가 두 값을 도구 토큰의 선택 클레임에 옮겨 싣고, 게이트웨이가 검사 서비스에 넘기고, 검사 서비스가 정책의 물음에 넣는다. 이유는 `docs/decisions/ADR-T104-01-login-token-and-session-owner.md`에 있다. 구현은 T-105(진입 API)와 T-106(게이트웨이, 검사 서비스)이 한다. 기준 설정의 바뀔 판은 T-106이 제자리로 옮기기 전까지 `contracts/pending/gateway/`에 있다.

| 자리 | 하는 일 |
|---|---|
| 진입 API | 로그인 토큰의 `aiagenthub_roles`, `aiagenthub_owns`를 도구 토큰의 `roles`, `owns`에 옮긴다(`token.schema.json`). 값을 고치거나 고르지 않는다. `oidc`에서는 옮길 값이 없어도 두 클레임을 빈 목록으로 싣는다 |
| 게이트웨이 | `mcpGuardrails`의 `metadata`에 `roles: jwt.roles`, `owns: jwt.owns`를 더해 검사 서비스에 넘긴다. 형식은 보지 않는다 |
| 검사 서비스 | `metadata_context`의 `roles`, `owns`를 형식을 본 뒤 정책의 물음의 `subject.roles`, `subject.owns`에 넣는다. 두 값이 실려 왔으면 정책의 답의 `identity_source`가 `token`인지 본다 |
| 원장 MCP 서버 | 두 클레임이 든 토큰을 받는다. 읽지는 않는다 |
| 정책 | 자료의 `identity_source`가 `token`이면 물음의 값으로 판정한다. `policy_data`이면 읽지 않는다. 어느 쪽이었는지를 판정에 함께 돌려준다(`contracts/policy/README.md`) |

**진입 API가 싣는 때**

1. `IDENTITY_MODE`가 `header`이면 두 클레임을 싣지 않는다. 도구 토큰은 지금과 글자까지 같은 꼴이다. **`oidc`이면 두 클레임을 언제나 둘 다 싣는다.** 아래 2~4번은 그 값을 정한다. 값이 없으면 클레임을 빼지 않고 빈 목록(`[]`)을 싣는다. 두 클레임이 있다는 것이 "로그인 토큰의 신원으로 낸 토큰"이라는 표시다(ADR-T120-01).
2. `oidc`이고 실행을 시작한 요청(세션 만들기, 후속 질문, 재개)을 보낸 사람이 **그 실행의 사용자(`app.runs.subject`)와 같으면** 그 요청의 로그인 토큰에서 읽은 값을 싣는다. 로그인 토큰에 클레임이 없으면(Keycloak은 빈 것을 싣지 않는다) 빈 목록이다.
3. 재개를 요청한 사람이 실행의 사용자와 다르면(운영자의 재개) 둘 다 빈 목록이다(ADR-0017). 운영자의 역할도 소유자의 역할도 싣지 않는다.
4. **로그인 토큰의 `exp`가 지난 뒤에 내는 도구 토큰에는 둘 다 빈 목록을 싣는다.** 하네스는 도구를 부를 때마다 `tool_token()`으로 새 토큰을 받는다. 진입 API는 그때마다 지금 시각을 그 실행을 시작한 로그인 토큰의 `exp`와 견준다. 긴 실행이 역할을 끝없이 들고 있지 못하게 한다.
5. 값은 실행이 도는 동안 진입 API의 메모리에만 둔다. DB, 체크포인트, 이벤트, 스팬, 로그에 넣지 않는다. 프로세스가 죽으면 사라지고, 재개가 2번이나 3번으로 다시 정한다. **질문할 때의 역할을 저장해 두었다 쓰는 길이 없다.**

**다섯 경우가 갈리는 곳.** 전용 신청 하나를 검사 서비스가 어떻게 답하는지다.

| 경우 | 도구 토큰의 `roles`, `owns` | 자료가 `token`(맞는 짝) | 자료가 `policy_data` |
|---|---|---|---|
| 역할이 있는 사람 | 로그인 토큰의 값. 빈 쪽은 `[]` | 정책의 판정대로 | `policy_unchecked policy_invalid` |
| 역할을 모두 뺀 사람 | `[]`와 로그인 토큰의 부서(없으면 `[]`) | `policy_denied not_requester` | `policy_unchecked policy_invalid` |
| 운영자가 재개한 실행 | `[]`, `[]` | `policy_denied not_requester` | `policy_unchecked policy_invalid` |
| 로그인 토큰의 `exp`가 지난 뒤의 도구 토큰 | `[]`, `[]` | `policy_denied not_requester` | `policy_unchecked policy_invalid` |
| 단계 1의 `header` | 둘 다 없다 | `policy_denied not_requester`(지금과 같다. 맞는 짝이 아니고 닫힌다) | 자료의 사용자로 판정한다(지금과 같다) |

- 앞의 넷에서 검사 서비스가 견주게 하는 것은 역할의 값이 아니라 클레임의 유무다. 빈 목록을 "없음"으로 바꾸거나 빼면 뒤의 세 경우가 견주기를 건너뛰고 권한이 넓어진다. 진입 API, 게이트웨이, 검사 서비스 어디에서도 빈 목록을 없는 것으로 다루지 않는다. 게이트웨이는 빈 목록을 그대로 넘긴다(`docs/spikes/stage-two-check.md`에서 확인했다).
- 역할을 뺀 사람의 역할이 도구 경계에서 사는 시간은 길어야 로그인 토큰의 수명(300초)에 도구 토큰의 수명(300초)을 더한 것이다. 받아들인 위험이다(ADR-T104-01).
- 4번 때문에 300초를 넘겨 도는 실행이 그 뒤에 낸 전용 신청은 재무 담당자의 것이어도 `policy_denied not_requester`가 된다. 조회는 이어진다. 사용자가 다시 요청하면 새 토큰으로 된다. 시연의 실행은 수십 초 안에 끝난다.
- `sub`는 지금처럼 `app.runs.subject`다. `oidc`에서 그 값은 로그인 토큰의 `preferred_username`이고 요청의 본문이나 헤더에서 오지 않는다(AC-M3-24).

**검사 서비스가 보는 형식**

게이트웨이는 두 클레임을 형까지 그대로 넘긴다. 목록이 아닌 값, 수, `null`, 40개짜리 목록, 300자 이름이 모두 그대로 온다(확인했다. `docs/spikes/stage-two-check.md`). 서명 키는 진입 API만 가지므로 정상 흐름에서는 계약의 꼴만 오지만, 검사 서비스는 게이트웨이가 보았다고 믿지 않는다.

- 두 키가 모두 없으면 물음에 넣지 않는다. 단계 1의 토큰이다. 정책의 답의 `identity_source`를 견주지 않는다.
- **두 키 가운데 하나만 있으면 형식이 틀린 것이다.** 진입 API는 둘을 함께 싣거나 함께 뺀다. 아래의 형식이 틀린 때와 같이 `control_denied identity`다.
- 두 키가 있으면 빈 목록이어도 물음에 그대로 넣고, 정책의 답의 `identity_source`가 `token`이 아니면 `policy_unchecked policy_invalid`로 거부한다. `allow`를 보기 전에 본다(`contracts/policy/README.md`의 "자료의 방식을 확인하기").
- 키가 있으면 `contracts/policy/input.schema.json`의 `subject.roles`, `subject.owns`의 형식이어야 한다(목록, 상한, 이름의 형식). **맞지 않으면 통제 선언에 든 도구의 호출은 `control_denied identity`로 거부한다.** 정책에 묻지 않는다. 맞는 것만 골라 넣지 않는다. 순서는 "판정의 순서"(M3)의 1번이다. 신원의 다섯 값과 접수 키를 보는 자리에서 함께 본다.
- 통제 선언에 없는 도구(조회)의 호출에서는 두 값을 보지 않는다. 쓰지 않기 때문이다.
- 판정 기록에 역할과 부서를 적지 않는다. 정책의 판정(`policy.outcome`, 사유, 자료의 판)은 지금처럼 남는다. 감사 기록(`accessLog`)에도 더하지 않는다.
- 검사 서비스에는 방식을 고르는 설정이 없다. 받은 토큰에 두 클레임이 있는지로 안다. 단계 1의 구성에서는 토큰에 두 클레임이 없고 자료가 `policy_data`라 달라지는 것이 없다.

**설정 검사가 더 보는 것**

기준 설정이 바뀌는 PR(T-106)이 `services/gateway/check_config.py`에 더한다. 기준 설정까지 함께 바꿔도 막는다.

7. 검사 서비스에 넘기는 `roles`와 `owns`가 있고 값이 `jwt.roles`, `jwt.owns`다. 헤더나 도구의 입력에서 읽는 식이 아니다.
8. `require`와 `allow` 규칙에 `jwt.roles`, `jwt.owns`가 나오지 않는다. 역할로 허용을 가르는 것은 정책의 일이고, 허용 규칙의 모양을 검사 서비스가 읽는다.

### 한 세션의 토큰은 한 사람의 것이다

상태 도구(`get_transfer_requests`)는 토큰의 `sid`만으로 그 세션에서 접수된 신청을 읽는다(`contracts/tools/README.md`). 같은 세션에 사용자만 다른 토큰이 있으면 그 토큰으로도 읽힌다. 세션과 사용자를 묶는 것은 진입 API의 일이다.

- **`oidc`에서 진입 API는 한 세션의 도구 토큰을 그 세션의 소유자의 이름으로만 낸다.** 후속 질문은 소유자만 보내고, 운영자가 재개한 실행도 소유자의 이름으로 나간다(`contracts/identity/README.md`의 "세션의 소유자"). 그래서 한 세션의 모든 토큰의 `sub`가 같다.
- `header`에서는 이 묶음이 없다. 세션 id를 아는 누구나 다른 이름으로 후속 질문을 보낼 수 있고, 그 실행의 상태 도구는 앞사람이 낸 신청을 읽는다. 단계 1의 한계다(`docs/architecture/m3.md` 6절의 "남는 위험").
- 원장 MCP 서버는 이 묶음을 스스로 보지 않는다. 신청 줄에는 신청한 사람이 있지만 상태 도구가 그것으로 거르면, 운영자가 재개한 실행(같은 이름)과 차이가 없고 `header`의 시험이 깨질 뿐이다.

### 도구 토큰의 수명을 받는 쪽에서도 본다

발급하는 쪽의 약속(`exp`는 `iat` + 300초)을 받는 쪽이 믿기만 하지 않는다(ADR-T104-03).

- **원장 MCP 서버**는 넘겨받은 토큰에서 `exp - iat`가 300 이하이고 `iat`가 지금보다 60초 넘게 앞서지 않은지 본다. 아니면 서명이 맞아도 받지 않는다(`contracts/tools/README.md`의 "신원을 읽는 방법"). T-107이 넣는다.
- 게이트웨이(agentgateway)는 `exp`만 본다. 설정으로 수명의 상한을 걸 길을 찾지 못했다. 그래서 신원을 읽지 않는 조회 도구의 호출에는 이 확인이 없다. 서명 키가 새지 않는 한 그런 토큰은 생기지 않는다.

### 도구 토큰의 키를 다시 만들 때

`docs/prd/m2-retro.md` 6절이 미룬 것이다. 단계 2에서도 도구 토큰의 발급자, 대상, 알고리즘, 키를 두는 곳은 그대로다(`contracts/common.md`의 "서명 키").

- **유효한 키는 한 번에 하나다.** `jwks.json`에 키를 둘 두어 겹치는 기간을 만들지 않는다. 토큰의 수명이 300초이고 실행은 재개할 수 있어서, 잠깐 멈추는 쪽이 절차가 짧다.
- **다시 만든 키에는 새 이름(`kid`)을 준다.** `k1` 다음은 `k2`다. `TOOL_TOKEN_KEY_ID`와 `jwks.json`의 `kid`를 함께 바꾼다. 받는 쪽은 모르는 `kid`를 서명이 틀린 것과 같은 거부로 다루고, 로그와 감사 기록에서 "옛 키의 토큰"과 "틀린 서명"이 갈린다. 같은 이름으로 다시 만들면 다시 띄우지 않은 프로세스가 어느 쪽인지 알 수 없다.
- **키를 읽는 세 프로세스를 함께 다시 띄운다.** `runtime`(개인 키), `gateway`와 `expense-ledger`(공개 키)다. `runtime`과 `expense-ledger`는 시작할 때 한 번 읽는다. 게이트웨이는 도는 동안에도 다시 읽는다. 붙여 둔 `jwks.json`을 그 자리에서 고치니 5초 뒤의 호출이 새 키로 검증됐다(agentgateway 1.8.1, T-108). 파일을 바꿔치기하면 붙여 둔 컨테이너는 옛 파일을 본다. 어느 쪽인지에 기대지 않고 함께 다시 띄운다. 하나라도 빠지면 닫히는 쪽으로 틀린다. `runtime`만 옛 키면 모든 도구 호출이, `expense-ledger`만 옛 키면 접수와 상태 읽기가 거부된다.
- 다시 띄우는 사이에 돌던 실행은 도구 호출이 거부되어 실패로 끝나거나 중단된다. 재개하면 새 키의 토큰으로 이어진다. 접수 키가 같아 신청이 둘이 되지 않는다.
- 옛 키로 낸 토큰은 받는 쪽을 다시 띄운 때부터 쓸 수 없다. 300초를 기다릴 것이 없다.
- 명령은 `infra/tools/new_tool_key.sh`다(`infra/README.md`의 "비밀"). 셋을 먼저 지우고 키를 바꾼 뒤 띄운다. 구성 시험이 키를 바꾼 뒤의 신청과 승인을 본다.

## 감사 기록

게이트웨이의 표준 출력(JSON 한 줄이 기록 하나)을 파일로도 이어 쓴다. 파일은 게이트웨이를 다시 띄워도 남는다. 경로는 `AUDIT_LOG_PATH`다. 줄은 `\n`으로만 나눈다. 입력에 든 U+2028 같은 글자가 그대로 남으므로 파이썬의 `splitlines()`를 쓰면 기록이 쪼개진다.

**고르기.** `scope`가 `request`이고, `audit.method`가 `tools/call`이거나 `reason`이 `JwtAuth` 또는 `RateLimit`(M3부터)인 줄이 감사 기록이다. 나머지(`initialize`, `tools/list` 등)는 연결 기록이다.

**읽기.** 위에서부터 처음 맞는 줄을 따른다.

| 조건 | 허용 여부 | 성공 여부 |
|---|---|---|
| `reason`이 `JwtAuth`, `Authorization`, `RateLimit`(M3부터. 실행 하나의 전용 신청이 수를 넘었다) | 거부 | 실행 안 됨 |
| `error`가 `mcp: mcpGuardrails rejected:`로 시작한다 | 거부 (정책과 행동 계약의 검사) | 실행 안 됨 |
| `reason`이 `DownstreamDisconnect` | 허용 | 알 수 없음. 하네스가 결과를 받기 전에 끊겼다 |
| 그 밖의 `reason`이 있음 | 허용 | 실패 |
| `audit.is_error`가 `true` | 허용 | 실패 (도구가 오류를 돌려줌) |
| `audit.is_error`가 `false` | 허용 | 성공 |
| 그 밖 | 허용 | 알 수 없음 |

- 행동 계약의 검사가 막은 호출은 `reason`이 `MCP`라서, 위의 둘째 줄이 없으면 "허용, 실패"로 읽힌다. 실제로는 MCP 서버에 닿지 않았다. 허용 목록의 거부(`reason: Authorization`)와는 `reason`으로 구별된다. 계약을 어긴 것인지 검사하지 못한 것인지는 `error`의 나머지 글로 가린다(위 "행동 계약의 검사"의 "거부의 글").
- 게이트웨이가 MCP 서버를 기다리다 끊은 호출은 끊긴 구간에 따라 "그 밖의 `reason`"(실패)이나 "그 밖"(알 수 없음)으로 읽힌다. 둘 다 도구가 실행됐을 수 있다. `error`의 글로 가려낸다(위의 "시간 제한").
- 트레이스의 도구 호출과는 `audit.call_id` = `aiagenthub.call_id`로 잇는다. 호출마다 새 값이라 한 건만 나온다. 재개 뒤에 다시 부른 호출은 값이 다르다.
- `X-Tool-Call-Id` 헤더를 둘 이상 보낸 호출의 `audit.call_id`는 글자열의 목록이다. `require`가 거부하므로(검사 서비스가 답하지 못하는 동안이면 `guardrail check failed`, 통제 선언에 든 도구이면 검사 서비스가 먼저 `control_denied identity`) MCP 서버에 닿지 않는다. 하네스는 이런 호출을 만들지 않는다. 읽는 쪽은 이 목록을 호출 id로 쓰지 않는다. 값이 없는 것으로 보고 원문만 남긴다.
- 도구 이름이 허용되지 않아도, 신원이 빠져도 거부 기록에 도구와 입력이 남는다. 토큰이 아예 없거나 만료됐거나 서명이 틀리면 사유만 남고 도구와 신원은 남지 않는다.
- **도구와 입력이 남은 줄 가운데 신원의 필드가 빠질 수 있는 것은 셋이다**(`audit-record.schema.json`). `reason`이 `Authorization`인 줄, `error`가 `guardrail check failed`로 끝나는 줄, `control_denied identity`로 끝나는 줄이다. 셋째는 `sub`나 `act`가 빠진 토큰으로 통제 선언에 든 도구를 부른 것이고 `reason`은 `MCP`다. `audit.call_id`가 목록인 것도 이 세 줄에서만 난다. 도구와 입력이 남은 다른 줄에서 신원이 빠졌으면 기록이 틀린 것이고 스키마가 받지 않는다. 도구와 입력이 없는 두 줄(`JwtAuth`, `RateLimit`)은 따로다. 앞의 것에는 신원이 없고, 뒤의 것에는 토큰과 헤더에 있던 만큼 있어 신원이 빠지거나 `audit.call_id`가 목록일 수 있다.
- 하네스가 `not_available`, `not_asked`, `not_provided`(T-080부터)로 막은 호출은 게이트웨이에 닿지 않는다. M3부터는 `too_many_calls`, `one_write_per_response`, `write_after_human_text`도 그렇다(`contracts/harness/README.md`). 이 시도는 이벤트와 트레이스에만 남는다.
- 하네스를 거치지 않고 직접 부르는 시험도 `X-Tool-Call-Id`(UUID)와 `traceparent`를 보낸다. `X-Tool-Call-Id`가 없거나 형식이 틀리면 거부된다. `traceparent`가 없으면 기록에 `trace.id`가 없다. 하네스가 보낸 호출에는 반드시 있어야 한다.
- MCP 세션을 열지 않고 `tools/call`만 보내면 권한 판정 전에 400(`reason: MCP`)으로 끝난다. `audit.method`가 없어 감사 기록이 아니라 연결 기록이다. 시험은 MCP 클라이언트로 한다.
- MCP 서버가 내려가 있으면 `tools/call` 전의 연결 단계에서 실패할 수 있다. 이때는 도구 호출의 감사 기록이 없다.
- 도구 입력은 가리지 않고 모두 남긴다. 합성 데이터만 쓰기 때문이다. 비밀을 입력으로 받는 도구를 만들지 않는다.
- 기록을 쓰지 못해도 호출을 막지 않는다. M1은 조회만 한다(ADR-T004-02). M3의 쓰기 도구에서 실행 앞에 남기는 기록은 따로 있다(위 "정책의 검사와 통제 선언"의 "감사 기록 읽기").
