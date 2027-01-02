# 정책

누가 전용을 신청하고 누가 승인해도 되는지를 정하는 약속이다. M3에서 생겼다(T-083). 판정은 OPA 1.23.3이 내고, 묻는 쪽은 둘이다. 검사 서비스(신청)와 승인 창구(승인, 거절, 목록, M4부터 처리 기록의 조회)다. 이렇게 정한 이유는 `docs/decisions/ADR-T083-05-policy-engine-and-control-declaration.md`에 있다.

| 파일 | 내용 |
|---|---|
| `org.schema.json` | 정책의 자료. 한도, 사용자의 역할, 책임지는 부서 |
| `input.schema.json` | 정책에 묻는 물음 |
| `result.schema.json` | 정책의 판정. `identity_source`는 아래 "자료의 방식을 확인하기"에 있다 |
| `controls.schema.json` | 통제 선언. 통제를 거쳐야 하는 도구의 목록 |

정책의 글(Rego), 자료, 통제 선언은 `packages/policy/`에 둔다(`docs/04-module-map.md`). 이 디렉터리를 고치는 PR은 권한에 닿는 변경이므로 `security-reviewer` 검토를 받는다.

```
packages/policy/
  transfer.rego            # package aiagenthub.transfer. 규칙 request, decide, list. M4에서 view를 더한다
  authz.rego               # package system.authz. OPA의 API 가운데 열어 둘 것
  data/aiagenthub/org/data.json   # 자료(org.schema.json). OPA는 디렉터리의 자리로 data.aiagenthub.org를 정한다
  data-token/aiagenthub/org/data.json   # 단계 2의 자료(identity_source: token, users는 빈 것). T-106이 만든다
  controls.yaml            # 통제 선언(controls.schema.json). OPA가 아니라 검사 서비스가 읽는다
  tests/                   # opa test로 도는 시험
```

## 규칙

`docs/prd/prd-m3.md` 4.3절의 다섯이다. 값(사용자의 이름, 부서의 이름, 한도)은 자료에만 있고 Rego와 서비스의 코드에는 없다.

| 물음(`rule`) | 허용 | 거부의 사유 |
|---|---|---|
| `request` | `subject`가 `finance_officer` 역할을 갖고, `arguments.amount`가 1 이상의 정수이며 한도 이하다 | 역할이 없으면 `not_requester`. 역할은 있는데 한도를 넘으면 `over_limit`. 금액이 수가 아니거나 그 밖이면 `not_permitted` |
| `decide` | `request.transfer.from_department`가 `subject`가 책임지는 부서이고, `subject.id`가 `request.requested_by`와 다르다 | 책임지는 부서가 아니면 `not_budget_owner`. 책임자인데 자기 신청이면 `self_approval`. 그 밖이면 `not_permitted` |
| `list` | `subject`가 책임지는 부서가 하나라도 있다. `departments`에 그 부서들을 돌려준다 | 책임지는 부서가 없으면 `not_budget_owner`. 그 밖이면 `not_permitted` |
| `view` (M4부터) | `request`가 있고 다음 가운데 하나다. `subject.id`가 `request.requested_by`와 같다. `request.from_department`가 `subject`가 책임지는 부서다. `subject`가 `session_operator` 역할을 갖는다 | `request`가 `null`이거나 셋 다 아니면 `not_related`. 그 밖이면 `not_permitted` |

- **`view`는 처리 기록을 볼 사람을 정한다**(ADR-0019, ADR-T128-03). `packages/policy/`에는 아직 없다. 구현하는 작업이 규칙(`transfer.rego`), 열어 둘 경로(`authz.rego`의 `POST /v1/data/aiagenthub/transfer/view`), `opa test`를 한 PR에 넣는다. 승인 창구가 묻기 전에 병합한다.
  - 신청한 사람인지는 글자로 견준다. 물음의 `requested_by`가 글이 아니거나 비어 있으면 맞지 않는 것이다. `subject.id`도 같다. 없는 값끼리 같다고 보지 않는다.
  - 자료의 방식을 확인하는 것(아래)은 `decide`, `list`와 같다. 승인 창구가 `oidc`이면 답의 `identity_source`가 `token`이어야 한다.
  - 없는 번호에도 묻는다. 묻지 않고 404를 주면 정책이 내려가 있을 때 있는 번호는 503, 없는 번호는 404가 되어 번호가 있는지 드러난다.
  - 사유는 로그에도 답에도 싣지 않는다. 부른 사람에게는 모두 404다.
  - 단계 1의 자료에는 `session_operator`가 없다. 그대로 둔다. 콘솔은 로그인이 있는 구성에만 붙는다.
