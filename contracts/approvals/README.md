# 승인 창구와 전용의 실행

접수된 전용 신청을 사람이 승인하거나 거절하고, 승인된 전용이 원장에 한 번 반영되는 길의 약속이다. M3에서 생겼다(T-083). 이유는 `docs/decisions/ADR-T083-04-approval-desk-and-writer.md`에, 전체 흐름은 `docs/architecture/m3.md` 2절에 있다.

| 파일 | 내용 | 만드는 쪽 → 쓰는 쪽 |
|---|---|---|
| `openapi.yaml` | 승인 창구의 API | `services/approvals/` → 승인권자(명령), `evals/` |
| `writer.openapi.yaml` | 전용의 실행 서비스의 API. 내부에서만 부른다 | `services/mcp-servers/expense-ledger/` → `services/approvals/` |
| `approval-record.schema.json` | 승인 창구의 기록 | `services/approvals/` → `evals/` |

```
승인권자 ──HTTP──> 승인 창구 ──(1) 묻기──> OPA
                      │  (2) 기록(fsync)
                      └──(3) HTTP──> 실행 서비스 ──ledger_writer──> PostgreSQL(ledger)
```

## 두 서비스가 나눠 갖는 것

| | 승인 창구 (`services/approvals/`) | 실행 서비스 (`expense-ledger-writer`) |
|---|---|---|
| 하는 일 | 사람을 인증한다. 정책에 묻는다. 기록을 남긴다. 실행 서비스를 부른다 | 신청을 읽는다. 승인이나 거절을 적는다. 전용을 실행한다 |
| 아는 것 | 누가 요청했는가 | 원장의 표와 지표의 식 |
| 모르는 것 | 원장의 SQL, DB의 자격증명 | 누가 승인해도 되는가(정책), 사람의 인증 |
| 가진 비밀 | 없다(단계 2에서도 Keycloak의 공개 키뿐이다. 주소에서 읽고 비밀이 아니다) | `ledger_writer`의 접속 주소. 단계 2에서는 그 대신 자기 역할 하나만 읽는 금고의 토큰(`contracts/vault/README.md`) |
| 닿는 곳 | OPA, 실행 서비스. 단계 2에서는 Keycloak(공개 키 읽기) | PostgreSQL. 단계 2에서는 금고 |

- 실행 서비스는 원장 MCP 서버와 같은 코드 묶음(`services/mcp-servers/expense-ledger/`)의 다른 실행 파일이다. 지표를 계산하는 코드와 패키지를 읽는 코드를 함께 쓴다. **프로세스와 컨테이너는 따로다.** 원장 MCP 서버(게이트웨이 뒤, 모델의 호출을 받는다)는 쓰기 역할을 갖지 않는다.
- 승인 창구는 DB에 닿지 않는다. 신청을 읽는 것도 실행 서비스를 거친다.

## 승인 창구가 요청 하나를 다루는 순서

승인과 거절이 같다. 어느 줄에서 끝나든 그 아래는 하지 않는다.

| 순서 | 하는 일 | 걸리면 |
|---|---|---|
| 1 | 사람을 인증한다. `IDENTITY_MODE`가 `header`이면(단계 1) `X-User-Id`, `oidc`이면(단계 2) Keycloak의 로그인 토큰이다(`contracts/identity/README.md`). `header`에서 `Authorization`을 실은 요청은 `X-User-Id`가 함께 있어도 받지 않는다. `oidc`에서는 `X-User-Id`를 읽지 않는다 | 401. `header`는 `missing_identity`, `oidc`는 `invalid_token`. `oidc`에서 공개 키를 읽지 못해 확인하지 못하면 503 `identity_unavailable` |
| 2 | 경로와 본문의 형식을 본다. 거절이면 사유가 있어야 하고 본문은 8KiB까지다 | 400 `invalid_request` |
| 3 | 실행 서비스에서 신청을 읽는다. 3초를 기다린다 | 없으면 4번을 `list`로 물어 책임지는 부서가 있는 사람에게만 404, 아니면 403(판정을 받지 못하면 503 `policy_unavailable`). 닿지 못하거나 쓸 수 있는 답을 받지 못하면 503 `ledger_unavailable`. 단계 2에서 실행 서비스가 503 `credentials_unavailable`로 답했으면 같은 코드의 503 |
| 4 | 정책에 묻는다(`decide`). `request`에는 3번에서 읽은 값을 넣는다 | 여기서는 끝나지 않는다. 허용, 거부, 받지 못함을 들고 5번으로 간다 |
| 5 | 기록에 `attempt` 한 줄을 쓰고 디스크까지 내린다. 4번의 판정이 무엇이든 쓴다 | 쓰지 못하면 503 `record_failed` |
| | 4번의 판정이 허용이 아니면 여기서 끝난다 | 거부면 403 `not_permitted`. 받지 못했으면 503 `policy_unavailable` |
| 6 | 실행 서비스를 부른다(`approve`나 `reject`). `decided_by`는 1번의 사람, `decision_id`는 5번의 값이다 | 409면 409 `already_decided`. 503 `ledger_unavailable`이거나 연결하지 못했으면 503 `ledger_unavailable`. 503 `credentials_unavailable`이면(단계 2) 같은 코드의 503. 답을 받지 못하면 503 `execution_unknown`. 아래 "실행 서비스의 답을 읽는 방법"에 모두 있다 |
| 7 | 기록에 `result` 한 줄을 쓴다 | 쓰지 못해도 답은 6번의 결과다. `approval.record_failed`(`error`) 로그를 남긴다 |
| 8 | 지금의 신청을 200으로 돌려준다 | |

