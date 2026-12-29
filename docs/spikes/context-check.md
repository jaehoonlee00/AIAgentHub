# 컨텍스트 계층을 붙일 자리 확인 (T-033)

- 확인한 날: 2026-12-29
- 확인한 곳: 이 저장소의 클라우드 세션. M1의 구성에 버릴 코드 `docs/spikes/context-min/`을 얹어 돌렸다
- 버전: deepagents 0.7.58, langchain 1.7.1, agentgateway 1.8.1, mcp 2.4.1, PostgreSQL 18.7, Langfuse 4.106.0 (모두 M1과 같다)
- 처음에는 `main`의 daf5202에서 돌렸고, T-027(게이트웨이의 시간 제한, 5cb48e7)이 들어온 뒤 다시 맞춰 네 스크립트를 한 번 더 돌렸다. 결과는 같다
- "돌려 봄"은 아래 "돌리는 법"의 명령을 실행해 본 것이고, "코드만 읽음"은 설치된 패키지나 배포된 소스를 읽은 것이다

부착 지점 다섯(`docs/01-architecture-baseline.md` 5절) 가운데 B, C, D, E를 보았다. A(원본)는 Git에 두는 파일이라 확인할 것이 없다. 시연 시나리오가 정해지기 전이라 용어 넷(편성, 집행, 약정, 가용 잔액)과 초과 집행액, 모의 도구 `request_budget_transfer`로 확인했다. 어떻게 만들지는 T-034가 정한다. 여기의 "후보"는 권고이고 결정이 아니다.

## 요약

- **새 외부 구성요소는 필요 없다.** 제안서(`docs/prd/m2-proposal.md` 2.3절)가 본 대로다. 네 지점 모두 M1에 이미 있는 것(하네스의 미들웨어, agentgateway의 설정, PostgreSQL, Langfuse)으로 돌았다. 새 의존성도 없다. 그래서 사람에게 물을 라이선스가 없다.
- **기준 구조와 다른 점은 없다.** `docs/01-architecture-baseline.md`는 고치지 않았다.
- B 주입: 하네스의 미들웨어 목록에서 경계 미들웨어 **앞**에 하나를 더하면 된다. M1이 뺀 내장 기능(요약, 파일 도구)에 기대지 않는다. Deep Agents의 내장 기능인 메모리와 스킬은 이 용도에 맞지 않는다.
- C 검증: 도구 인자만 보는 검사는 agentgateway의 `mcpGuardrails`로 설정만으로 된다. **`mcpAuthorization` 규칙에서는 인자를 볼 수 없다.** 원장의 상태를 봐야 하는 전제 조건은 게이트웨이의 설정만으로는 안 되고 직접 만들어야 한다.
- D 조회: YAML의 정의를 SQL 한 문장으로 만들어 지금의 읽기 전용 역할로 돌릴 수 있다. 정의만 바꾸면 값이 따라 바뀐다. 계산식을 YAML에 두는 것이 헌장 원칙 3과 맞는지는 T-034가 정해야 한다(아래 D의 "정할 것").
- E 기록: 정의의 참조를 스팬 속성 `langfuse.observation.metadata.<키>`로 넣으면 Langfuse의 화면과 API에서 그 값으로 찾아진다. 계약의 다른 속성처럼 이름만 붙이면 화면의 검색으로는 찾기 어렵다.
- 가장 불확실했던 것은 C였고, 실제로 예상과 달랐다(인자를 보는 규칙의 자리, 거부가 감사 기록에 읽히는 모습).

## 돌리는 법

저장소 루트에서 돌린다. 의존성은 저장소의 `uv.lock` 그대로다. 따로 잠근 것이 없다.

```
uv sync --locked --all-packages
docker run -d --name ctxmin-pg -e POSTGRES_PASSWORD=local-only -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql postgres:18.7
uv run --no-sync python docs/spikes/context-min/b_inject.py
AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh) uv run --no-sync python docs/spikes/context-min/c_gateway.py
uv run --no-sync python docs/spikes/context-min/d_query.py
python3 infra/langfuse/make_secrets.py
docker compose --project-directory . -f infra/langfuse/compose.yaml up --detach --wait
uv run --no-sync python docs/spikes/context-min/e_record.py
```

