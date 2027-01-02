# 정책 패키지

누가 예산 전용을 신청하고 승인하고 그 처리 기록을 보아도 되는지를 정하는 글(Rego), 자료, 통제 선언이다. 약속은 `contracts/policy/README.md`에 있고, 여기는 그 구현이다. 이 디렉터리를 고치는 PR은 권한에 닿는 변경이라 `security-reviewer` 검토를 받는다.

| 경로 | 내용 | 누가 읽나 |
|---|---|---|
| `transfer.rego` | 판정. 규칙 `request`, `decide`, `list`, `view` | OPA |
| `authz.rego` | OPA의 API 가운데 열어 둘 것(`system.authz`) | OPA |
| `data/aiagenthub/org/data.json` | 단계 1의 자료. 합성 사용자 일곱, 건당 한도 | 단계 1의 OPA(`data.aiagenthub.org`) |
| `data-token/aiagenthub/org/data.json` | 단계 2의 자료. 한도만 있다. 역할과 부서는 로그인 토큰에서 온다 | 단계 2의 OPA(`data.aiagenthub.org`) |
| `controls.yaml` | 통제 선언. 통제를 거쳐야 하는 도구 | 검사 서비스(`CONTROLS_FILE`). OPA는 읽지 않는다 |
| `tests/` | Rego의 시험 | `opa test`(`make check`) |
| `integration/` | 받은 OPA를 서버로 띄워 보는 시험 | `make check-integration` |

사용자는 모두 지어낸 것이다. 사용자와 부서의 이름, 한도의 값은 자료에만 있고 Rego에는 없다.

## OPA에 넘기는 경로

OPA에는 **`transfer.rego`, `authz.rego`, `data/` 셋만** 넘긴다. 이 디렉터리 전체를 넘기지 않는다. 전체를 넘기면 `controls.yaml`이 OPA의 자료(`data.tools`)로 읽히고 `data/` 아래의 자료가 `data.data.aiagenthub.org`가 되어 모든 판정이 판 없는 기본값이 된다.

```
cd packages/policy
opa run --server --addr :8181 --authorization=basic --log-format=json --skip-version-check transfer.rego authz.rego data
```

계약(`contracts/policy/README.md`의 "OPA를 띄우는 방법")의 명령과 같다. `--skip-version-check`가 없으면 OPA 1.23.3의 `opa run`은 뜰 때 GitHub에 새 판이 있는지 묻는다.

**단계 2의 구성에는 `data` 자리에 `data-token`을 넘긴다.** 둘을 함께 넘기지 않는다. 어느 것을 붙일지는 진입 API와 승인 창구의 `IDENTITY_MODE`와 짝이 맞아야 한다(`contracts/identity/README.md`의 "방식"). `oidc`에 `data`를 붙이면 두 서비스가 판정을 쓰지 않아 신청, 승인, 목록, 처리 기록의 조회가 모두 멈춘다.

컨테이너에 붙일 때도 이 셋만 읽기 전용으로 붙인다. 열리는 것은 `POST /v1/data/aiagenthub/transfer/request`, `…/decide`, `…/list`, `…/view`와 `GET /health`뿐이고, 질의 인자(`?explain=full` 등)가 붙은 요청은 그 경로여도 401이다.

## 두 자료

| | `data/` | `data-token/` |
|---|---|---|
| 쓰는 구성 | 단계 1(`header`) | 단계 2(`oidc`) |
| `identity_source` | `policy_data` | `token` |
| 역할과 부서 | 자료의 `users` | 물음의 `subject.roles`, `subject.owns` |
| `users` | 합성 사용자 일곱 | 비어 있다 |
| 한도 | 같다. 다르면 검사가 실패한다 | 같다 |

모든 판정은 자료의 `identity_source`를 돌려준다. 로그인 신원으로 물은 쪽이 다른 방식의 자료로 낸 판정을 쓰지 않게 하려는 것이다(ADR-T120-01).

## 판정에서 알아 둘 것

`contracts/policy/README.md`의 "규칙"을 옮긴 것이고, 글이 정하지 않은 곳은 아래처럼 읽었다.

