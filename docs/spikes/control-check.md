# 통제 계층을 붙일 자리 확인 (T-082)

- 확인한 날: 2026-12-30
- 확인한 곳: 이 저장소의 클라우드 세션. M2의 구성(`main`의 1124fcc)에 버릴 코드 `docs/spikes/control-min/`을 얹어 돌렸다
- 버전: deepagents 0.7.58, langchain 1.7.1, langgraph 1.3.6, fastmcp 4.2.12, mcp 2.4.1, agentgateway 1.8.1, PostgreSQL 18.7 (모두 M2와 같다). 새로 본 것은 OPA 1.23.3, Keycloak 26.8.4, OpenBao 2.7.4다
- "돌려 봄"은 아래 "돌리는 법"의 명령을 실행해 본 것이고, "코드만 읽음"은 설치된 패키지나 배포된 소스를 읽은 것이다
- 실제 모델은 부르지 않았다. 모델은 하네스의 시험이 쓰는 가짜 모델이다

M3의 범위는 확인하는 동안 정해졌다. 단계 1은 "승인받아 한 번만 실행", 단계 2는 "진짜 신원과 금고"이고 둘 다 M3에 든다(ADR-0015, `docs/prd/prd-m3.md`). 승인은 보내는 부서의 예산 책임자만 한다. 그래서 Keycloak과 OpenBao는 라이선스 표에 더해 띄워서 지금의 구성과 만나는 곳까지 보았다. 어떻게 만들지는 T-083이 정한다. 여기의 "후보"와 "권한다"는 권고이고 결정이 아니다.

## 요약

- **기준 구조와 다른 점은 없다.** `docs/01-architecture-baseline.md`는 고치지 않았다. 새 구성요소 셋(OPA, Keycloak, OpenBao)은 기준 스택에 이미 있는 것이다.
- **승인 대기는 하네스에 두고, 승인 없이는 실행되지 않게 하는 것은 도구 경계에 둔다.** LangGraph의 중단(`interrupt`)으로 멈추면 기다리는 프로세스가 없다. 승인 여부를 DB의 줄로 두면 **지금 계약의 "입력 없이 재개"만으로 이어진다.** 하네스의 계약에서 바뀌어야 하는 것은 하나다. 멈춘 실행이 지금은 `internal_error`로 끝난다.
- **게이트웨이에서 기다리는 방법은 안 된다.** 검사 서비스의 답은 10초, 도구는 40초에 끊긴다(M2에서 확인). 경계는 기다리지 않고 "승인 줄이 없으면 거부"만 한다. 돌려 봄.
- **OPA를 붙일 자리는 둘이고, 검사 서비스가 OPA에 묻는 쪽을 권한다.** agentgateway의 `extAuthz`로 OPA에 바로 물을 수도 있지만(설정만으로 됨), 거부가 HTTP 403이 되어 모델에게 이유가 가지 않고 감사 기록에 어느 도구의 호출인지 남지 않는다. 책임자와 부서의 관계는 OPA의 자료로 두고 볼 수 있다.
- **실행 전 기록은 검사 서비스의 자리에서 된다.** 디스크에 내린 뒤에 통과로 답하고, 쓰지 못하면 게이트웨이가 막는다. M2의 판정 기록이 이미 이 방식이다.
- **하네스의 MCP 클라이언트와 agentgateway는 끊긴 호출을 다시 보내지 않는다.** 그러나 **재개는 다시 보낸다.** 실행 중에 프로세스가 죽으면 재개한 하네스가 같은 전용을 새 `call_id`로 한 번 더 보냈다. 한 번만 실행되게 하는 것은 받는 쪽(원장)의 몫이고, 재개해도 바뀌지 않는 키는 체크포인트에서 만들 수 있다.
- **호출 수 상한은 하네스와 게이트웨이 양쪽에서 된다.** 응답 하나에 든 수는 하네스만 안다. 게이트웨이는 실행(`run_id`)마다의 수를 설정만으로 막는다.
- **끊긴 쓰기는 트랜잭션 하나로 묶으면 중간 상태가 남지 않는다.** 그래도 "반영은 끝났는데 부른 쪽은 실패로 안다"는 남는다. 이것도 같은 키로 푼다.
- **Keycloak의 토큰은 도구 토큰으로 바로 쓸 수 없다.** `act`와 `run_id`가 없고 `sid`의 뜻이 다르다. 진입 API가 Keycloak의 토큰을 확인하고 도구 토큰은 지금처럼 스스로 내는 쪽이 고칠 것이 가장 적다. OpenBao는 PostgreSQL 18.7에 임시 역할을 만들어 주고 거둔다.
- **라이선스.** 세 이미지에 AGPL, SSPL, BUSL은 없고 라이선스 키도 필요 없다. 사람에게 물을 것이 둘 나와 카드 하나로 모아 물었다. Keycloak 공식 이미지의 바탕(Red Hat UBI, 무료 독점 약관)과 OpenBao에 든 라이선스 표시 없는 모듈 하나다. 답은 아래 "라이선스"에 적는다.
- 가장 불확실했던 것은 승인 대기가 지금의 하네스 계약(입력 없는 재개, 실행 하나만 `running`)과 맞는지였고, 맞았다.

## 돌리는 법

저장소 루트에서 돌린다. 파이썬 의존성은 저장소의 `uv.lock` 그대로다. 따로 잠근 것이 없다.

```
uv sync --locked --all-packages
docker run -d --name ctlmin-pg -e POSTGRES_PASSWORD=local-only -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql postgres:18.7

uv run --no-sync python docs/spikes/control-min/a_harness.py

docker create --name opax openpolicyagent/opa:1.23.3-envoy-static && docker cp opax:/opa /tmp/opa-envoy && docker rm opax
AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) OPA_BIN=/tmp/opa-envoy \
    uv run --no-sync python docs/spikes/control-min/b_gateway.py

AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) uv run --no-sync python docs/spikes/control-min/c_cut.py
AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) uv run --no-sync python docs/spikes/control-min/d_identity.py
```

- 클라우드 세션에서는 Docker 데몬을 먼저 띄운다(`dockerd`).
- `a_harness.py`는 하네스의 시험 도구(`services/harness/tests/conftest.py`)를, `b_gateway.py`는 검사 서비스의 gRPC 코드(`aiagenthub_contract_check.ext_mcp_pb2`)를 빌려 쓴다. 그 파일들이 바뀌면 돌지 않을 수 있다.
- `policy.rego`와 `org.json`은 확인용으로 지어낸 정책과 자료다. M3의 정책이 아니다.
- 포트 9102, 9103, 8181, 9191, 18080, 18200을 쓴다. 게이트웨이의 통합 시험과 함께 돌리면 부딪힌다.
- OPA의 실행 파일은 GitHub 릴리스의 `opa_linux_amd64_static`도 받아지지만 그것에는 Envoy 플러그인이 없다. `b_gateway.py`는 플러그인이 든 이미지의 것을 쓴다.

## 승인 대기

**물음.** 기다리는 자리를 하네스에 둘지 도구 경계에 둘지. 기다리는 동안 프로세스가 죽어도 이어지는가. 게이트웨이의 시간 제한 안에서 되는가. 지금의 하네스 계약(재개는 입력 없이 이어 돌리는 것, `running`인 실행이 있으면 새 요청은 409)과 어디서 만나는가.

**후보.**