- `context-min/context.yaml`은 확인용으로 지어낸 조각이다. 컨텍스트 패키지의 형식이 아니다.
- `b_inject.py`는 하네스의 시험 도구(`services/harness/tests/conftest.py`)를, `e_record.py`는 `infra/langfuse/verify.py`를 빌려 쓴다. 그 파일들이 바뀌면 돌지 않을 수 있다.
- 클라우드 세션에서는 Docker 데몬을 먼저 띄운다(`dockerd`).

## B 주입

**물음.** 하네스의 어느 자리에서 요청마다 조각을 골라 넣을 수 있는가. M1은 Deep Agents의 내장 기능 여럿을 뺐다(ADR-T013-01).

**붙일 자리의 후보.**

| 후보 | 내용 | 판단 |
|---|---|---|
| 1. 미들웨어의 `awrap_model_call` | 모델을 부를 때마다 `request.override(system_message=...)`로 지침 뒤에 조각을 붙인다 | **권한다.** 돌려 봄 |
| 2. `create_deep_agent(system_prompt=...)` | 하네스는 실행마다 에이전트를 새로 만들므로(`runtime.py`의 `_events`) 그때 지침에 붙인다 | 된다(코드만 읽음). 실행 중에는 바꿀 수 없고, 도구 결과를 보고 고를 수 없다 |
| 3. Deep Agents의 `memory=` | AGENTS.md 형식의 파일을 지침에 넣는다 | 맞지 않는다(코드만 읽음). 고르지 않고 전부 넣는다. 처음 한 번 읽어 세션의 상태에 저장하므로 정의를 고쳐도 그 세션에는 옛 글이 간다. 지침이 모델에게 `edit_file`로 고치라고 안내하는데 M1은 그 도구를 뺐다 |
| 4. Deep Agents의 `skills=` | 이름과 설명만 보이고 본문은 모델이 `read_file`로 읽는다 | 맞지 않는다(코드만 읽음). M1은 `read_file`을 뺐다. 게이트웨이를 거치지 않는 도구다 |
| 5. 대화에 메시지로 넣기 | `before_model`에서 상태에 메시지를 더한다 | 권하지 않는다(돌리지 않음). 체크포인트에 남아 정의를 고쳐도 옛 글이 대화에 남는다 |

**돌려 본 것**(`b_inject.py`). 하네스 코드는 고치지 않고 `runtime.create_deep_agent`를 감싸 M1의 목록 `[files, boundary]`에 미들웨어 하나를 끼웠다. 프로필, 체크포인터(PostgreSQL), 가짜 모델과 가짜 게이트웨이는 하네스의 시험과 같다. 에이전트의 지침은 용어 절을 뺀 한 문장으로 바꿨다.

```
[통과] 질문에 맞는 용어만 지침 뒤에 붙어 실행의 모델 호출 넷에 모두 갔다: ['allocated@4045665e', 'spent@4cd85d56', 'committed@9d824e20', 'available_balance@d7dd8e1b']
[통과] 모델에 보인 도구는 에이전트 정의의 셋 그대로다
[통과] 경계 미들웨어 앞에 두면 chat 스팬의 입력에도 조각이 남는다
[통과] 같은 세션의 다음 질문에는 다른 조각이 가고, 앞의 조각은 저장된 대화에 없다: ['allocated@4045665e', 'spent@4cd85d56', 'overspent@7f53efa0']
[통과] 패키지를 고치면 다시 띄우지 않아도 다음 실행에 반영되고 참조가 바뀐다: ['allocated@4045665e', 'spent@4cd85d56', 'overspent@77eb038a']
[통과] 맞는 용어가 없으면 지침만 간다
[통과] 실패한 실행을 재개해도 조각이 다시 붙는다
[통과] 경계 미들웨어 뒤에 두면 모델에는 가지만 chat 스팬의 입력에는 남지 않는다
```

**알게 된 것.**