- 승인과 거절은 같은 규칙으로 본다(`action`은 기록과 뒷날의 규칙을 위해 넘긴다).
- 사유를 정하는 차례는 표에 적힌 차례다. 역할이 없는 사람이 한도를 넘겨 신청하면 `not_requester`다. 한도를 넘었는지를 권한이 없는 사람에게 알려 주지 않는다.
- 금액은 수인지부터 본다. Rego에서 `null <= 3000000`은 참이다(OPA 1.23.3에서 확인). 수인지 보지 않으면 금액이 `null`인 신청이 한도를 지난다.
- **정의되지 않은 것은 거부다.** 규칙마다 기본값을 `{"allow": false, "reason": "not_permitted"}`로 둔다. 자료에 없는 사용자, 모르는 `rule`, 빠진 항목이 모두 여기로 온다. 그래서 `not_requester`와 `not_budget_owner`는 아는 사용자에게만 나온다. 자료에 없는 이름은 세 규칙 모두 `not_permitted`다. 세부는 `docs/decisions/ADR-T087-01-policy-verdict-details.md`에 있다.
- 정책은 부서가 있는 부서인지, 두 칸이 같은 비목인지, 잔액이 충분한지를 보지 않는다. 그것은 행동 계약이 본다(`contracts/gateway/README.md`).

## 자료

- `identity_source`가 `policy_data`이면(단계 1) 역할과 책임지는 부서를 자료의 `users`에서 읽는다. **물음의 `subject.roles`와 `subject.owns`는 읽지 않는다.** 물음에 "재무 담당자"를 끼워 넣어도 판정이 바뀌지 않는다(확인했다. `docs/architecture/m3.md` 10절).
- 자료는 구성마다 하나다. 단계 1의 구성과 시험 구성은 `data/`를, 단계 2의 구성은 `data-token/`을 OPA의 자료 디렉터리로 붙인다. 붙이는 자리는 `/policy/data` 그대로이고 원본만 바뀐다. OPA를 띄우는 명령은 바꾸지 않는다. 두 디렉터리를 함께 붙이지 않는다(같은 자리에 두 자료가 겹쳐 OPA가 읽기를 거부한다). 계약의 예에 든 `data_version`은 `data/`의 판과 견준다. `data-token/`의 자료는 한도가 `data/`의 것과 같고 `users`가 `{}`다. `make check`의 정책 검사가 두 자료를 모두 본다(형식, `token`이면 `users`가 빈 것, 두 자료의 한도가 같은 것. T-106이 `scripts/check_policy.py`에 넣는다). **단계 2의 구성(`IDENTITY_MODE=oidc`)에 `data/`를 붙이면 안 된다**(`contracts/identity/README.md`의 "방식"). 붙으면 신청, 승인, 목록이 모두 닫힌다(아래 "자료의 방식을 확인하기").
- `token`이면(단계 2) 물음의 `subject.roles`와 `subject.owns`에서 읽고 `users`는 비어 있어야 한다. 실리지 않은 값은 빈 목록으로 읽는다. 역할이 빈 신청(운영자가 재개한 실행)은 `not_requester`다(ADR-0017). 이 값은 로그인 토큰에서 온 것이어야 한다. 접수의 물음에는 진입 API가 도구 토큰에 옮겨 싣고 게이트웨이가 검사 서비스에 넘긴 값이(`contracts/gateway/README.md`의 "역할과 부서를 싣는 길"), 승인의 물음에는 승인 창구가 로그인 토큰에서 읽은 값이 온다(`contracts/identity/README.md`). 묻는 쪽은 형식에 맞는 값만 넣는다. 정책은 형식을 다시 보지 않는다.
- `owns`의 부서 이름은 컨텍스트 패키지(`finance-budget`)에 정의된 부서의 이름과 글자까지 같아야 한다. 별칭은 안 된다. `make check`가 본다(아래 "검사").
- 자료의 판(`data_version`)은 OPA가 계산해 판정마다 함께 돌려준다. 묻는 쪽은 그 값을 기록에 옮겨 적기만 하고 스스로 계산하지 않는다. 같은 값을 파일에서 얻으려면 자료를 키 순서로, 빈칸 없이, 한글을 그대로 둔 JSON으로 적어 SHA-256을 구한다(파이썬에서는 `json.dumps(자료, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`. OPA 1.23.3과 같은 값이 나오는 것을 한글이 든 자료로 확인했다).
- 정책의 글(Rego)의 판은 판정에 싣지 않는다. Git의 커밋이 대신한다(`docs/prd/prd-m3.md` 6절의 "리뷰를 거친 판").
- 한도를 바꾸려면 자료를 고치고 OPA를 다시 띄운다. 도는 동안에는 다시 읽지 않는다(아래 "OPA를 띄우는 방법").

## 묻는 방법