| 후보 | 내용 | 판단 |
|---|---|---|
| 1. 하네스에서 `interrupt`, 승인은 DB의 줄 | 도구 호출을 감싸는 미들웨어가 승인 줄을 보고, 없으면 만들고 `interrupt()`로 멈춘다. 재개는 입력 없이 한다. 다시 돈 미들웨어가 줄의 상태를 읽어 실행하거나 거절의 글을 돌려준다 | **권한다.** 돌려 봄 |
| 2. 하네스에서 `interrupt`, 답은 `Command(resume=...)` | LangGraph의 원래 쓰임새다. 재개할 때 승인자의 답을 입력으로 넘긴다 | 된다(코드만 읽음). 계약의 "재개는 입력 없이"가 깨지고, 승인이 하네스 프로세스를 거쳐서만 들어온다. 경계가 승인을 확인할 자료가 따로 있어야 하는 것은 1과 같다 |
| 3. LangChain의 `HumanInTheLoopMiddleware` | 모델의 답이 나온 직후(`after_model`) 그 응답의 도구 호출을 묶어 멈춘다. `Command(resume={"decisions": [...]})`로 잇는다 | 맞지 않는다(코드만 읽음). 2와 같은 이유에 더해, 승인이 필요한 호출과 조회를 한 응답에 함께 부르면 조회도 승인을 기다린다. 승인자가 인자를 고치는 기능은 "검사한 것과 실행한 것이 같다"를 흐린다 |
| 4. 하네스가 도구 호출 안에서 기다림 | 승인될 때까지 `await`한다 | 맞지 않는다(돌리지 않음). 실행이 `running`으로 남아 그 세션의 새 요청이 내내 409다. `TOOL_TIMEOUT_SECONDS`(60초)를 승인에만 풀어야 한다. 프로세스가 죽으면 어차피 1의 길로 재개한다 |
| 5. 도구 경계에서 기다림 | 게이트웨이나 검사 서비스가 승인될 때까지 호출을 잡는다 | **안 된다.** 검사 서비스의 답은 10초, MCP 서버의 답은 25초씩에 끊긴다(`contracts/common.md`의 "시간 제한", M2에서 돌려 확인). 사람의 승인은 그 안에 오지 않는다 |
| 6. 도구 경계는 기다리지 않고 거부만 | 승인 줄이 없는 쓰기 호출을 바로 거부한다 | **1과 함께 권한다.** 돌려 봄(아래 "사용자별 정책"의 processor) |

1과 6을 함께 쓰는 까닭은 통제를 도구 경계에 모으기 위해서다. 하네스의 미들웨어만 승인을 보면, 하네스를 고치거나 게이트웨이를 직접 부르는 쪽은 승인 없이 실행한다. 하네스는 "기다리는 자리"이고 경계는 "막는 자리"다.

**돌려 본 것**(`a_harness.py`). 하네스 코드는 고치지 않고 `runtime.create_deep_agent`를 감싸 M2의 목록 `[files, boundary]`에 미들웨어 하나를 끼웠다(`[files, approval, boundary]`). 하네스는 실행마다 새 프로세스로 돌렸다. 그래서 아래의 재개는 모두 다른 프로세스가 한 것이다. 체크포인터는 PostgreSQL이고 승인 줄은 같은 DB의 표 하나다. 가짜 모델은 한 응답에 조회 하나(`get_budget_status`)와 전용 하나(`request_budget_transfer`)를 함께 부른다.

```
[1] 승인 줄이 없을 때의 실행
    이벤트: ['run.started', 'tool.started', 'tool.completed']
    끝: {'kind': 'end', 'outcome': 'HarnessError', 'code': 'internal_error'}
    게이트웨이가 받은 호출: 조회 1, 전용 0
[2] 아직 pending일 때 입력 없이 재개(새 프로세스)
    이벤트: ['run.started'] 끝: {'kind': 'end', 'outcome': 'HarnessError', 'code': 'internal_error'}
    게이트웨이가 받은 호출: 조회 1, 전용 0
    모델 호출 수(누적): 1
[3] 승인 뒤 재개, 전용이 MCP 서버에서 도는 동안 kill -9
    이벤트: ['run.started', 'tool.started']
    게이트웨이가 받은 호출: 조회 1, 전용 1
[4] 죽은 뒤 입력 없이 재개
    이벤트: ['run.started', 'tool.started', 'tool.completed', 'message.assistant'] 끝: {'kind': 'end', 'outcome': 'ok'}
    게이트웨이가 받은 호출: 조회 1, 전용 2
    전용 두 번의 X-Tool-Call-Id가 같은가: False
[5] 거절한 뒤 재개
    이벤트: ['run.started', 'message.assistant'] 끝: {'kind': 'end', 'outcome': 'ok'}
    모델이 받은 전용의 결과: 승인권자가 거절했다. 전용은 실행되지 않았다.
    게이트웨이가 받은 호출: 전용 0
```

**알게 된 것.**

- **기다리는 프로세스가 없다.** `interrupt`는 그 단계를 멈추고 실행을 끝낸다. 상태는 체크포인트에 있다. "기다리는 동안 프로세스가 죽어도 이어지는가"는 물을 것이 없어진다. [1]의 프로세스는 끝났고 [2]부터는 다른 프로세스다.
- **입력 없는 재개로 이어진다.** 멈춘 실행은 `state.tasks`가 남아 있어, 지금의 하네스가 그대로 `astream(None)`으로 이어 돌린다. 재개하면 멈춘 단계가 처음부터 다시 돌고, 미들웨어가 승인 줄을 다시 읽는다. 아직 `pending`이면 다시 멈춘다([2]). 모델은 다시 부르지 않는다.
- **함께 부른 조회는 다시 나가지 않는다.** 같은 응답의 도구 호출은 따로따로 단계가 되고, 끝난 것의 결과는 저장돼 있다. 조회는 네 번의 프로세스에서 한 번만 나갔다.
- **지금의 하네스는 멈춘 실행을 `internal_error`로 끝낸다.** `astream`이 조용히 끝난 뒤 마지막 메시지가 도구 호출이 든 모델의 답이라 `_answer`가 예외를 낸다. **계약에 "승인을 기다리며 멈췄다"가 있어야 한다.** 진입 API의 실행 상태와 이벤트(`contracts/harness/event.schema.json`, `contracts/api/openapi.yaml`)에도 자리가 필요하다. 지금 있는 것 가운데는 `interrupted`가 가장 가깝지만 뜻이 다르다(강제 종료).
- **멈춘 동안 실행은 `running`이 아니다.** 그래서 같은 세션에 새 질문이 409 없이 들어온다. 그때 저장된 대화에는 결과 없는 도구 호출이 남아 있다. 새 질문을 받을지, 받으면 멈춘 호출을 어떻게 닫을지 정해야 한다(아래 "정할 것").
- **미들웨어의 자리.** 앞에 있는 것이 바깥을 감싼다. 승인 미들웨어를 경계 미들웨어(`BoundaryMiddleware`)보다 바깥에 두면 승인 전에는 `tool.started`와 스팬이 생기지 않고, 재개할 때마다 겹쳐 생기지도 않는다. 대신 **거절된 호출은 `tool.started`/`tool.completed`와 스팬이 아예 없다**([5]). 안쪽에 두면 재개할 때마다 `tool.started`가 새 `call_id`로 한 번씩 더 나간다. 경계 미들웨어 안에서 함께 하는 것이 낫다.
- **`interrupt` 앞의 코드는 재개할 때마다 다시 돈다.** 승인 줄을 만드는 일은 여러 번 해도 같아야 한다. 확인에서는 `INSERT ... ON CONFLICT DO NOTHING`으로 했다.
- **승인 줄을 누가 만드는가.** 확인에서는 하네스의 미들웨어가 만들었다. 하네스(`runtime` 역할)가 승인 표에 쓸 수 있으면 `approved`도 쓸 수 있다. 승인 줄은 경계 쪽(검사 서비스나 원장 MCP 서버)이 만들고 하네스는 읽기만 하는 쪽이 맞다. 예를 들어 승인 없는 전용 호출을 경계가 받아 승인 요청으로 기록하고 "승인 대기"로 답하면, 하네스가 그 답을 보고 멈춘다. 이 흐름은 돌려 보지 않았다.

**정할 것(T-083).**

- 멈춘 실행의 상태 이름과 이벤트. 재개를 누가 부르는가(승인한 쪽이 진입 API를 부르는가, 사용자가 다시 묻는가).
- 멈춘 세션에 새 질문이 오면 어떻게 하는가.
- 승인 줄의 표를 어느 스키마에 두고 누가 쓰는가. 승인자가 본 값(그때의 잔액, 계약의 판)을 줄에 남기는가(`m2.md` 8절의 "판정의 근거가 된 값").
- 승인 뒤 실행하는 때에 전제 조건(잔액)을 다시 보는가. 검사와 실행 사이가 승인 대기만큼 길어진다.