- **거부된 시도도 5번에서 기록한다.** 권한이 없는 사람의 시도, 판정을 받지 못한 시도가 기록에 남는다. 5번을 쓰지 못하면 거부된 시도에도 503 `record_failed`로 답한다. 이때 403을 주지 않는다. 기록 없이 판정을 알려 주지 않으려는 것이다.
- **5번이 6번보다 먼저다.** 기록을 쓸 수 없으면 승인이 받아들여지지 않고 원장도 신청도 그대로다(AC-M3-15의 (나)). 기록 파일은 줄을 쓸 때마다 이어 쓰게 열고, 열기와 쓰기와 `fsync`의 오류를 모두 실패로 본다. 검사 서비스의 판정 기록과 같다. 열어 둔 채로 쓰면 파일이 지워지거나 디렉터리를 쓸 수 없게 된 뒤에도 쓰기가 성공해, 기록이 아무도 보지 못하는 곳에 쌓인다. 기록의 자리에 심볼릭 링크가 있으면 따라가지 않고 실패로 본다.
- **승인의 답이 `approved`일 수 있다.** 실행 서비스가 승인은 적었지만 실행을 마치지 못했을 때다(잠금이나 문장의 시간 초과, 그사이 DB가 끊김). 실행 서비스는 200으로 `approved`, `applied: false`인 신청을 주고 승인 창구도 그대로 200으로 준다. `result`의 `status`는 `approved`다. **승인은 받아들여졌고** 실행 서비스가 30초 안에 사람 없이 마친다. 이 뒤의 거절은 409다. 승인권자의 화면(명령 줄)은 `approved`를 "승인됐고 실행을 기다린다"로 보여 준다.
- 7번을 쓰지 못한 실행은 되돌리지 않는다. 이미 원장에 반영됐다. 결과는 신청 줄에 있고(`status`, `decided_by`, `decision_id`), `attempt` 줄이 그 결정을 가리킨다.
- 정책은 신청의 상태를 보지 않는다. 끝난 신청에 대한 요청도 4번을 거친다. 권한이 없는 사람은 신청이 어떤 상태든 403이다.
- 이미 같은 쪽으로 결정된 신청(승인된 것의 승인, 거절된 것의 거절)에는 실행 서비스가 지금의 신청을 그대로 돌려준다. 승인 창구는 200으로 답한다. 이때 신청 줄의 `decided_by`와 `decision_id`는 **처음의 결정**이다. 두 번째 요청의 `attempt`와 `result`는 기록에 남지만 신청 줄을 바꾸지 않는다.
- 같은 승인 둘이 동시에 와도 실행은 한 번이다. 실행 서비스의 조건부 갱신과 DB의 제약이 정한다(`contracts/db/README.md`의 "전용").
- 목록과 신청 하나의 조회(`GET`)는 정책의 `list`로 묻고, 돌려받은 부서로 실행 서비스에서 읽는다. 신청 하나는 읽은 뒤 보내는 부서가 그 부서들에 없으면 403 `not_permitted`이고 `reason`은 `not_budget_owner`다. 그래서 책임지는 부서가 있는 사람은 남의 부서의 신청 번호(403)와 없는 번호(404)를 구별할 수 있다. 받아들였다(`docs/architecture/m3.md` 6절의 "남는 위험"). 조회는 기록에 남기지 않는다. 조회가 본 것이 무엇인지는 감사의 범위 밖이다(`docs/architecture/m3.md` 8절).
- **단계 2에서 정책의 물음의 `subject`는 모두 로그인 토큰에서 온다.** `id`는 `preferred_username`, `roles`는 `aiagenthub_roles`, `owns`는 `aiagenthub_owns`다. 없는 클레임은 빈 목록으로 넣는다. 4번의 `decide`와 조회의 `list`가 같다. **정책의 답의 `identity_source`가 `token`이 아니면 판정을 받지 못한 것이다**(`contracts/policy/README.md`의 "자료의 방식을 확인하기"). 결정과 조회가 모두 503 `policy_unavailable`이고, 결정이면 `attempt`의 `policy`가 `unchecked`, `policy_invalid`다. 기록(`approval-record.schema.json`)의 사람도 그 `id`다. 역할과 부서는 기록에 적지 않는다. 정책의 판정과 자료의 판은 지금처럼 남는다. `header`에서는 `id`만 넣는다.
- 자기 승인은 정책이 `subject.id`와 신청 줄의 `requested_by`를 글자로 견줘 막고(4번), 실행 서비스와 DB가 한 번 더 막는다. 두 값은 단계 2에서 모두 로그인 토큰의 `preferred_username`에서 나온다. 신청 쪽은 진입 API가 도구 토큰의 `sub`에 실은 값이다. Keycloak이 이름을 소문자로 저장하므로 대소문자로 갈리지 않는다(`docs/spikes/stage-two-check.md`).
- 승인 창구는 받은 요청의 본문에서 신청의 값(금액, 부서, 신청한 사람)을 받지 않는다. 보여 주는 값은 실행 서비스가 저장소에서 읽어 준 것이다. 모델이 답에 적은 요약은 여기에 닿는 길이 없다.