- 순서가 중요하다. `create_deep_agent(middleware=[...])`에 준 목록에서 앞에 있는 것이 바깥을 감싼다. 조각을 넣는 미들웨어가 `BoundaryMiddleware`보다 뒤에 있으면 모델에는 가는데 `chat` 스팬의 `gen_ai.input.messages`에는 남지 않는다. 계약(`contracts/telemetry/`)은 이 속성을 "모델에 보낸 메시지"라고 했으므로 앞에 둬야 한다. 같은 미들웨어 안에서 하는 것도 방법이다.
- 시스템 메시지는 체크포인트의 대화에 들어가지 않는다. 그래서 조각은 실행마다, 모델 호출마다 새로 만들어지고, 재개한 실행은 **재개하는 때의 정의**로 돈다. 처음 실행과 재개한 실행의 정의가 다를 수 있으므로 어떤 정의가 갔는지는 실행마다 기록해야 한다(E).
- 고르는 방법은 확인 대상이 아니었다. 확인용 코드는 마지막 질문에 용어의 이름이나 별칭이 나오는지만 본다. 이 방법은 "그럼 영업2팀은?"처럼 용어가 없는 후속 질문에 아무것도 붙이지 못한다. T-034가 정할 것이다: 앞 대화까지 볼지, 패키지가 작은 동안은 전부 넣을지. 임베딩이나 모델로 고르는 방법은 모델 호출이 늘거나 임베딩 엔드포인트가 새로 필요하다.
- 지금 `packages/agent-defs/expense-agent/AGENTS.md`의 "용어" 절이 같은 뜻을 이미 담고 있다. 패키지로 옮기면 두 곳에 있게 되므로 어느 쪽을 원본으로 할지 정해야 한다.

**확인하지 못한 것.** 실제 모델이 붙인 정의를 따라 답을 바꾸는지는 보지 않았다. 가짜 모델로 모델에 간 요청만 보았다. 강제 종료 뒤의 재개는 돌리지 않았고, 모델 호출이 실패한 실행의 재개만 돌렸다.

## C 검증

**물음.** 도구 호출의 입력과 전제 조건을 도구 경계에서 검사할 수 있는가. agentgateway의 규칙으로 되는 범위와 직접 만들어야 하는 범위.

**돌려 본 것**(`c_gateway.py`). `context.yaml`의 행동 계약에서 입력 규칙 둘(보내는 부서와 받는 부서가 다르다, 금액이 5,000,000원 이하다)을 CEL로 옮겨 `services/gateway/config.test.yaml`의 사본에 더하고 실제 agentgateway 1.8.1을 띄웠다. 옮기는 일은 인자 이름 앞에 경로를 붙이는 것뿐이다. 두 자리에 넣어 보았고, 대조군으로 인자를 건드리지 않는 `require` 규칙도 띄웠다.

| 넣은 자리 | 결과 |
|---|---|
| `mcpAuthorization`의 `require` 규칙 (`mcp.tool.arguments.amount <= 5000000`) | **쓸 수 없다.** 계약에 맞는 호출까지 모두 거부되고, 도구가 목록에서도 사라진다 |
| 대조군: 같은 자리의 `require` 규칙 (`mcp.tool.name != "request_budget_transfer" \|\| true`) | 도구가 목록에 나오고 호출이 MCP 서버까지 간다. 위의 거부는 규칙의 자리 탓이 아니라 인자를 읽지 못해서다 |
| `mcpGuardrails`의 `expression` 처리기 (`mcp.params.arguments.amount`) | 된다. 아래 표 |

`mcpAuthorization`이 안 되는 이유는 소스에서 확인했다(코드만 읽음). 권한 판정에 넘기는 값에 도구의 대상과 이름만 있고 인자가 없다(`crates/agentgateway/src/mcp/mod.rs`의 `impl From<&ResourceType> for MCPInfo`). `mcp.tool.arguments`는 감사 기록(`accessLog`)에서만 값이 있다. 문서(`schema/cel.md`)만 보면 쓸 수 있는 것처럼 보인다.

`mcpGuardrails`로 띄웠을 때의 호출별 결과다. "모델에게 갈 글"은 하네스가 쓰는 통로(`aiagenthub_harness.gateway`)로 불러 본 것이다.