## 사용자별 정책 (OPA)

**물음.** OPA를 agentgateway에 어떻게 붙이는가. M2의 검사 서비스가 묻는 자리와 같은 자리인가, 순서는 어떤가. 책임자와 부서의 관계를 볼 수 있는가.

**후보.**

| 후보 | 내용 | 판단 |
|---|---|---|
| 1. `extAuthz`(gRPC) → OPA의 Envoy 플러그인 | 게이트웨이의 설정만으로 된다. OPA는 HTTP 요청마다 불리고 JSON-RPC 본문을 그대로 받는다 | 된다(돌려 봄). 아래의 흠 넷 때문에 권하지 않는다 |
| 2. 검사 서비스 → OPA의 REST | M2의 검사 서비스(`mcpGuardrails`의 `remote`)가 도구 호출마다 OPA에 `{user, agent, tool, arguments}`를 묻는다 | **권한다.** 돌려 봄(검사 서비스의 자리에 흉내를 앉힘) |
| 3. `extAuthz`(HTTP) → OPA의 REST | OPA의 REST는 거부도 HTTP 200에 `{"result": false}`로 답한다. `extAuthz`의 HTTP 방식은 상태 코드로 판정한다 | 맞지 않는다(코드만 읽음, `schema/config.md`). 사이에 번역하는 것이 있어야 한다 |
| 4. `mcpAuthorization`의 CEL 규칙 | M1의 허용 규칙이 있는 자리 | 안 된다. 이 규칙에서는 도구의 인자가 비어 있다(`context-check.md`의 C) |
| 5. 원장 MCP 서버가 OPA에 물음 | 실행하는 쪽에서 묻는다 | 통제를 도구 경계에 모으는 원칙과 어긋난다. 돌리지 않음 |

**판정의 순서**(1.8.1, 돌려 봄 + `crates/agentgateway/src/proxy/httpproxy.rs`를 읽음).

```
jwtAuth → extAuthz → (HTTP 단계의 나머지) → mcpGuardrails(remote: 검사 서비스) → mcpAuthorization(require, allow) → MCP 서버
```

- `extAuthz`는 `jwtAuth` 뒤, 검사 서비스 앞이다. 서명이 틀린 토큰의 요청은 OPA에 가지 않았고(물음 0개), OPA가 거부한 호출은 검사 서비스에 가지 않았다.
- 검사 서비스가 `mcpAuthorization`보다 먼저인 것은 M2와 같다(`m2.md` 10절).

**돌려 본 것**(`b_gateway.py`의 `extauthz`). 정책은 "신청자마다 건당 한도"다.

```
[extauthz] 한도 안의 신청(finance-01, 100만)
    MCP 서버에서 실행: 1번
    OPA가 받은 물음: 3개(HTTP 요청마다 하나). tools/call의 판정: [True]
    모델에게 갈 글: 결과: [{'type': 'text', 'text': 'recorded', ...}]
    감사 기록: {"reason": null, "audit.is_error": false, "http.status": 200, "error": null, "audit.user": "finance-01"}
[extauthz] 한도를 넘는 신청(finance-01, 900만)
    MCP 서버에서 실행: 0번
    OPA가 받은 물음: 2개(HTTP 요청마다 하나). tools/call의 판정: [False]
    검사 서비스 자리에 온 tools/call: 0개
    모델에게 갈 글: (호출 실패, 고정 문구) MCPError
    감사 기록: tools/call 줄 없음. 그 호출 id의 줄: [(200, None), (403, 'ExtAuth')]
[extauthz] 서명이 틀린 토큰
    OPA가 받은 물음: 0개(HTTP 요청마다 하나). tools/call의 판정: []
    감사 기록: tools/call 줄 없음. 그 호출 id의 줄: [(401, 'JwtAuth'), (401, 'JwtAuth')]
[extauthz] 한도를 넘고 본문이 8192바이트를 넘는 신청
    MCP 서버에서 실행: 0번
    OPA가 받은 물음: 1개(HTTP 요청마다 하나). tools/call의 판정: []
    감사 기록: tools/call 줄 없음. 그 호출 id의 줄: [(200, None), (413, 'ExtAuth')]
[extauthz] OPA가 받은 input의 맨 위 키: ['attributes', 'parsed_body', 'parsed_path', 'parsed_query', 'truncated_body', 'version']
    metadata_context: {"filterMetadata": {"envoy.filters.http.jwt_authn": {"jwt_payload": {"act": {"sub": "expense-tester"}, "aud": "mcp-gateway", ...
    OPA에 온 헤더: [':authority', ':method', ':path', ':scheme', 'accept', 'accept-encoding', 'content-length', 'content-type', 'mcp-method', 'mcp-name', 'mcp-protocol-version', 'traceparent', 'user-agent', 'x-tool-call-id']
```

`extAuthz`의 흠.

1. **거부가 HTTP 403이다.** 하네스에는 "호출 실패"로 보이고 모델은 고정 문구만 받는다. 정책이 왜 막았는지(한도, 권한)가 사용자에게 가지 않는다. 검사 서비스의 거부는 도구의 오류 결과(`isError`)로 가서 이유가 전해진다.
2. **거부된 호출의 감사 기록에 도구 이름과 `audit.method`가 없다.** MCP로 읽기 전에 끊겨서다. `reason: ExtAuth`와 호출 id만 남는다. "누가 어느 도구를 부르다 막혔는가"를 감사 기록만으로 알 수 없다.
3. **HTTP 요청마다 불린다.** 하네스는 호출마다 연결을 새로 열어, 도구 호출 하나에 OPA가 두세 번 불린다. 정책은 본문에서 `tools/call`을 스스로 가려야 하고, 본문 없는 요청을 통과시키는 규칙이 있어야 한다. 그 규칙이 구멍이 되지 않게 지켜야 한다.
4. **OPA가 JSON-RPC 본문을 스스로 읽는다.** 게이트웨이는 본문을 읽어 다시 써서 넘긴다(같은 키가 둘이면 뒤의 값). OPA의 해석이 게이트웨이와 갈리는 입력이 있는지는 확인하지 않았다. 검사 서비스는 게이트웨이가 읽은 `params`를 받는다.

알게 된 것 가운데 쓸 만한 것도 있다. 본문이 `maxRequestBytes`(기본 8192)를 넘으면 게이트웨이가 413으로 막는다. 잘린 본문으로 묻지 않는다. 토큰의 클레임은 `Authorization` 헤더가 아니라 `metadataContext`로 온다(헤더는 OPA에 가지 않는다).

**돌려 본 것**(`b_gateway.py`의 `processor`). 검사 서비스의 자리에 앉힌 흉내가 도구 호출마다 OPA의 REST에 묻고, 승인 줄을 보고, 실행 전 기록을 쓴다.

```
[processor] 한도 안, 승인 줄 있음
    MCP 서버에서 실행: 1번, 실행 전 기록에 더해진 줄: 1
[processor] 한도 안, 승인 줄 없음
    MCP 서버에서 실행: 0번, 실행 전 기록에 더해진 줄: 0
    모델에게 갈 글: isError: approval_required
    감사 기록: {"reason": "MCP", "audit.is_error": null, "http.status": 200, "error": "mcp: mcpGuardrails rejected: approval_required", "audit.user": "finance-01"}
[processor] 한도를 넘는 신청
    MCP 서버에서 실행: 0번, 실행 전 기록에 더해진 줄: 0
    모델에게 갈 글: isError: policy: over_limit
[processor] 신청 권한이 없는 사용자
    모델에게 갈 글: isError: policy: not_a_requester
    감사 기록: {"reason": "MCP", ..., "error": "mcp: mcpGuardrails rejected: policy: not_a_requester", "audit.user": "sales-01"}
[processor] OPA가 내려감
    MCP 서버에서 실행: 0번, 실행 전 기록에 더해진 줄: 0
    모델에게 갈 글: (호출 실패, 고정 문구) MCPError
    감사 기록: {"reason": "MCP", ..., "error": "mcp: mcpGuardrails rejected: guardrail check failed", "audit.user": "finance-01"}
[processor] OPA가 돌아옴
    MCP 서버에서 실행: 1번, 실행 전 기록에 더해진 줄: 1
```