### 실행 서비스의 답을 읽는 방법

승인 창구는 실행 서비스의 답을 형식을 본 뒤에만 쓴다. 200의 본문은 `openapi.yaml`의 `TransferRequest`에 맞고 물은 신청 번호의 것이어야 한다. 오류는 `writer.openapi.yaml`의 코드와 상태가 짝이 맞아야 한다. 부서, 비목, 패키지의 이름에 보이지 않는 글자(아래 "거절 사유"의 범주)가 든 신청은 형식에 맞지 않는 것으로 본다. 승인권자가 보고 결정하는 글이기 때문이다. 맞지 않는 답은 고르거나 고쳐서 보여 주지 않고 답을 받지 못한 것으로 친다.

| 실행 서비스의 답 | 읽기(3번, `GET`) | 결정(6번) | 6번일 때 `result`의 `status`와 `applied` |
|---|---|---|---|
| 200과 형식에 맞는 신청 | 그 신청 | 200. 승인이면 `status`가 `approved`, `executed`, `failed` 가운데 하나, 거절이면 `rejected`여야 한다 | 답의 값 |
| 404 `request_not_found` | 위 표의 3번 | 404 `request_not_found` | 3번에서 읽은 값 |
| 409 `already_decided` | 503 `ledger_unavailable` | 409 `already_decided` | 3번에서 읽은 값. `conflict`가 `true`다 |
| 403 `self_approval` | 503 `ledger_unavailable` | 403 `not_permitted`, `reason`은 `self_approval` | 3번에서 읽은 값 |
| 400 `invalid_request` | 503 `ledger_unavailable` | 400 `invalid_request` | 3번에서 읽은 값 |
| 503 `ledger_unavailable` | 503 `ledger_unavailable` | 503 `ledger_unavailable` | 3번에서 읽은 값 |
| 연결하지 못했다(보낸 것이 없다) | 503 `ledger_unavailable` | 503 `ledger_unavailable` | 3번에서 읽은 값 |
| 그 밖의 모든 것. 시간 초과(읽기 3초, 결정 15초), 보낸 뒤의 끊김, 500, 짝이 맞지 않는 코드, 형식에 맞지 않는 200, 목록에 섞인 묻지 않은 부서나 상태의 신청 | 503 `ledger_unavailable` | 503 `execution_unknown` | `unknown`과 `null` |