| 호출 | MCP 서버에서 실행 | 모델에게 갈 글 | 감사 기록 |
|---|---|---|---|
| 계약에 맞는 호출 | 됨 | 도구의 결과 | `reason` 없음, `audit.is_error: false` |
| 같은 부서끼리 | 안 됨 | 규칙에 적은 글 (`different_departments: 보내는 부서와 받는 부서가 같다.`) | `reason: MCP`, `error: mcp: mcpGuardrails rejected: …`, `http.status: 200` |
| 한도를 넘는 금액 | 안 됨 | 규칙에 적은 글 | 위와 같다 |
| 금액이 글자(`"6000000"`) | 안 됨 | 고정 문구(도구를 부르지 못했다) | `reason: MCP`, `error: mcp: mcpGuardrails rejected: guardrail check failed` |
| 금액이 없음 | 안 됨 | 고정 문구 | 위와 같다 |
| 잔액보다 큰 금액 (MCP 서버가 검사) | 안 됨(서버가 거절) | 서버가 준 글 | `reason` 없음, `audit.is_error: true` |

**알게 된 것.**

- 게이트웨이가 막은 호출은 MCP 서버에 닿지 않는다. 규칙을 계산하다 오류가 나면(형이 다르거나 인자가 없음) 통과시키지 않고 막는다.
- 규칙에 적은 거부 글은 도구의 오류 결과(`isError`)로 돌아와 M1의 하네스에서 고치지 않아도 모델에게 간다. 모델이 이유를 알고 고쳐 부를 수 있다. 계산 오류는 JSON-RPC 오류라 고정 문구가 간다.
- **감사 기록의 "읽기" 표가 맞지 않게 된다.** `mcpGuardrails`가 막은 호출은 `reason: MCP`라서 `contracts/gateway/README.md`의 표로는 "허용, 실패"로 읽힌다. 실제로는 실행되지 않았다. 이 방법을 쓰면 표에 `error`가 `mcp: mcpGuardrails rejected:`로 시작하는 줄을 "거부, 실행 안 됨"으로 더해야 한다. 어느 규칙이 막았는지는 `error`의 글에만 있다.
- 처리기를 더해도 도구 목록에는 영향이 없다.
- `services/gateway/check_config.py`는 두 설정이 기준 설정과 `allow` 규칙 말고는 같기를 요구한다. 처리기를 더하려면 기준 설정과 검사를 함께 고쳐야 한다(`docs/03-workflow.md`의 "계약 먼저"의 예외).

**설정으로 되는 범위와 직접 만들 범위.**

| 검사 | 방법 | 확인 |
|---|---|---|
| 인자끼리의 관계, 값의 범위, 글의 모양 | `mcpGuardrails`의 `expression` 처리기. 행동 계약에서 CEL로 옮기는 생성기와, 설정이 계약과 같은지 보는 검사는 직접 만든다 | 돌려 봄 |
| 인자의 형식(JSON Schema) | 지금처럼 MCP 서버가 `inputSchema`로 본다. 게이트웨이가 도구의 `inputSchema`로 인자를 검사하는 설정은 찾지 못했다 | M1에서 확인됨 |
| 업무 자료를 봐야 하는 전제 조건(가용 잔액이 충분한가) | 게이트웨이의 CEL은 원장을 볼 수 없다. 후보: (가) MCP 서버가 실행 직전에 검사하고 `isError`로 답한다. (나) `mcpGuardrails`의 `remote` 처리기가 gRPC 서비스(`agentgateway.dev.ext_mcp.ExtMcp/CheckRequest`)를 부른다. 그 서비스는 직접 만든다. (다) `extAuthz`로 OPA 같은 정책 서비스를 부른다 | (가)만 돌려 봄. (나)와 (다)는 설정 문서와 소스만 읽음 |

(가)는 새 서비스가 없고 검사와 실행이 한 트랜잭션에 있을 수 있다. 다만 통제가 도구 경계가 아니라 서버 안에 있게 된다(헌장 원칙 2). (나)와 (다)는 경계에 모으지만 새 서비스가 생기고, 검사한 때와 실행하는 때 사이에 자료가 바뀔 수 있다. 쓰기 도구는 M2에서 열리지 않았으므로(ADR-0012) 전제 조건을 어디까지 할지는 PRD와 T-034가 정한다.

**확인하지 못한 것.** `remote` 처리기와 `extAuthz`는 띄우지 않았다. `transform`(인자나 결과를 고쳐 쓰는 처리기)도 돌리지 않았다. 응답 쪽 처리기로 결과를 검사하는 것도 보지 않았다.