- **같은 자리다.** 정책, 승인, 행동 계약, 실행 전 기록이 검사 서비스 한 곳에서 차례로 돈다. 순서는 우리 코드가 정한다. 확인에서는 정책 → 승인 → 기록이었다.
- OPA에 닿지 못하면 검사 서비스가 gRPC 오류로 답하고 게이트웨이가 `failClosed`로 막는다. OPA가 돌아오면 다시 통과한다.
- 감사 기록에 거부의 이유가 글로 남는다(`mcpGuardrails rejected: policy: over_limit`). 다만 `reason`은 여전히 `MCP`다(`context-check.md`의 C에서 본 것과 같다).
- **검사 서비스는 허용 규칙보다 먼저 돈다.** 허용되지 않은 에이전트의 호출로 OPA를 부르지 않으려면, M2처럼 검사 서비스가 허용 규칙을 스스로 읽어 먼저 가려야 한다.
- **시간.** OPA의 판정은 검사 서비스의 5초(판정 하나 전체) 안에 들어야 한다. 확인에서는 같은 컴퓨터의 OPA에 3초 제한으로 물었고 걸린 적이 없다. 값은 T-083이 정한다.

**책임자와 부서의 관계.** 정책(`policy.rego`)과 자료(`org.json`)를 나눠, "보내는 부서의 예산 책임자만 승인한다"와 "자기 신청은 승인하지 못한다"를 돌려 보았다.

```
{"approver":"manager-02","requester":"finance-01","from_department":"영업2팀"} => {"allow":true,"reason":"budget_owner"}
{"approver":"manager-01","requester":"finance-01","from_department":"영업2팀"} => {"allow":false,"reason":"not_budget_owner"}
{"approver":"manager-02","requester":"manager-02","from_department":"영업2팀"} => {"allow":false,"reason":"self_approval"}
{"approver":"manager-02","requester":"finance-01","from_department":"없는팀"} => {"allow":false,"reason":"not_budget_owner"}
```

- 관계는 OPA의 `data`로 두면 된다. 자료의 출처는 셋 가운데 하나다. 파일로 함께 띄우기, 부르는 쪽이 `input`에 실어 보내기, OPA의 REST로 밀어 넣기. 사용자의 역할과 부서가 Keycloak에 있으면(단계 2) 토큰의 클레임을 `input`으로 넘기는 길도 있다.
- **승인의 판정은 도구 호출이 아니다.** 승인하는 요청은 게이트웨이를 지나지 않는다(진입 API나 승인 화면이 받는다). 승인을 받는 서비스가 OPA에 직접 물어야 한다. 신청의 판정과 승인의 판정이 같은 OPA, 같은 정책 묶음을 쓰게 하는 것이 요점이다.
- **OPA의 REST에는 기본으로 인증이 없다.** 도는 동안 `PUT /v1/data/org/budget_owners` 한 번으로 책임자를 바꾸자 다음 물음부터 거부가 허용으로 바뀌었다(돌려 봄). 정책도 같은 방식으로 바뀐다. OPA를 검사 서비스만 닿는 네트워크에 두거나, 자료와 정책을 읽기 전용 파일로만 주고 쓰는 API를 막거나(`--authentication=token --authorization=basic`, 돌려 보지 않음), 둘 다 해야 한다.
- OPA의 판정 기록(`decision_logs.console=true`)에는 `input`이 통째로 남는다. `extAuthz`로 붙이면 본문과 클레임이 모두 들어간다. 무엇을 남길지는 감사 기록의 설계와 함께 정한다.

## 감사 기록 없이는 실행 안 됨

**물음.** agentgateway의 접근 기록은 호출이 끝난 뒤에 쓰인다(ADR-T004-02). 실행 전에 기록을 남기고 실패하면 막는 방법.

**후보.**

| 후보 | 내용 | 판단 |
|---|---|---|
| 1. 검사 서비스가 실행 전 기록을 쓰고 통과로 답함 | 디스크에 내린(`fsync`) 뒤에 답한다. 쓰지 못하면 gRPC 오류로 답하고 게이트웨이가 `failClosed`로 막는다 | **권한다.** 돌려 봄. M2의 판정 기록(`record.py`)이 이미 이 방식이다 |
| 2. 원장 MCP 서버가 쓰기와 같은 트랜잭션에 기록 | 전용의 줄과 감사 줄이 함께 반영되거나 함께 사라진다 | 1과 함께 권한다(돌리지 않음). "실행됐는데 기록이 없다"가 구조적으로 없어지는 유일한 방법이다. 다만 원장마다 만들어야 하고 도구 경계 밖이다 |
| 3. OPA의 판정 기록 | OPA가 판정마다 남긴다 | 보조로만. 전송이 비동기라 "못 쓰면 막는다"가 되지 않는다(코드만 읽음) |
| 4. agentgateway의 접근 기록을 실행 전에 쓰게 함 | | 설정에서 찾지 못했다(`schema/config.md`를 읽음). 포크하지 않는다 |

**돌려 본 것**(`b_gateway.py`의 `processor`). 실행 전 기록의 파일을 디렉터리로 바꿔 쓸 수 없게 했다.

```
[processor] 실행 전 기록을 쓸 수 없음
    MCP 서버에서 실행: 0번, 실행 전 기록에 더해진 줄: 0
    모델에게 갈 글: (호출 실패, 고정 문구) MCPError
    감사 기록: {"reason": "MCP", "audit.is_error": null, "http.status": 200, "error": "mcp: mcpGuardrails rejected: guardrail check failed", "audit.user": "finance-01"}
```

**알게 된 것.**

- 지금의 검사 서비스는 **계약이 걸린 도구의 판정에만** 기록을 쓴다. 계약이 없는 도구와 허용되지 않은 호출은 쓰지 않고 넘긴다(`service.py`의 `_admit`). M3에서는 적어도 쓰기 도구의 통과 줄이 "실행 전 기록"이 되게 범위를 정해야 한다.
- 실행 전 기록은 "실행하려 했다"이고, 실행됐는지는 말하지 않는다. 게이트웨이의 접근 기록은 "하네스가 결과를 받았는가"를 말한다. 실행됐는지를 말하는 것은 원장뿐이다(후보 2). 셋을 `call_id`와 아래의 키로 잇는다.
- 파일 하나에 이어 쓰는 기록은 검사 서비스의 컨테이너를 다룰 수 있으면 지우거나 고칠 수 있다. 고칠 수 없는 기록이 필요한지는 M3의 수용 기준을 보고 정한다. 여기서는 보지 않았다.

## 한 번만 실행

**물음.** 하네스의 MCP 클라이언트가 끊긴 응답을 받고 같은 호출을 다시 보내는가. 재개해도 바뀌지 않는 키를 어디서 만들 수 있는가.

**다시 보내는가**(`c_cut.py`). 하네스가 쓰는 통로(`gateway.py`의 `gateway_tool`)와 MCP 서버 사이에 "`tools/call`을 넘긴 뒤 응답을 돌려주지 않고 연결을 닫는" 프록시를 끼우고, MCP 서버가 받은 `tools/call`을 세었다. agentgateway를 사이에 둔 것도 보았다.

```
[하네스의 통로 - 끊는 프록시 - MCP 서버] pass: MCP 서버가 받은 tools/call 1번 | 결과: ...
[하네스의 통로 - 끊는 프록시 - MCP 서버] close-before-response: MCP 서버가 받은 tools/call 1번 | (호출 실패) RemoteProtocolError
[하네스의 통로 - 끊는 프록시 - MCP 서버] close-after-headers: MCP 서버가 받은 tools/call 1번 | (호출 실패) RemoteProtocolError
[하네스의 통로 - agentgateway - 끊는 프록시 - MCP 서버] pass: MCP 서버가 받은 tools/call 1번 | 결과: ...
[하네스의 통로 - agentgateway - 끊는 프록시 - MCP 서버] close-before-response: MCP 서버가 받은 tools/call 1번 | (호출 실패) MCPError
[하네스의 통로 - agentgateway - 끊는 프록시 - MCP 서버] close-after-headers: MCP 서버가 받은 tools/call 1번 | (호출 실패) MCPError
```