- 단계 2에서 표에 한 줄이 더해진다. 실행 서비스의 503 `credentials_unavailable`은 `ledger_unavailable`과 같은 보장(이 요청으로 바뀐 것이 없다)이다. 읽기(3번, `GET`)에서는 503 `credentials_unavailable`, 결정(6번)에서도 503 `credentials_unavailable`이고 `result`에는 3번에서 읽은 값을 적는다. 승인 창구가 이 코드를 모르면 "그 밖의 모든 것"으로 읽어 `execution_unknown`이 되고, 금고가 없어 실행되지 않은 것이 "반영됐을 수 있다"로 전해진다(AC-M3-29). 3번의 읽기에서 이 코드를 받으면 결정은 4번으로 가지 않고 거기서 끝난다. `ledger_unavailable`과 같다.
- "3번에서 읽은 값"은 실행 서비스가 바뀐 것이 없다고 답했을 때 적는다. 3번과 6번 사이에 다른 결정이 끼어들어 409가 됐으면 그 값은 끼어든 결정의 앞의 것이다. `conflict`가 그것을 알리고, 지금의 상태는 신청 줄에 있다.
- 읽기에서는 무엇이 틀렸든 바뀐 것이 없으므로 모두 `ledger_unavailable`이다(실행 서비스가 형식에 맞는 503 `credentials_unavailable`로 답한 때만 위 항목대로 그 코드다). 결정에서는 보낸 뒤의 일을 알 수 없으면 `execution_unknown`이다. 반영되지 않았다고 미루어 답하지 않는다.

## 처리 기록의 조회 (M4부터)

`GET /v1/transfer-requests/{번호}/trail`이다. 까닭은 `docs/decisions/ADR-T128-03-trail-served-by-approval-desk.md`에 있다. 신청 한 건의 기록 넷을 이어 다섯 단계로 준다. 신청한 사람이 자기 신청의 지금 상태를 보는 길도 이것 하나다.

| 순서 | 하는 일 | 걸리면 |
|---|---|---|
| 1 | 사람을 인증한다. 다른 조회와 같다 | 401, 503 `identity_unavailable` |
| 2 | 번호의 형식을 본다 | 400 `invalid_request` |
| 3 | 실행 서비스에서 신청을 읽는다. 3초 | 404면 `request`를 `null`로 두고 4번으로 간다. 그 밖의 실패는 503 `ledger_unavailable`이나 `credentials_unavailable` |
| 4 | 정책에 `view`로 묻는다(`contracts/policy/README.md`) | 거부면 404 `request_not_found`. 판정을 받지 못하면 503 `policy_unavailable`. 신청이 없는데 허용이 오면 판정이 틀린 것이고 503 `policy_unavailable`이다 |
| 5 | 기록 셋을 읽어 잇는다. 셋을 합쳐 5초 | 읽지 못하거나 찾지 못한 것만 `not_found`. 나머지는 준다 |

- **없는 번호, 볼 수 없는 번호의 답은 본문과 헤더까지 같다.** `detail`도 같은 고정 문구다. 로그에도 어느 쪽이었는지 남기지 않는다. 걸리는 시간까지 맞추지는 않지만, 둘 다 실행 서비스와 정책을 한 번씩 거치고 5번 앞에서 끝난다.
- 지금 있는 조회(`GET /v1/transfer-requests/{번호}`)의 403과 404는 바꾸지 않는다. 그래서 책임지는 부서가 있는 사람은 여전히 그 경로로 남의 부서의 번호가 있는지를 안다(`docs/architecture/m3.md` 6절). 신청한 사람과 운영자에게는 새 조회만 열린다.
- **읽기만 한다.** 승인 창구의 기록에 줄을 더하지 않고 `fsync`도 하지 않는다. 누가 보았는지는 남기지 않는다(`docs/prd/prd-m4.md` 7절).

### 잇는 규칙

| 단계 | 기록 | 고르는 줄 |
|---|---|---|
| 판정 | 검사 서비스의 판정 기록(`contracts/gateway/contract-decision.schema.json`) | `call_id`가 신청 줄의 것과 같고, `tool`이 `request_budget_transfer`이고, `user`, `agent`, `session_id`, `run_id`가 신청 줄과 같다 |
| 접수 | 신청 줄 | 번호 |
| 도구 호출 | 게이트웨이의 감사 기록(`contracts/gateway/audit-record.schema.json`) | 판정과 같다. 허용과 결과는 `contracts/gateway/README.md`의 "감사 기록"의 읽기 표로 읽는다 |
| 결정 | 승인 창구의 기록 | `request_id`가 같은 모든 `attempt`. `result`는 `decision_id`로 붙인다. 신청 줄의 `decision_id`와 같은 것이 받아들인 결정이다 |
| 실행 | 신청 줄 | `status`, `applied`, `finished_at`, `failure_reason` |