## D 조회

**물음.** 의미 모델에 정의한 조회를 MCP 서버와 PostgreSQL 사이에 두는 방법.

**후보.**

| 후보 | 정의를 바꾸는 방법 | 판단 |
|---|---|---|
| 1. MCP 서버가 YAML에서 SQL을 만든다 | YAML만 고친다. DB는 그대로다 | 돌려 봄. 지금의 `ledger_reader` 역할로 된다 |
| 2. PostgreSQL의 뷰(`semantic` 스키마) | 마이그레이션. `contracts/db/`와 `db/`, 권한을 한 PR에서 고친다 | 돌려 봄. 값은 같다. 정의를 바꾸는 것이 DB 변경이 된다 |
| 3. 읽는 값은 코드에 두고 YAML에는 계산식만 둔다 | 식만 바꾸면 YAML, 새 값이 필요하면 코드 | 돌리지 않음. 1의 일부다. YAML에 SQL이 없다 |
| 4. 시맨틱 계층 제품(Cube, MetricFlow 등) | 그 제품의 형식 | 보지 않았다. 새 서비스이고 기준 구조 5절은 YAML과 PostgreSQL로 먼저 하라고 했다 |

**돌려 본 것**(`d_query.py`). `db/`의 마이그레이션과 시드로 원장을 만들고, `context.yaml`의 조회 `budget_status`를 SQL 한 문장으로 만들어 `ledger_reader`로 돌렸다.

```
[통과] 조회 하나가 M1의 get_budget_status와 같은 값을 준다: {'allocated': 6000000, 'spent': Decimal('6450000'), 'committed': Decimal('300000'), 'available_balance': Decimal('-750000'), 'overspent': Decimal('450000')}
[통과] 정의(formula)만 바꾸면 값과 정의 참조가 함께 바뀐다: -750000 → -450000, available_balance@d7dd8e1b → available_balance@6732bd9a
[통과] 예산이 없는 조건은 편성이 NULL이라 찾지 못한 것과 0원이 구분된다: {'allocated': None, 'spent': Decimal('0'), 'committed': Decimal('0'), 'available_balance': None, 'overspent': Decimal('0')}
[통과] formula 검사가 막는다: formula에 쓸 수 없는 글자: '; DROP TABLE ledger.budgets'
[통과] formula 검사가 막는다: formula에 쓸 수 없는 글자: 'SELECT 1)'
[통과] formula 검사가 막는다: formula에 모르는 이름: pg_sleep
[통과] measures에 쓰기 문장을 넣으면 하위 조회 자리라 문법 오류다: SyntaxError
[통과] 읽기 전용 역할은 직접 보내도 쓰지 못한다: InsufficientPrivilege
[통과] 뷰로 두는 방법: 읽기 전용 역할은 뷰를 만들지 못한다: InsufficientPrivilege
[통과] 뷰로 두는 방법: 권한을 따로 주기 전에는 읽지 못한다: InsufficientPrivilege
[통과] 뷰로 두는 방법: 관리 역할이 뷰와 권한을 만든 뒤에는 같은 값을 준다
```

**알게 된 것.**

- 가용 잔액의 식에서 약정을 빼면 값이 -750,000에서 -450,000으로 바뀐다. 코드는 그대로다. 정의의 참조(내용의 해시)도 함께 바뀌어, 어떤 정의로 계산했는지를 결과와 함께 내보낼 수 있다.
- PostgreSQL은 `bigint`의 합을 `numeric`으로 준다. 파이썬에서 `Decimal`이 되므로 도구 결과(JSON의 정수)로 내려면 식이나 코드에서 `bigint`로 바꿔야 한다.
- 조회 조건은 이름 붙인 인자(`%(department)s`)로만 들어가 모델이 준 값이 SQL에 섞이지 않는다. 계산식은 이름, 정수, 사칙연산만 받게 검사할 수 있다. 원장에서 값을 읽는 SQL(`measures`)은 검사하지 않았다. 이것은 코드처럼 검토받는 글로 봐야 하고, 마지막 막이는 읽기 전용 역할이다.
- 조회의 시간 제한과 같은 시점 읽기(M1의 `REPEATABLE READ`)는 문장이 하나가 되면 한 문장 안에서 지켜진다. 돌려서 확인하지는 않았다.