- **다시 보내지 않는다.** 응답 전에 끊겨도, 응답 헤더만 받고 끊겨도 MCP 서버는 한 번만 받았다. fastmcp 4.2.12의 클라이언트도, agentgateway 1.8.1도(기준 설정에 `retry` 정책이 없다) 그렇다. 게이트웨이가 시간 초과로 끊은 경우도 한 번이다(아래 "끊긴 호출").
- 게이트웨이의 `mcp.policies.retry`를 켜면 달라진다. 쓰기 도구가 있는 한 켜지 않는다. 기준 설정의 검사(`check_config.py`)가 이 항목이 없음을 보게 하는 것을 권한다.
- 확인한 것은 이 두 끊김과 시간 초과뿐이다. HTTP 502, 503 같은 상태 코드에 클라이언트가 다시 보내는지는 돌리지 않았다.

**재개는 다시 보낸다**(`a_harness.py`의 [3], [4]). 전용이 MCP 서버에서 도는 동안 하네스 프로세스를 `kill -9`로 죽이고 재개하자, 같은 전용이 **새 `X-Tool-Call-Id`로 한 번 더** 나갔다(전용 2번). 계약이 적은 대로다("재개해서 다시 부르면 새 `call_id`의 짝이 생긴다"). 조회에서는 받아들였지만 쓰기에서는 두 번 실행이다.

**바뀌지 않는 키의 후보.** 네 프로세스(처음, 승인 전 재개, 죽은 실행, 그 뒤 재개)에서 같은 값인지, 같은 세션의 다음 질문에서 다른 값인지 보았다.

| 후보 | 재개해도 같은가 | 다른 신청과 구분되는가 | 판단 |
|---|---|---|---|
| `call_id`(`X-Tool-Call-Id`) | 아니다 | | 못 쓴다. 호출마다 새로 만든다 |
| 모델이 준 도구 호출 id(`tool_call["id"]`) | 같다 | **모델에 달렸다.** 가짜 모델은 질문마다 `call_0`, `call_1`을 다시 쓴다. 다음 질문의 전용이 앞 질문과 같은 id였다 | 혼자서는 못 쓴다. 모델 서버가 정하는 값이다 |
| 모델의 답 메시지 id(`AIMessage.id`) + 그 안의 순번 | 같다 | 구분된다 | 쓸 수 있다. LangChain이 붙이는 값이고 체크포인트에 든다 |
| 세션 id + 대화에서 그 답의 자리 + 그 안의 순번 | 같다 | 구분된다 | 쓸 수 있다. 대화를 줄이는 기능(요약)을 켜면 자리가 바뀐다. M1은 요약을 뺐다(ADR-T013-01) |
| LangGraph의 단계 id(`langgraph_checkpoint_ns`의 `tools:<id>`) | 같다 | 구분된다 | **권한다.** 체크포인트와 단계의 자리에서 계산되는 값이라 재개한 프로세스가 같은 값을 얻는다. 도구 호출 하나가 단계 하나다 |

```
    position_key: 네 프로세스에서 같은가 True (fa8eaf2d-...:1:1)
    tool_call_id: 네 프로세스에서 같은가 True (call_1)
    ai_message_id: 네 프로세스에서 같은가 True (lc_run--01a2c6f3-...-0)
    checkpoint_ns: 네 프로세스에서 같은가 True (tools:9d2b0fc3-590d-afe6-4593-fd6ce887c47c)
[6] 같은 세션에서 새 질문으로 전용을 또 신청
    키: {'position_key': 'ca124b1c-...:6:1', 'tool_call_id': 'call_1', ..., 'checkpoint_ns': 'tools:bd7d16f4-...'}
    앞 질문의 키: {'position_key': 'ca124b1c-...:1:1', 'tool_call_id': 'call_1', ..., 'checkpoint_ns': 'tools:abe1d419-...'}
```

**알게 된 것.**

- 키는 하네스가 만들고(체크포인트에 든 값에서), 도구 토큰이나 헤더에 실어 경계로 보내고, 원장이 그 키로 한 번만 반영한다. 승인 줄의 키와 같은 값이면 "승인한 그 호출만 한 번"이 한 키로 묶인다. `a_harness.py`는 승인 줄의 키로 자리 키를 썼다.
- **키를 하네스가 만들므로 믿을 수 있는 값이 아니다.** 하네스가 다른 키를 지어 보내면 같은 전용이 두 번 승인을 청할 수 있다. 승인이 그것을 막는다(키마다 사람이 승인한다). 키는 "실수로 두 번"을 막는 것이고 "일부러 두 번"은 승인과 정책이 막는다.
- 모델이 같은 전용을 한 응답에 두 번 넣거나 다음 응답에 다시 부르면 키가 다르다. 그것은 다른 신청이고, 승인자가 둘을 보게 된다.
- 단계 id가 LangGraph의 판을 올려도 같은 방식으로 계산되는지는 보지 않았다. 올릴 때 다시 본다. 판을 올리는 사이에 멈춰 있던 실행이 있으면 키가 달라질 수 있다.

## 호출 수 상한

**물음.** 응답 하나에 든 도구 호출의 수를 어디서 세고 막을 수 있는가.

**후보.**

| 후보 | 세는 것 | 판단 |
|---|---|---|
| 1. 하네스: 모델의 답을 받은 직후 세어, 넘으면 하나도 실행하지 않음 | 응답 하나에 든 수 | **권한다.** 돌려 봄. 응답 하나에 든 수는 하네스만 안다 |
| 2. LangChain의 `ToolCallLimitMiddleware` | 실행 하나(또는 세션)에서 실행한 누적 수 | 맞지 않는다(돌려 봄). 넘는 것만 막고 앞의 것은 실행한다. 묶음의 일부만 실행된다 |
| 3. 게이트웨이의 `localRateLimit`을 `jwt.run_id`마다 | 실행 하나에서 게이트웨이를 지난 `tools/call`의 수 | **1과 함께 권한다.** 돌려 봄. 설정만으로 된다. 하네스를 믿지 않아도 되는 상한이다 |
| 4. 검사 서비스가 `run_id`마다 셈 | 위와 같다 | 된다(돌리지 않음). 3으로 충분하면 필요 없다 |

게이트웨이는 "응답 하나"를 모른다. 하네스는 도구 호출마다 연결을 새로 열고 요청을 따로 보낸다(JSON-RPC 묶음 요청은 게이트웨이가 400으로 거부한다). 게이트웨이가 셀 수 있는 것은 토큰의 `run_id`마다의 수다.

**돌려 본 것.** 하네스(`a_harness.py`의 [7], 가짜 모델이 한 응답에 조회 다섯을 부름).

```
[7] 응답 하나에 도구 호출 다섯, plain
    게이트웨이가 받은 호출: 5, tool.completed: ['ok', 'ok', 'ok', 'ok', 'ok'], 끝: {'kind': 'end', 'outcome': 'ok'}
[7] 응답 하나에 도구 호출 다섯, cap
    게이트웨이가 받은 호출: 0, tool.completed: [], 끝: {'kind': 'end', 'outcome': 'HarnessError', 'code': 'step_limit'}
[7] 응답 하나에 도구 호출 다섯, builtin-cap
    게이트웨이가 받은 호출: 2, tool.completed: ['ok', 'ok'], 끝: {'kind': 'end', 'outcome': 'ok'}
```

게이트웨이(`b_gateway.py`의 `ratelimit`, 통에 셋을 담고 한 시간에 하나씩 채움, 같은 `run_id`의 토큰으로 호출 다섯).