- **판정과 도구 호출은 맞는 줄이 정확히 하나일 때만 `found`다.** 없거나 둘 이상이면 `not_found`다. `call_id`는 부른 쪽이 정하는 값이라 같은 값의 줄이 더 있을 수 있다. 고르지 않는다. 둘 이상이면 로그 `trail.ambiguous`(`warning`)에 `request_id`와 `source`(`decisions`, `audit`)를 남긴다.
- **기록에서 읽은 값은 믿지 않는 입력이다.** 줄마다 스키마를 보고, 맞지 않는 줄은 건너뛴다. 답에는 `openapi.yaml`의 `Trail`에 적힌 항목만 옮긴다. 감사 기록의 `arguments`, `error`의 글, `trace_id`, 접수 키는 옮기지 않는다.
- 판정 기록의 줄에 `policy`가 없으면(M2의 줄) `not_found`로 본다.
- 정상인 신청에서 값은 `evals/`의 `transfer_trail`과 같아야 한다(AC-M4-08). 신원이 다른 줄이 같은 `call_id`로 섞이면 둘이 다르다. 그 도우미는 `call_id`로만 고른다. 코드는 함께 쓰지 않는다. 시험이 서비스의 답을 시험의 코드로 견주려면 둘이 따로여야 한다. `problems()`가 보는 어긋남(판, 입력, 상태)은 시험의 일이고 조회의 답에 싣지 않는다.
- `decision`의 `not_yet`은 기록을 읽었고 신청이 `pending`일 때만이다. 기록을 읽지 못했으면 `not_found`다. 신청을 읽은 뒤 기록을 읽기 전에 결정이 끼어들면 `not_yet`인데 `attempts`에 허용된 시도가 있을 수 있다. 다시 열면 맞는다. 화면은 그것을 거부된 시도로 적지 않는다.

### 기록 파일을 읽는 권한

| 파일 | 변수 | 붙이는 꼴 | 없을 때 |
|---|---|---|---|
| 감사 기록 | `TRAIL_AUDIT_LOG_PATH` | 게이트웨이의 볼륨을 **읽기 전용으로** | `tool_call`이 `not_found` |
| 판정 기록 | `TRAIL_DECISION_LOG_PATH` | 검사 서비스의 볼륨을 **읽기 전용으로** | `judgement`가 `not_found` |
| 승인 창구의 기록 | `APPROVAL_LOG_PATH` 그대로 | 지금의 볼륨 | `decision`이 `not_found` |

- **두 변수는 필수가 아니다.** 없거나, 파일이 없거나, 읽을 수 없어도 승인 창구는 뜨고 승인과 거절은 그대로 된다. 읽는 쪽의 고장이 "쓰지 못하면 실행하지 않는다"(ADR-T083-07)를 건드리지 않고, 그 규칙이 읽는 쪽을 위해 느슨해지지도 않는다. 단계 1의 구성에는 주지 않는다.
- 두 기록을 쓰는 쪽은 바꾸지 않는다. 볼륨의 주인도 그대로다. 판정 기록의 디렉터리는 승인 창구와 사용자 번호가 같아(10001) 그대로 읽힌다. **감사 기록의 디렉터리(주인 `10002`)는 그룹이 `10004`이고 `750`이며, 승인 창구의 컨테이너에만 그 그룹을 더한다**(`group_add`). 다른 컨테이너에는 볼륨도 그룹도 주지 않는다. `10004`는 어느 이미지의 사용자나 그룹도 아닌 번호다(`10003`은 OPA의 것이다). 구성 시험이 본다.
- 빈 볼륨을 처음 붙일 때만 이미지의 권한이 볼륨으로 옮겨진다. 그 전(`700`)에 만든 감사 기록의 볼륨은 `infra/README.md`의 "감사 기록의 볼륨을 옮기기"로 권한을 바꾼다. 바꾸지 않은 볼륨에서는 `tool_call`이 `not_found`다. 감사 기록의 디렉터리를 누구나 읽게(`755`) 열지 않는다. 새 볼륨에서 이 권한이 옮겨지고, 그룹이 있는 `10001`은 읽되 쓰지 못하고, 그룹이 없는 `10001`은 읽지 못하는 것을 확인했다(T-128. 게이트웨이 대신 같은 주인으로 파일을 쓰는 컨테이너로 보았다).
- 파일은 요청마다 읽는다. 담아 두지 않는다. 파일마다 끝에서 64MiB까지만 본다. 줄 하나가 1MiB를 넘으면 건너뛴다. 심볼릭 링크는 따라가지 않는다. 아직 줄바꿈으로 끝나지 않은 마지막 줄은 읽지 않는다.
- **결정의 길을 막지 않는다.** 읽기는 따로 도는 스레드에서 하고 한꺼번에 둘까지만 한다. 기다리는 시간도 5초에 든다. 스레드는 밖에서 멈추지 못하므로 **읽는 쪽이 줄을 읽는 사이사이 시한을 스스로 보고 멈춘다.** `call_id`나 신청 번호가 글자로 든 줄만 먼저 거르고 그 줄만 JSON과 스키마로 본다. 넘기면 그때까지 읽지 못한 단계가 `not_found`이고 로그 `trail.unreadable`(`warning`)에 `source`와 `error_type`을 남긴다. 기록의 내용은 로그에 넣지 않는다.