**정할 것(T-034).** 헌장 원칙 3은 "조회 경로, 계산, 검증, 권한은 도구와 코드에 둔다"고 했다. 한편 M2의 PRD 작업은 "정의를 바꾸면 코드 수정 없이 답이 따라 바뀌는 것"을 기준으로 다루라고 했다. 계산식이 YAML에 있어야 뒤의 것이 된다. 원칙 3이 말하는 정의 계층은 모델이 읽는 에이전트 정의와 스킬이고, 컨텍스트 패키지의 매핑은 도구가 실행하는 자료이므로 어긋나지 않는다고 본다. 이것은 내 해석이다. T-034가 ADR로 정하고, 해석이 갈리면 사람에게 묻는다.

**확인하지 못한 것.** 실제 MCP 서버(`services/mcp-servers/expense-ledger`)에 넣어 게이트웨이를 거쳐 부르지는 않았다. 출장별 목록이나 규정 점검처럼 행이 여럿인 조회는 만들지 않았다.

## E 기록

**물음.** 어떤 정의로 답했는지를 스팬에 넣었을 때 Langfuse에서 보이고 찾아지는가.

**돌려 본 것**(`e_record.py`). Langfuse 4.106.0을 띄우고 계약의 스팬 셋(실행, 모델 호출, 도구 호출)을 두 번 보냈다. 두 트레이스는 가용 잔액의 정의 참조만 다르다. 참조를 넣는 자리 넷을 견주었다.

```
보낸 참조: ['available_balance@36b3b42e', 'committed@9d824e20'] ['available_balance@2d366153', 'committed@9d824e20']
1. 이름만 붙인 속성(attributes.* 키), 포함: ['앞 정의/AGENT', '앞 정의/GENERATION', '앞 정의/TOOL']
2. 메타데이터 키 하나에 이은 값, 포함: ['앞 정의/AGENT', '앞 정의/GENERATION', '앞 정의/TOOL']
2. 메타데이터 키 하나에 이은 값, 같음: []
3. 용어마다 메타데이터 키, 같음: ['앞 정의/AGENT', '앞 정의/GENERATION', '앞 정의/TOOL']
4. 트레이스 태그: ['앞 정의/AGENT']
[통과] 바뀌지 않은 약정의 참조로는 두 트레이스가 모두 나온다: 6
[통과] 가용 잔액의 앞 정의로 찾으면 앞 트레이스의 스팬 셋만 나온다
```

| 넣는 자리 | API(`/api/public/v2/observations`의 `filter`) | 화면의 검색창 |
|---|---|---|
| 1. `aiagenthub.context.definitions`(JSON 배열을 글로) | 키 `attributes.aiagenthub.context.definitions`의 "포함"으로 찾아진다 | `metadata.attributes.aiagenthub.context.definitions:36b3b42e`로는 0건. 검색창은 "같음"으로 찾는다 |
| 2. `langfuse.observation.metadata.context_definitions`(쉼표로 이은 글) | "포함"으로 찾아진다. "같음"으로는 안 된다 | 보지 않음 |
| 3. `langfuse.observation.metadata.context_<용어>` = 버전 | "같음"으로 찾아진다 | `metadata.context_available_balance:36b3b42e`로 앞 트레이스의 스팬 셋만 나온다 |
| 4. `langfuse.trace.tags` | 태그를 넣은 스팬(뿌리)만 나온다 | 보지 않음 |

화면에서 3번으로 찾은 모습을 찍은 그림은 저장소에 넣지 않았다. Claude 프로젝트의 파일 `t-033/langfuse-definition-search.png`에 있고 저장소만 보는 세션은 볼 수 없다. 다시 보려면 `e_record.py`가 마지막에 찍는 글을 Tracing 화면의 검색창에 넣는다. 관측의 Metadata 열에 `context_available_balance`가 맨 위 키로 나온다.

**알게 된 것.**