- **아는 사용자와 모르는 사용자를 가른다.** 자료에 있는데 역할이 없는 사람의 신청은 `not_requester`, 책임지는 부서가 없는 사람의 승인과 목록은 `not_budget_owner`다. 처리 기록과 관계없는 사람의 조회는 `not_related`다. 자료에 없는 이름은 넷 다 `not_permitted`다.
- **`subject.id`가 글이 아니거나 빈 글이면** `not_permitted`다.
- **물음의 `rule`이 경로의 규칙과 다르면** `not_permitted`다. 다른 사유를 알려 주지 않는다.
- **금액은 1 이상의 정수여야 한다.** `500000.0`처럼 값이 정수인 수는 받는다. `null`, 글, 참거짓, 소수는 `not_permitted`다. 승인과 거절에서도 저장된 신청의 금액이 그렇지 않으면 `not_permitted`다.
- **승인에서는 한도를 다시 보지 않는다.** 한도는 접수할 때의 규칙이다.
- **승인에서 사유의 차례**는 책임지는 부서가 아니다(`not_budget_owner`), 자기 신청이다(`self_approval`), 그 밖(`not_permitted`)이다. 책임자가 아닌 사람의 자기 신청은 `not_budget_owner`다.
- **처리 기록의 조회(`view`)** 에서 없는 번호(`request`가 `null`)는 볼 수 없는 번호와 같은 `not_related`다. 운영자에게도 거부다. `requested_by`나 `from_department`가 빠졌거나 빈 글이면 다른 조건이 맞아도 `not_permitted`다. `data/`에는 `session_operator`인 사용자가 없어 단계 1에서는 운영자의 가지로 허용되는 사람이 없다.
- **자료의 한도가 1 이상의 정수가 아니면** 모든 신청이 `not_permitted`다. Rego에서 `수 <= "글"`이 참이라 한도도 수인지 본다.
- **`identity_source: token`** (단계 2)에서는 물음의 `subject.roles`, `subject.owns`를 읽는다. 실리지 않은 값은 빈 목록으로 읽어 역할도 부서도 없는 사람이 된다(ADR-T104-01). 목록이 아닌 값이 실렸으면 `not_permitted`다. `token`인데 자료의 `users`가 비어 있지 않으면 아무도 허용하지 않는다.
- **자료를 읽지 못한 OPA**는 판(`data_version`)이 없는 `{"allow": false, "reason": "not_permitted"}`를 준다. `result.schema.json`에 맞지 않으므로 묻는 쪽은 판정을 받지 못한 것(`policy_invalid`)으로 읽는다.

## 검사

`make check`가 `scripts/check_policy.py`를 부른다. `contracts/policy/README.md`의 "검사" 일곱과, 계약의 예에 든 `data_version`이 `data/`의 자료의 판과 같은지를 본다. 자료의 검사는 두 디렉터리에 모두 하고, `data/`는 `policy_data`, `data-token/`은 `token`인지와 두 한도가 같은지도 본다. OPA 실행 파일은 `scripts/fetch-opa.sh`가 `scripts/opa.env`에 고정한 판과 SHA-256으로 받는다. 받지 못하면 검사가 실패한다.

```
opa=$(./scripts/fetch-opa.sh)
cd packages/policy
"$opa" test transfer.rego authz.rego data tests
```

Rego의 시험을 쓸 때 주의할 것이 하나 있다. `규칙 with input as 물음 == 기대`는 `with`가 `물음 == 기대`를 물음으로 삼아 언제나 통과한다. 판정을 먼저 변수에 받고 다음 줄에서 견준다(`tests/transfer_test.rego`의 `ask_request`).

자료를 고치면 `contracts/policy/result.schema.json`의 예에 든 `data_version`도 바뀐다. 검사가 새 값을 알려 준다. 한도는 두 자료에서 함께 고친다. 사용자나 한도를 바꾸면 `tests/transfer_test.rego`의 표도 함께 고친다. 시험은 `docs/prd/prd-m3.md` 4.3절의 값을 그대로 본다.