```
[ratelimit] 같은 실행의 토큰으로 도구 호출 다섯(연결은 호출마다 새로 연다), 통에는 셋
    MCP 서버에서 실행: 1번
[ratelimit-calls] 같은 실행의 토큰으로 도구 호출 다섯(연결은 호출마다 새로 연다), 통에는 셋
    MCP 서버에서 실행: 3번
    isError: rate limit exceeded (retry after 3599s; limit 3, remaining 0) | tools/call 줄 없음. 그 호출 id의 줄: [(200, None), (200, 'RateLimit')]
    다른 실행의 토큰: 결과: [{'type': 'text', 'text': 'status', ...}]
```

**알게 된 것.**

- 하네스의 상한(cap)은 넘으면 그 응답의 도구를 하나도 실행하지 않는다. 확인에서는 실행을 실패로 끝냈고 코드는 있는 것(`step_limit`)을 빌렸다. 진짜로는 새 코드가 필요하고, 실패로 끝낼지 모델에게 오류로 돌려줄지는 T-083이 정한다. 모델의 답이 체크포인트에 들어가기 전에 막으므로, 재개하면 모델을 다시 부른다.
- 내장 미들웨어는 둘을 실행하고 셋을 막는다. 막힌 셋은 `tool.started`/`tool.completed`가 없다. 쓰기에서는 "묶음의 일부만 실행"이 가장 나쁜 결과라 쓰지 않는다.
- **`localRateLimit`은 조건 없이 걸면 HTTP 요청을 센다.** 도구 호출 하나가 요청 둘셋이라(연결 열기 포함) 통의 셋이 호출 하나에 다 쓰였다. `condition: mcp.methodName == "tools/call"`을 붙이면(`ratelimit-calls`) 도구 호출만 세어 셋이 실행되고 둘이 막혔다. 막힌 호출은 도구의 오류 결과로 가고 모델이 이유를 본다.
- 이 통은 게이트웨이 하나의 메모리에 있다. 게이트웨이를 다시 띄우면 비고, 게이트웨이를 여럿 띄우면 각자 센다. 재개한 실행은 `run_id`가 새것이라 통도 새것이다. 실행 하나의 상한이지 질문 하나의 상한이 아니다.
- 막힌 호출의 감사 기록에는 `reason: RateLimit`만 남고 도구 이름이 없다(`extAuthz`의 거부와 같다).
- 쓰기 도구만 따로 세는 통(`mcp.tool.name`을 조건에 넣기)은 돌려 보지 않았다.

## 끊긴 호출

**물음.** 게이트웨이가 연결을 끊으면 MCP 서버가 돌던 도구를 취소한다. 쓰기가 중간에 끊겼을 때 원장에 무엇이 남는가.

**돌려 본 것**(`c_cut.py`). 가짜 원장의 전용 도구는 "보내는 부서에서 빼고, 5초 쉬고, 받는 부서에 더한다". psycopg의 비동기 연결을 쓴다(원장 MCP 서버와 같다). 게이트웨이의 기다리는 시간만 2초로 줄였다. 원장은 영업1팀 0, 영업2팀 10,000,000에서 시작하고 1,000,000을 옮긴다.

```
[autocommit] 부른 쪽이 본 것(2.0초): (호출 실패) MCPError
    MCP 서버가 받은 tools/call 1번, 취소된 것 1번
    원장: {'영업1팀': 0, '영업2팀': 9000000}
    감사 기록: {"reason": "MCP", "audit.is_error": null, "http.status": 500, "error": "mcp: failed to send message: http upstream error: http request failed: upstream call timeout"}
[transaction] 부른 쪽이 본 것(2.0초): (호출 실패) MCPError
    MCP 서버가 받은 tools/call 1번, 취소된 것 1번
    원장: {'영업1팀': 0, '영업2팀': 10000000}
[committed-then-slow] 부른 쪽이 본 것(2.0초): (호출 실패) MCPError
    MCP 서버가 받은 tools/call 1번, 취소된 것 1번
    원장: {'영업1팀': 1000000, '영업2팀': 9000000}
```

**알게 된 것.**

- **문장마다 반영하면(autocommit) 돈이 사라진다.** 뺀 것만 남고 더하는 것은 실행되지 않았다.
- **트랜잭션 하나로 묶으면 아무것도 남지 않는다.** 취소가 트랜잭션을 되돌린다.
- **반영이 끝난 뒤 답하기 전에 끊기면 원장은 바뀌었고 부른 쪽은 실패로 안다.** 감사 기록은 세 경우 모두 같은 줄이다("허용, 실패"). 감사 기록으로는 셋을 가릴 수 없다. `contracts/gateway/README.md`가 적은 대로다.
- 그래서 쓰기 도구는 (1) 쓰기 전체를 트랜잭션 하나에 넣고, (2) 위의 키를 같은 트랜잭션에서 유일 제약으로 기록하고, (3) 같은 키가 다시 오면 다시 쓰지 않고 앞의 결과를 돌려준다. 그러면 실패로 안 호출을 재개가 다시 보내도 한 번만 반영되고, 부른 쪽은 그때 결과를 받는다. (2)와 (3)은 돌려 보지 않았다. PostgreSQL의 유일 제약에 기대는 흔한 방법이다.
- 모델에게 주는 시간 초과의 문구는 지금 "결과를 받지 못했으므로 자료가 있는지 없는지 알 수 없다"다. 쓰기에서는 "실행됐을 수 있다"를 알려야 한다(`m2-proposal.md` 2.1절). 문구는 T-083이 정한다.
- 도구의 15초 제한(`asyncio.timeout`)으로 끝나는 경우는 취소와 같은 길이라 따로 돌리지 않았다.
- 커밋을 보내는 바로 그 순간에 취소가 오는 경우는 돌리지 않았다. psycopg가 커밋의 답을 기다리다 취소되면 반영 여부를 모르는 채 연결이 닫힌다. 위의 (2), (3)이 이 경우도 덮는다.

## 로그인 (Keycloak)

단계 2의 것이다. 띄워서 토큰을 받고, 지금의 도구 경계와 만나는 곳을 보았다(`d_identity.py`).

```
[keycloak] 개발 모드로 떴다. 26초, 메모리 806.4MiB / 15.71GiB
[keycloak] 사용자의 토큰 받기: HTTP 200
[keycloak] 서명 알고리즘 RS256, PyJWT로 확인됨. 클레임: {"iss": "http://127.0.0.1:18080/realms/aiagenthub", "aud": "account", "sub": "ec7cf803-44f9-4dbd-b6ee-db84d0b3bfc8", "preferred_username": "finance-01", "sid": "aLg2uC8YZmg7rOr1miTiNbFD", "azp": "aiagenthub-api", "act": null, "run_id": null}
    realm_access.roles: ['offline_access', 'uma_authorization', 'default-roles-aiagenthub', 'budget-approver'], ...
[gateway+keycloak] 규칙 그대로: (호출 실패) MCPError | MCP 서버에서 실행 0번(누적)
    감사 기록의 tools/call 줄: {"http.status": 400, "reason": "Authorization", "error": "mcp: authorization denied for tool: get_budget_status", "audit.user": "1932f5a7-...", "audit.agent": null, "audit.session_id": "6sS4NwRnc58VLWKbmRuZMR9J", "audit.run_id": null}
[gateway+keycloak] require 규칙을 뺌: 결과: ... | MCP 서버에서 실행 1번(누적)
```

**알게 된 것.**

- 클라우드 세션에서 Docker Hub의 `keycloak/keycloak:26.8.4`가 받아지고 개발 모드(`start-dev`)로 26초에 뜬다. 메모리는 800MiB쯤이다. 영역, 클라이언트, 사용자, 역할을 관리 API로 만들 수 있다. 운영 모드(`start`, 외부 DB, TLS)는 돌려 보지 않았다.
- **Keycloak의 토큰은 도구 토큰이 될 수 없다.** 계약(`contracts/gateway/token.schema.json`)의 다섯 값 가운데 `act.sub`(에이전트)와 `run_id`가 없고, `sid`는 있지만 뜻이 다르다(Keycloak의 로그인 세션이고 UUID 꼴도 아니다). 게이트웨이의 `require` 규칙이 거부했다. 규칙을 빼면 통과하지만 감사 기록의 `audit.session_id`에 Keycloak의 세션이 들어가고 에이전트와 실행이 빈다.
- 그래서 붙이는 길은 둘이다.