## 거절 사유

- 1자 이상 200자 이하의 한 줄이다. 제어 문자(U+0000~U+001F, U+007F~U+009F)와 줄 구분 문자(U+2028, U+2029)는 받지 않는다. 승인 창구가 400으로, 실행 서비스가 400으로, DB가 제약으로 거절한다. 길이는 글자(코드 포인트)로 센다.
- **승인 창구는 여기에 더해 유니코드 일반 범주 Cf와 Cs의 글자를 받지 않는다**(T-092). Cf는 방향 제어 글자(U+202E 등)와 폭 없는 글자(U+200B, U+200D, U+FEFF 등)다. 사유는 승인권자의 화면과 모델에게 가는 요청에 실리는데, 이런 글자는 보이는 글과 읽히는 글을 다르게 만든다. Cs는 짝 없는 서러게이트이고 UTF-8로 실행 서비스에 보내지 못한다. 범주는 승인 창구가 도는 파이썬의 유니코드 자료로 가린다. **실행 서비스와 DB는 Cf를 거르지 않는다**(Cs는 실행 서비스도 400으로 거절한다. T-093의 시험이 본다). 사람의 글이 들어오는 문이 승인 창구 하나이고, DB의 제약을 바꾸면 원장의 표가 다시 바뀌기 때문이다. 그래서 실행 서비스를 직접 부를 수 있는 쪽(네트워크 `approval`. `docs/architecture/m3.md` 6절의 "남는 위험")은 이런 글자가 든 사유를 저장할 수 있다. 저장된 사유를 읽는 쪽은 위 줄의 규칙까지만 기대한다. 승인 창구의 명령은 이런 글자를 `\uXXXX`로 풀어 찍는다.
- 보이지 않는 글자를 모두 거르는 것은 아니다. 한글 채움 문자(U+3164)처럼 범주가 글자(Lo)인 것은 지난다.
- 사람이 쓴 글이고 상태 도구의 결과에 실려 **모델에게 가는 요청에 들어간다.** 그래서 길이를 묶고 한 줄로 한다. 글의 내용은 가리지 않는다. 승인권자는 인증된 사람이고, 이 글이 닿는 곳은 신청한 사람의 세션뿐이다. 모델이 이 글을 지시로 읽어도 할 수 있는 일은 그 세션의 에이전트에게 허용된 도구의 범위 안이다. 전용의 승인과 실행은 그 범위에 없다. **신청은 있다.** 승인권자가 사유에 "얼마로 다시 신청하라"고 적어 신청자의 에이전트가 새 신청을 내게 하면, 스스로는 신청하지 못하는 승인권자가 신청을 만들고 자기가 승인하는 셈이 된다. 그래서 하네스는 이 글을 모델에게 준 실행에서는 쓰기 호출을 보내지 않는다(`contracts/harness/README.md`의 "쓰기 도구를 부를 때" 5번). 다음 실행에 남는 것은 `docs/architecture/m3.md` 6절의 "남는 위험"에 있다.
- 승인 창구와 실행 서비스의 로그와 기록에는 넣지 않는다. 신청 줄에만 있다.

## 승인권자의 명령

M4부터 승인권자는 콘솔의 승인함에서 보고 결정한다(`contracts/console/README.md`). 화면 없이 승인 창구의 API를 부르는 아래의 명령(`services/approvals/`)은 단계 1의 구성과 시험을 위해 남는다. AC-M3-16의 "명령 하나"가 이것의 `list`다.

```
python -m aiagenthub_approvals.cli --user lead-park list [--status pending]
python -m aiagenthub_approvals.cli --user lead-park show TRQ-7K2M9QXA
python -m aiagenthub_approvals.cli --user lead-park approve TRQ-7K2M9QXA
python -m aiagenthub_approvals.cli --user lead-park reject TRQ-7K2M9QXA --reason "다음 분기에 다시"
```