- `POST {POLICY_URL}/v1/data/aiagenthub/transfer/<rule>`에 `{"input": …}`을 보낸다. `input`의 형식은 `input.schema.json`이다. `rule`은 경로와 `input.rule`에 같은 값을 넣는다.
- 답의 `result`가 `result.schema.json`에 맞고 `allow`가 글자 그대로 `true`일 때만 허용이다. 그 밖은 모두 거부다. OPA는 정의되지 않은 경로에 200과 빈 객체(`{}`)로 답한다. 이것은 판정을 받지 못한 것이다.
- 주소에 질의 인자를 붙이지 않는다. `?explain=full` 같은 인자는 판정에 쓰인 자료를 답에 싣기 때문에, 인자가 붙은 요청은 열어 둔 경로여도 401이다.
- 기다리는 시간은 **1초**다. 다시 묻지 않는다.

| 받지 못한 판정 | 사유 |
|---|---|
| 연결하지 못했다, 끊겼다 | `policy_unavailable` |
| 1초 안에 답이 없다 | `policy_timeout` |
| 200이 아니다, JSON이 아니다, `result`가 없거나 형식에 맞지 않는다 | `policy_invalid` |

- 물음에 넣는 `subject.id`는 토큰에서 온 값이다. 검사 서비스는 게이트웨이가 준 `metadata_context.user`를, 승인 창구는 인증에서 얻은 사용자를 넣는다. 요청의 본문, 도구의 입력, 모델의 글에서 온 값을 `subject`에 넣지 않는다.
- `decide`의 `request`는 저장된 신청에서 읽은 값이다.
- 묻는 쪽은 판정을 받은 뒤 자기 기록을 남긴다. 검사 서비스는 판정 기록(`contracts/gateway/contract-decision.schema.json`의 `policy`), 승인 창구는 승인 창구의 기록(`contracts/approvals/approval-record.schema.json`)이다. OPA의 판정 로그(`decision_logs`)는 켜지 않는다. 물음에 금액과 부서가 들어 있어 기록이 둘로 갈리기 때문이다.

### 자료의 방식을 확인하기 (단계 2부터)

T-106이 구현한다. 이유는 `docs/decisions/ADR-T120-01-policy-answer-carries-identity-source.md`에 있다.

정책의 판정마다 그 판정에 쓴 자료의 `identity_source`가 함께 온다. `data_version`과 같은 자리에서 OPA가 붙인다. 로그인 토큰의 신원으로 물은 쪽은 이 값이 `token`일 때만 판정을 쓴다.

| 묻는 쪽 | 견주는 때 | `token`이 아니면 |
|---|---|---|
| 승인 창구 | `IDENTITY_MODE`가 `oidc`이면 언제나. `decide`, `list`, `view` 모두 | 503 `policy_unavailable`. 결정이면 기록의 `attempt`에 `policy.outcome`이 `unchecked`, `reason`이 `policy_invalid` |
| 검사 서비스 | 도구 토큰의 `roles`와 `owns`가 실려 왔으면 언제나. **빈 목록이어도 실려 온 것이다**(`contracts/gateway/README.md`의 "역할과 부서를 싣는 길") | `policy_unchecked policy_invalid`. 판정 기록의 `policy`도 `unchecked`, `policy_invalid` |

- **`allow`보다 먼저 본다.** 허용이든 거부든 다른 방식의 자료로 낸 판정은 받지 못한 판정이다. 거부의 사유를 전하지 않는다. 사유의 새 이름을 만들지 않고 `policy_invalid`(물은 것에 맞는 판정이 아니다)로 적는다. 다른 `policy_invalid`와는 `policy.unchecked` 로그의 `detail`이 `identity_source`인 것으로 가린다.
- 그 밖의 때(승인 창구가 `header`, 도구 토큰에 두 클레임이 없음)에는 값을 견주지 않는다. 답의 형식만 본다. 단계 1의 판정은 지금과 같다. 단계 1의 물음에 `token`의 자료가 붙으면 지금처럼 정책이 거부한다.
- `identity_source`가 없거나 두 값 밖이면 형식에 맞지 않는 답이고, 어느 방식에서든 `policy_invalid`다. 자료를 읽지 못한 OPA의 기본값(`data_version`이 없는 답)과 같다.
- 견주는 값은 OPA의 답에서만 읽는다. 묻는 쪽이 자료의 파일을 읽어 견주지 않는다. 파일과 OPA가 읽은 것이 다를 수 있다.

## OPA를 띄우는 방법