- 권하는 것은 3번이다. 용어마다 키 하나, 값은 정의의 버전이다. 화면과 API 모두 "같음"으로 찾아진다. 2번을 함께 넣으면 한 스팬에 쓰인 정의를 한눈에 본다.
- Langfuse는 접두사가 없는 속성을 `metadata.attributes.<이름>` 아래에 둔다. 공식 문서는 이 값이 직접 걸러지지 않는다고 적었는데, 4.106.0의 API에서는 걸러졌다. 문서와 다른 동작이라 기대지 않는 편이 낫다.
- `langfuse.*` 접두사는 Langfuse에 묶인 이름이다. 계약(`contracts/telemetry/span-attributes.schema.json`)은 지금 `gen_ai.*`와 `aiagenthub.*`만 쓴다. 중립적인 이름 하나와 Langfuse용 이름을 함께 넣을지 T-034가 정한다. 스키마는 `additionalProperties`를 막지 않아 속성을 더해도 M1의 시험은 깨지지 않는다(스키마만 읽음).
- 태그는 트레이스에 붙는 값이라 뿌리 스팬이 전송되지 못하면(강제 종료) 남지 않는다. M1의 계약이 모든 스팬에 `session.id`를 넣는 것과 같은 이유로, 정의의 참조도 그 정의를 쓴 스팬(모델 호출, 도구 호출)에 넣어야 한다.
- 무엇을 기록할지는 둘로 나뉜다. 모델에 넣은 정의(B)는 하네스가 `chat` 스팬에 넣을 수 있다. 조회에 쓴 정의(D)는 MCP 서버가 안다. 하네스의 `execute_tool` 스팬에 넣으려면 도구 결과가 정의의 참조를 함께 돌려줘야 한다. 결과의 어느 자리에 넣을지는 `contracts/tools/`의 일이다.

**확인하지 못한 것.** 하네스가 실제로 보낸 스팬이 아니라 시험 스팬으로 보았다. 화면의 검색창에서 "포함"으로 찾는 방법과 왼쪽 Filters의 Metadata 항목은 써 보지 않았다. 정의의 참조가 수십 개일 때 키가 그만큼 늘어도 되는지는 보지 않았다.

## 새 의존성과 라이선스

새 구성요소가 없다. 확인용 코드가 쓴 패키지(`pyyaml`, `psycopg`, `pyjwt`, `cryptography`, `fastmcp`, `mcp`, `uvicorn`, `langchain`과 이 저장소의 `aiagenthub_harness`, `aiagenthub_db`, `expense_ledger`)는 모두 저장소의 `uv.lock`에 이미 있고 T-003에서 훑었다(`docs/spikes/stack-check.md`). 서비스도 M1의 것(agentgateway, PostgreSQL, Langfuse) 그대로다. 사람에게 물을 것이 없다.

나중에 필요해질 수 있는 것은 아래다. 지금은 들이지 않았고, 들이는 작업에서 훑는다.

| 쓰게 될 때 | 구성요소 | 지금 아는 것 |
|---|---|---|
| C의 전제 조건을 게이트웨이의 `remote` 처리기로 할 때 | gRPC 서버 라이브러리(`grpcio` 등) | 훑지 않았다 |
| C의 전제 조건을 정책 서비스로 할 때 | OPA 1.23.3 | Apache-2.0(`stack-check.md`). 이미지에 든 구성품은 훑지 않았다 |
| B에서 임베딩으로 고를 때 | 임베딩 모델과 엔드포인트 | 보지 않았다 |

## T-034에 넘기는 것

- B: 조각을 넣는 미들웨어는 `BoundaryMiddleware` 앞이나 안에 둔다. 고르는 방법, `AGENTS.md`의 용어 절과의 관계를 정한다.
- C: 인자를 보는 규칙은 `mcpAuthorization`에 넣지 않는다. `mcpGuardrails`를 쓰면 기준 설정, 설정 검사, 감사 기록의 "읽기" 표를 함께 고친다. 도구 경계에 닿으므로 `security-reviewer` 검토가 필요하다.
- D: 계산식을 YAML에 둘지(헌장 원칙 3의 해석)와 후보 1, 2, 3 가운데 무엇으로 할지 정한다. 도구 결과에 정의의 참조를 넣을 자리를 정한다.
- E: 속성 이름과, Langfuse용 접두사를 계약에 넣을지 정한다.