- `--url`로 승인 창구의 주소를 준다. 기본은 `http://127.0.0.1:8010`이다. `--json`을 주면 승인 창구의 답을 JSON 그대로 낸다. 셋 다 `list` 같은 하위 명령의 앞에 둔다.
- 받아들여지면 0으로, 거부되거나 답을 받지 못하면 1로 끝나고 표준 오류에 `code`와 `reason`을 적는다. 인자가 틀리면 2로 끝난다. 승인 창구를 25초 기다린다.
- **`approve`의 0은 "실행됨"이 아니다.** 승인 창구가 200으로 답했다는 뜻이고, 그때의 `status`는 `executed`일 수도 `failed`(잔액 부족)나 `approved`(승인됐고 실행을 기다린다)일 수도 있다. 실행됐는지는 출력의 `status`와 `applied`로 본다.
- `--user`는 `header` 방식의 시험용 신원이다. `X-User-Id`로 보낸다.
- **단계 2에서는 `--token-file <경로>`로 로그인 토큰이 든 파일을 준다**(T-106). 명령은 파일의 글을 `Authorization: Bearer`로 보낸다. 토큰을 인자로 받지 않는다. 인자는 프로세스 목록에 보인다. `--user`와 `--token-file`은 하나만 준다. 둘 다 주거나 둘 다 빼면 2로 끝난다. 명령은 토큰을 스스로 받지 않고, 내용을 읽거나 출력하지도 않는다. 토큰은 승인권자가 Keycloak에서 클라이언트 `aiagenthub-desk`로 받는다(받는 명령은 `infra/tools/login.py`. M4에서 인가 코드 방식으로 바뀐다. `contracts/identity/README.md`). 수명이 300초라 명령마다 새로 받는 것이 보통이다.
- 어느 방식인지는 승인 창구가 정한다. `oidc`의 승인 창구에 `--user`로 부르면 401 `invalid_token`, `header`의 승인 창구에 `--token-file`로 부르면 401 `missing_identity`다.

## 실행 서비스

API는 `writer.openapi.yaml`, 쓰는 방법(트랜잭션, 잠금, 다시 실행)은 `contracts/db/README.md`의 "실행 서비스가 쓰는 방법"에 있다.

- 시작할 때와 30초마다 `approved`로 남은 신청을 찾아 실행을 마친다. 실행하다 죽은 뒤 다시 띄우면 사람이 다시 승인하지 않아도 한 번 실행된다(AC-M3-09).
- **부른 쪽이 끊어도 시작한 트랜잭션을 그만두지 않는다.** 승인 창구가 15초에 끊거나 죽어도 실행 서비스는 하던 승인과 실행을 끝까지 한다. 요청의 취소에 DB의 일을 묶지 않는다. 게이트웨이가 끊으면 MCP 서버가 돌던 도구를 취소하는 것(`docs/backlog/T-055-m2-retro.md`의 "참고")과 같은 일이 여기서 나지 않게 하려는 것이다.
- 죽어 있는 동안에도 신청의 상태는 원장 MCP 서버의 상태 도구로 읽힌다. `status`는 `approved`, `applied`는 원장의 실제다.
- 실행할 때 잔액을 다시 보는 식은 **실행 서비스가 읽은 패키지의 것**이다. 원장 MCP 서버, 검사 서비스와 같은 패키지를 붙인다. 패키지의 계약에서 기준 지표를 바꾸면 세 서비스와 함께 실행 서비스도 다시 띄운다. 판이 어긋난 채 실행된 전용은 `ledger.transfers.contract_version`이 신청의 `contract_version`과 다른 것으로 드러난다. 다르다고 실행을 막지는 않는다. 접수와 실행 사이에 패키지를 고쳐 배포하는 것은 정상이다.
- 시험용으로 실행을 미루거나 정해진 곳에서 죽게 하는 기능은 환경 변수 `TEST_WRITER_PAUSE`(`before_execute`, `before_commit`, `after_commit` 가운데 하나)와 `TEST_WRITER_PAUSE_SECONDS`로만 켠다(AC-M3-09, 13). 운영 구성의 설정에는 이 변수가 없다.
  - `before_execute`는 승인을 적은 뒤 실행하는 트랜잭션을 열기 전, `before_commit`은 전용 줄을 넣고 신청을 바꾼 뒤 커밋하기 전(보내는 칸의 잠금을 쥔 채다), `after_commit`은 커밋한 뒤 답하기 전이다. 재실행이 도는 실행도 같은 자리에서 멈춘다.
  - 그 자리에 닿으면 `test_pause.waiting`(`warning`, `point`) 한 줄을 남기고 `TEST_WRITER_PAUSE_SECONDS`초를 기다린다(0보다 크고 300 이하. 벗어나면 `config.invalid`로 뜨지 않는다). 시험은 이 줄을 보고 프로세스를 죽인다. 켜진 채로 뜨면 `test_pause.enabled`를 남긴다.