| 후보 | 내용 | 판단 |
|---|---|---|
| 1. 진입 API가 Keycloak의 토큰을 확인하고, 도구 토큰은 지금처럼 스스로 낸다 | 도구 경계와 검사 서비스, 감사 기록은 바뀌지 않는다. 바뀌는 것은 진입 API가 사용자를 아는 방법(헤더 → 확인한 토큰의 `sub`)뿐이다 | **권한다.** 확인하는 부분은 돌려 봄(PyJWT가 Keycloak의 공개 키로 RS256 서명, 발급자, 대상을 확인했다) |
| 2. Keycloak이 도구 토큰을 낸다(토큰 교환) | 진입 API가 사용자의 토큰을 Keycloak에서 에이전트의 것으로 바꾼다 | 돌리지 않음. `run_id`와 우리 세션 id를 Keycloak의 토큰에 넣으려면 매퍼를 만들어야 하고, 토큰을 호출마다 새로 받는 지금의 방식(`tool_token`을 부를 때마다 새 토큰)이 Keycloak 왕복이 된다 |

- agentgateway는 공개 키를 주소에서 받을 수 있고(`jwks.url`) 발급자를 여럿 둘 수 있다(`providers[]`). Keycloak의 RS256 토큰을 주소의 키로 확인했다(돌려 봄). 후보 1에서는 쓰지 않는다. 게이트웨이가 믿는 발급자는 진입 API 하나로 남는다.
- **`sub`는 사용자 이름이 아니라 UUID다.** 사용자 이름은 `preferred_username`에 있다. 감사 기록의 사용자, 정책의 책임자 자료, 승인 줄이 어느 쪽을 쓸지 하나로 정해야 한다. `sub`는 바뀌지 않고 사람이 읽기 어렵다. 영역을 새로 만들면 같은 사용자의 `sub`가 달라진다(두 번 돌린 값이 달랐다).
- 역할은 `realm_access.roles`에, 부서 같은 속성은 매퍼를 달아야 토큰에 나온다(사용자에 `department` 속성을 넣었지만 토큰에는 없었다). 책임자와 부서의 관계를 Keycloak에 둘지 OPA의 자료로 둘지는 T-083이 정한다.
- 확인에 쓴 비밀번호 방식(`grant_type=password`)은 시험용이다. 화면에서 로그인하는 흐름(인가 코드)은 돌려 보지 않았다. 채팅 화면이 없는 지금은 명령줄이나 시험이 토큰을 받아 진입 API에 넘기는 모습이 된다.
- 세션 소유자의 확인(세션 id를 아는 누구나 재개하는 것을 막기)은 진입 API가 세션을 만든 `sub`를 기록하고 견주면 된다. Keycloak이 해 주는 것이 아니다.
- 발급자 주소(`iss`)는 Keycloak이 불린 주소에서 나온다. 컨테이너 이름으로 부르면 `iss`도 그 이름이 된다. 진입 API가 견줄 값을 배치마다 설정으로 받아야 한다.

## 금고 (OpenBao)

단계 2의 것이다. 띄워서 PostgreSQL의 임시 역할을 받아 보았다(`d_identity.py`).

```
[openbao] 개발 모드로 떴다. 1초, 메모리 20.09MiB / 15.71GiB
[openbao] database 비밀 엔진 켜기: HTTP 204
[openbao] PostgreSQL 18.7 연결 설정: HTTP 204
[openbao] 역할 만들기: HTTP 204
[openbao] 좁은 토큰으로 자격증명 받기: HTTP 200, 임대 60초, 사용자 이름 v-token-ledger…
[openbao] 좁은 토큰으로 연결 설정 읽기: HTTP 403
[openbao] 받은 자격증명으로 접속해 한 줄 넣었다: (1,)
[openbao] 임대 거두기: HTTP 204
[openbao] 거둔 뒤에도 이미 열린 접속은 살아 있다
[openbao] 거둔 뒤 새 접속: OperationalError
```

**알게 된 것.**

- 클라우드 세션에서 Docker Hub의 `openbao/openbao:2.7.4`가 받아지고 개발 모드로 바로 뜬다. PostgreSQL 18.7에 임시 역할을 만들고(`IN ROLE ledger_writer`로 권한을 물려받게 했다), 임대를 거두면 그 역할을 지운다.
- **거둬도 이미 열린 접속은 살아 있다.** 새 접속만 막힌다. 원장 MCP 서버는 연결 풀을 쓰므로, 임대가 끝나기 전에 새 자격증명으로 풀을 바꾸는 일과 옛 접속을 닫는 일을 직접 만들어야 한다. 풀의 접속 수명을 임대보다 짧게 두는 방법도 있다. 돌려 보지 않았다.
- **"호출별 자격증명"의 크기를 정해야 한다.** 받을 때마다 PostgreSQL에 역할이 하나 생긴다. 도구 호출마다 받으면 호출마다 `CREATE ROLE`과 새 접속이다. 서비스가 뜰 때 받아 임대를 늘려 가며 쓰는 것이 PoC의 크기에 맞아 보인다. 기준 구조 4절의 "호출별 자격증명 주입"과 어느 쪽이 맞는지는 T-083이 정한다.
- 원장 MCP 서버가 OpenBao에 자기를 증명할 방법이 필요하다. 확인에서는 관리 토큰으로 좁은 토큰(그 경로 하나만 읽는 정책)을 만들어 썼다. 그 좁은 토큰을 서비스에 어떻게 넣는지가 "첫 비밀" 문제이고, Compose에서는 파일로 붙이는 것 말고 뾰족한 방법이 없다(AppRole도 같은 문제다). Kubernetes라면 서비스 계정으로 푼다. 돌려 보지 않았다.
- OpenBao가 PostgreSQL에 붙는 관리 자격증명(역할을 만들 수 있는 것)도 비밀이다. 지금의 `migrate`가 쓰는 관리 역할과 나눌지 정해야 한다.
- 개발 모드는 메모리에 저장하고 봉인이 풀린 채 뜬다. 운영 모드의 저장소(Raft), 봉인 풀기, 다시 띄운 뒤의 절차는 돌려 보지 않았다. 폐쇄망 배치에서는 봉인을 누가 푸는지가 운영 절차가 된다.
- 게이트웨이의 서명 키(`tool-token.pem`)나 모델 키도 금고로 옮길 후보지만 보지 않았다. PRD의 범위는 DB 자격증명이다.

## 라이선스

판단 기준은 ADR-0009다. 따로 띄우는 서비스는 서비스 자체의 라이선스만 허용 목록으로 보고, 내부 구성품은 AGPL, SSPL, BUSL, 독점 라이선스, 상용 키가 있을 때만 사람에게 묻는다. 셋 모두 고치지 않고 따로 띄운다. 우리 코드에 새로 넣는 패키지는 이 확인에서 없었다(OPA는 HTTP로, OpenBao도 HTTP로 불렀고 Keycloak의 토큰은 이미 있는 PyJWT로 확인했다).

**훑은 방법.** Docker Hub의 이미지를 받아 syft 1.58.0으로 구성품 목록을 만들고(`licenses_sbom.py`가 센다), Go 모듈은 syft가 라이선스를 읽지 못해 모듈마다 proxy.golang.org에서 소스를 받아 뿌리의 라이선스 파일을 글로 분류했다(`licenses_go.py`). 글에 든 낱말로 한 어림이고 판독이 아니다.

```
docker save <이미지> -o image.tar
docker run --rm -v $PWD:/w anchore/syft:latest scan docker-archive:/w/image.tar -o syft-json=/w/image.json
python3 docs/spikes/control-min/licenses_sbom.py image.json
python3 docs/spikes/control-min/licenses_go.py image.json
```