- `packages/policy/`에서 `opa run --server --addr :8181 --authorization=basic --log-format=json --skip-version-check transfer.rego authz.rego data`로 띄운다. 세 경로는 읽기 전용으로 붙인다. `--watch`를 쓰지 않는다.
- **OPA에는 `transfer.rego`, `authz.rego`, `data` 셋만 넘긴다. `packages/policy/` 전체를 넘기지 않는다.** 전체를 넘기면 `controls.yaml`이 OPA의 자료로 읽히고 자료가 `data.data.aiagenthub.org`가 되어, 모든 판정이 `data_version` 없는 기본값(`policy_invalid`)이 된다(OPA 1.23.3에서 확인).
- `--skip-version-check`가 없으면 `opa run`은 뜰 때 GitHub에 새 판이 있는지 묻는다(OPA 1.23.3의 `opa run --help`). 모델 엔드포인트 말고는 바깥을 부르지 않으므로 끈다.
- OPA의 REST API에는 기본으로 인증이 없고 정책과 자료를 고치는 API(`PUT /v1/policies`, `PUT /v1/data`)가 열려 있다. `--authorization=basic`과 `system.authz`로 **`POST /v1/data/aiagenthub/transfer/request`, `…/decide`, `…/list`와 `GET /health`만** 허용한다(M4의 구현이 `…/view`를 더한다). `aiagenthub` 아래를 접두사로 열지 않는다(`POST /v1/data/aiagenthub/org`가 자료 전체를 돌려주지 않게). 자료와 정책을 읽거나 고치는 요청, `POST /v1/query`, `POST /v1/data`는 401이다(확인했다).
- OPA는 네트워크 `policy`와 `policy-approval`에만 붙이고 호스트에 포트를 열지 않는다. 앞의 것에는 검사 서비스만, 뒤의 것에는 승인 창구만 함께 붙는다(ADR-T095-01). `runtime`, 게이트웨이, 원장 MCP 서버에서는 닿지 않는다.
- 부른 쪽을 인증하지 않는다. 그 두 네트워크에 붙은 것은 누구나 물을 수 있다. 물어서 알 수 있는 것은 판정과 자료의 판이다.

## 통제 선언

`controls.yaml`은 **통제를 거쳐야 하는 도구**를 적는다. M2에서는 계약을 지운 패키지로도 검사 서비스가 뜨고 모든 호출을 통과시켰다(`docs/architecture/m2.md` 8절). 쓰기 도구를 열면서 이것을 닫는다.

```yaml
tools:
  request_budget_transfer:
    policy: request
    contract: required
    intake_key: required
```

검사 서비스는 시작할 때 이 파일을 읽고(`CONTROLS_FILE`), 아래를 지킨다.

- 선언된 도구에 `contract: required`인데 컨텍스트 패키지에 그 도구의 행동 계약이 없으면 **뜨지 않는다**.
- 거꾸로 컨텍스트 패키지에 행동 계약이 있는 도구가 선언에 없어도 **뜨지 않는다**(T-094가 더했다). 선언이 비었거나 낡은 채 붙으면 계약이 걸린 쓰기 도구가 정책 없이 지나가기 때문이다. 그래서 계약이 있는 도구와 선언된 도구는 언제나 같다(`contracts/gateway/README.md`의 "판정의 순서").
- 선언된 도구의 호출은 정책의 허용과 계약의 통과를 **모두** 받아야 넘어간다. 허용 규칙에 없어 보이는 호출도 넘기지 않고 스스로 거부한다(`contracts/gateway/README.md`의 "판정의 순서"). 게이트웨이와 검사 서비스가 다른 허용 규칙을 보게 되어도, 선언된 도구는 둘 다 허용해야만 실행된다.
- 선언되지 않은 도구는 M2처럼 다룬다.

`make check`는 아래를 본다(아래 "검사").

## 검사

`make check`가 보아야 하는 것이다. 구현은 정책을 넣는 작업이 한다.

1. 자료가 `org.schema.json`에, 통제 선언이 `controls.schema.json`에 맞는다.
2. 자료의 `owns`에 든 부서가 모두 컨텍스트 패키지에 정의된 부서의 이름이다(`docs/prd/prd-m3.md` 4.3절).
3. `identity_source`가 `token`이면 `users`가 비어 있다.
4. 어느 에이전트에든 허용된 도구(운영 설정과 시험 설정의 `allow`) 가운데 도구 계약의 `annotations.readOnlyHint`가 `true`가 아닌 것은 모두 통제 선언에 있다. 쓰기 도구를 허용하면서 통제를 빠뜨릴 수 없게 한다.
5. 통제 선언의 도구는 모두 `contracts/tools/`에 있는 도구다.
6. Rego의 시험(`opa test`)이 통과한다. OPA 바이너리가 필요하다. `make check`가 받는 방법은 구현하는 작업이 정하고(agentgateway를 받는 방법과 같게), 받지 못하면 건너뛰지 않고 실패한다.
7. 컨텍스트 패키지에 행동 계약이 있는 도구와 통제 선언의 도구가 같다. 어긋난 채로는 검사 서비스가 뜨지 않으므로(위 "통제 선언") 띄우기 전에 알게 한다.