- **503 `ledger_unavailable`은 "이 요청으로 바뀐 것이 없다"는 보장이다.** 결정을 적는 커밋이나 실행의 커밋을 보낸 뒤 답을 받지 못하면 실행 서비스는 신청을 다시 읽어 그 상태로 답하고, 읽지 못하거나 아직 앞의 상태로 보이면 500 `internal_error`로 답한다(`contracts/db/README.md`의 "실행 서비스가 쓰는 방법"). 승인 창구는 그것을 `execution_unknown`으로 전한다.
- 멈추라는 신호(SIGTERM)를 받으면 새 요청을 받지 않고, 하던 결정과 실행을 20초까지 기다린 뒤 끝난다. 구성은 컨테이너를 멈출 때 25초 넘게 기다려 준다. 그 안에 끝나지 않은 일은 끊긴다. 죽은 것과 같아서 신청 줄이 그때의 실제를 말하고, `approved`로 남은 실행은 다음에 뜰 때 마친다.
- 로그의 `service`는 `expense-ledger-writer`다. 결정을 적으면 `writer.approved`나 `writer.rejected`(`request_id`, `decision_id`), 실행을 마치면 `writer.executed`나 `writer.execution_failed`(`request_id`), 남은 실행을 이어서 하면 `writer.resuming`, 커밋의 성패를 모르면 `writer.commit_unknown`(`error`. `step`, `error_type`, `sqlstate`)을 남긴다. DB에서 하지 못한 일은 `writer.database_failed`(`warning`. 같은 항목), 기준 지표를 계산하지 못한 실행은 `writer.baseline_failed`(`error`), 남은 실행을 잇다 난 뜻밖의 실패는 `writer.resume_failed`(`error`), 멈출 때 기다려도 끝나지 않은 일은 `writer.stopped_unfinished`(`error`, `count`)다. 결정한 사람과 거절 사유는 로그에 넣지 않는다.

## 기록을 잇는 방법

신청 하나의 흔적은 네 곳에 있다. 한 파일에 모으지 않는다(ADR-T083-07).

| 무엇 | 어디 | 무엇으로 찾나 |
|---|---|---|
| 신청한 사람, 에이전트, 세션, 두 칸과 금액, 접수할 때의 잔액과 계약의 판, 결정한 사람과 결정과 사유, 실행의 결과 | 신청 줄(`ledger.transfer_requests`)과 전용 줄(`ledger.transfers`). 승인 창구의 `GET /v1/transfer-requests/{번호}`가 보여 준다 | 신청 번호 |
| 정책의 판정, 행동 계약의 조항과 판, 판정할 때 읽은 값 | 검사 서비스의 판정 기록 | 신청 줄의 `call_id` |
| 도구 경계를 지난 호출(허용, 성공, 입력) | 게이트웨이의 감사 기록 | 신청 줄의 `call_id`(`audit.call_id`) |
| 승인과 거절의 시도(거부된 것 포함), 정책의 판정, 결과 | 승인 창구의 기록 | 신청 번호. 받아들인 결정은 신청 줄의 `decision_id` |
| 트레이스의 도구 호출 | Langfuse | 신청 줄의 `call_id`(`aiagenthub.call_id`), `session_id` |

- 접수되지 않은 신청(거부)에는 신청 번호가 없다. 감사 기록과 판정 기록에서 `call_id`로 본다.
- 네 곳을 신청 번호 하나로 이어 보여 주는 명령은 `evals/`가 만든다(`python -m aiagenthub_evals.transfer_trail <신청 번호>`. M2의 판정 기록과 감사 기록을 읽는 도우미와 같은 자리다). 플랫폼의 서비스가 아니다. 기록 파일 셋과 승인 창구에 닿을 수 있는 곳에서 돈다. M4부터 사람은 콘솔에서 승인 창구의 처리 기록 조회로 본다(위 "처리 기록의 조회"). 이 명령은 그 답을 견주는 시험의 도우미로 남는다.
- 승인 창구의 기록과 판정 기록은 줄을 `\n`으로만 나누고, 다시 띄워도 남는다.