| 이미지 | 서비스의 라이선스 | 바탕 | 훑은 범위 | 허용 목록 밖의 내부 구성품 | 물을 것 |
|---|---|---|---|---|---|
| `openpolicyagent/opa:1.23.3-static` (`sha256:897ef5d4…`) | Apache-2.0 | Wolfi (apk 2개) | Go 모듈 85개 | 없다. MIT 32, Apache-2.0 24, BSD 계열 25, 섞인 것 3, MPL-2.0 1 | 없다 |
| `openpolicyagent/opa:1.23.3-envoy-static` (`sha256:cd0dbfdd…`) | Apache-2.0 | Wolfi (apk 2개) | Go 모듈 92개 | 없다. 위에 Envoy 관련 모듈 일곱이 더해진다(Apache-2.0, BSD) | 없다 |
| `openbao/openbao:2.7.4` (`sha256:6e7c059d…`) | MPL-2.0 | Alpine 3.25 (apk 28개) | Go 모듈 288개, apk 28개 | apk: GPL-2.0-only 8(busybox, apk-tools 등), GPL-2.0-or-later 2, NCSA 1. Go: CC0 1, **라이선스 파일이 없는 모듈 1**(`github.com/yeqown/reedsolomon` v1.0.0) | **하나** (아래) |
| `keycloak/keycloak:26.8.4` (`sha256:d6fa62cd…`) | Apache-2.0 | **Red Hat Enterprise Linux 9.9**(UBI, rpm 44개) | 자바 묶음 517개, rpm 44개 | rpm: GPL과 LGPL 계열 여럿(bash, coreutils, glibc 등), OpenJDK 21(GPL-2.0, Classpath 예외). 자바: MySQL Connector/J 26.7.0(GPL-2.0-only), MariaDB 드라이버와 JNA(LGPL-2.1), EPL-2.0/EPL-1.0, EDL-1.0. **바탕 이미지의 약관(Red Hat UBI EULA)** | **하나** (아래) |

- **AGPL, SSPL, BUSL은 세 이미지 어디에도 없다.** 라이선스 키가 필요한 것도 없다. OpenBao에 든 HashiCorp의 모듈 41개는 MPL-2.0 35개, MIT 5개, 묶음 고지 파일 1개(아래의 `vic`)이고 BUSL로 바뀐 것은 없다.
- GPL과 LGPL 계열의 운영체제 패키지와 드라이버는 ADR-0009의 묻는 범위가 아니다. 이미지를 고치지 않고 쓴다.

**물을 것 둘.** 카드 하나로 모아 물었다(2026-12-30, T-082 스레드).

1. **Keycloak 공식 이미지의 바탕은 Red Hat UBI 9(micro)다.** UBI에는 Red Hat의 약관이 따른다. 무료로 쓰고 다시 배포할 수 있고 구독이나 키가 필요 없지만, 오픈소스 라이선스가 아니다. ScanCode는 "Proprietary Free"로 분류한다(`rh-ubi-eula-2019`). 조건은 다시 배포할 때 약관을 함께 주는 것, 고친 이미지에서 Red Hat 상표를 빼는 것, 수출 통제다. 이미지 안에는 약관 파일이 없고(`/licenses` 없음) 이미지의 표시(`org.opencontainers.image.licenses`)는 Apache-2.0이다. 피하려면 Keycloak의 배포 파일을 다른 바탕 이미지에 올려 직접 만든다.
2. **OpenBao에 든 Go 모듈 `github.com/yeqown/reedsolomon` v1.0.0에 라이선스 파일이 없다.** QR 코드를 그리는 `github.com/yeqown/go-qrcode`(MIT)가 쓰는 오류 정정 코드이고, OpenBao에서는 TOTP의 QR 그림에 쓰인다. 같은 작성자의 것이지만 이 모듈의 소스에는 라이선스 표시가 없다. 피할 방법은 OpenBao를 쓰지 않거나 그 기능을 뺀 채 직접 빌드하는 것뿐이다.

**답.** 아직 받지 못했다. 권장안은 "둘 다 그대로 쓰기"다. 답을 받으면 사람 결정의 ADR로 남긴다. 단계 1(OPA)은 이 답에 걸리지 않는다.

**확인하지 못한 것.**

- Keycloak의 자바 묶음 517개 가운데 207개는 syft가 라이선스를 읽지 못했다. 묶음의 이름으로 보면 smallrye 49, Keycloak 자신 39, wildfly 29, OpenTelemetry와 gRPC 30쯤, vertx 10, jboss 10 등이고 알려진 것은 모두 Apache-2.0 계열이지만 하나씩 확인하지 않았다. infinispan 7개는 라이선스 칸에 해시만 있었다(Apache-2.0으로 알려져 있다).
- OpenBao의 `github.com/hashicorp/vic`는 라이선스 파일 자리에 묶음 고지 파일(1.1MB)이 있어 분류되지 않았다. 원 저장소(vmware/vic)는 Apache-2.0으로 알려져 있다. `github.com/boltdb/bolt`는 판이 읽히지 않아 받지 않았다(MIT로 알려져 있다).
- Go 표준 라이브러리(BSD-3-Clause)는 셈에서 뺐다.
- UBI 약관의 원문은 Red Hat의 사이트에서 읽지 않고 ScanCode의 사본과 요약으로 보았다.
- Quay(`quay.io/keycloak/keycloak`)의 이미지가 Docker Hub의 것과 같은지는 보지 않았다.

## 기준 구조와 견주기

- 도구 경계는 agentgateway 그대로이고, "승인과 멱등 처리는 직접 구현"이라는 기준 구조의 메모도 그대로다. 직접 만들 것은 승인 줄과 그 표, 하네스의 멈춤, 원장의 키 처리, 검사 서비스의 OPA 연결과 기록 범위다.
- OPA, Keycloak, OpenBao는 기준 스택의 "자격증명·정책" 줄에 있는 그대로다. 다른 것으로 바꿀 까닭을 찾지 못했다.
- 그래서 `docs/01-architecture-baseline.md`는 고치지 않았고 ADR도 쓰지 않았다. 사람 결정(L0)에 닿는 것은 위 "라이선스"의 물음 하나다.

## 확인하지 못한 것 (모음)

| 항목 | 무엇을 | 왜 |
|---|---|---|
| 승인 | 경계가 승인 줄을 만들고 하네스가 그 답을 보고 멈추는 흐름 | 설계가 정해져야 한다. 하네스가 줄을 만드는 쪽만 돌렸다 |
| 승인 | `Command(resume=...)`, `HumanInTheLoopMiddleware` | 코드만 읽었다 |
| 승인 | 진입 API를 얹은 흐름(실행 상태, 409, 이벤트 저장) | 하네스만 돌렸다. 계약이 바뀌어야 해서 진입 API는 고치지 않았다 |
| 정책 | `extAuthz`에서 OPA와 게이트웨이의 본문 해석이 갈리는 입력 | 권하지 않는 후보라 더 보지 않았다 |
| 정책 | OPA의 쓰는 API를 막는 설정, 묶음(bundle)으로 정책 주기 | 돌리지 않았다 |
| 정책 | 진짜 검사 서비스에 OPA를 붙인 것 | 흉내로 자리만 보았다. 진짜 서비스의 5초 안에 드는지는 구현에서 잰다 |
| 한 번만 | 원장이 키로 한 번만 반영하는 것 | 돌리지 않았다. 흔한 방법이다 |
| 한 번만 | HTTP 5xx에 클라이언트가 다시 보내는지 | 연결 끊김 둘과 시간 초과만 보았다 |
| 상한 | 쓰기 도구만 세는 통, 게이트웨이 여럿 | 돌리지 않았다 |
| 끊김 | 커밋하는 순간의 취소 | 때를 맞추기 어렵다 |
| 로그인 | 화면 로그인, 토큰 교환, 운영 모드 | 개발 모드와 비밀번호 방식만 돌렸다 |
| 금고 | 운영 모드, 봉인, 임대 갱신과 풀 바꾸기, 서비스의 첫 비밀 | 개발 모드에서 받고 거두기만 돌렸다 |
| 환경 | GitHub CI에서 세 이미지가 받아지고 뜨는지 | 클라우드 세션에서만 돌렸다 |
