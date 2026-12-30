---
id: T-087
title: 정책 패키지(Rego, 자료, 통제 선언)와 그 검사
role: architect
status: done
phase: 4
milestone: M3
depends_on: []
owns: [packages/policy/, contracts/policy/, scripts/fetch-opa.sh, scripts/opa.env, scripts/code-checks.sh, scripts/check-integration.sh, scripts/check_contracts.py, scripts/check_policy.py, scripts/tests/test_check_contracts.py, scripts/tests/test_check_policy.py, .github/workflows/]
---

## 목표

`packages/policy/`에 정책의 글(규칙 셋: `request`, `decide`, `list`), 자료(합성 사용자 일곱, 한도 3,000,000원), 통제 선언을 만들고, `make check`가 `contracts/policy/README.md`의 "검사" 여섯을 보게 한다. `docs/architecture/m3.md` 9절의 차례 1이다. 검사 서비스(T-094)와 승인 창구(T-092)가 이 패키지에 묻는다.

## 산출물

- `packages/policy/`: Rego 둘(판정과 `system.authz`), `data/`의 자료, `controls.yaml`, Rego의 시험. `opa run`이 읽을 경로가 두 `.rego`와 `data/`로 좁혀지게 디렉터리를 나눈다. 시험용 자료가 `data.aiagenthub.org`에 섞이지 않게 한다.
- OPA 바이너리를 받는 스크립트(`scripts/fetch-opa.sh`, `scripts/opa.env`). agentgateway를 받는 방법과 같게 판과 SHA-256을 고정한다. 받지 못하면 건너뛰지 않고 실패한다. OPA의 라이선스(Apache-2.0)를 확인해 PR에 적는다.
- `make check`에 검사 여섯(`contracts/policy/README.md`의 "검사")과 `opa test`. CI에서도 돈다.
- `scripts/check_contracts.py`가 새 OpenAPI 둘(`contracts/approvals/`)과 `contracts/policy/`의 스키마를 본다. 지금은 `api/openapi.yaml`만 본다.
- `contracts/policy/`의 예에 든 `data_version`을 진짜 자료에서 README의 방법으로 계산한 값으로 맞춘다.

## 완료 기준

- `opa test`가 통과한다. 시험에 있는 것: 사용자 일곱의 신청과 승인과 목록(`docs/prd/prd-m3.md` 4.3절의 표 그대로), 자기 승인, 한도 3,000,000과 3,000,001, 금액이 수가 아닌 물음(Rego의 `null <= 3`은 참이다), `identity_source: policy_data`에서 물음에 끼운 역할을 읽지 않는 것, 자료의 한도를 2,000,000으로 바꾼 사본(AC-M3-05), 정책에 없는 이름.
- `integration` 시험: 받은 바이너리로 `contracts/policy/README.md`대로 띄워 세 경로와 `GET /health`만 200이고, 자료와 정책을 읽거나 고치는 요청, `POST /v1/query`, `POST /v1/data`가 401이다.
- 검사 여섯을 하나씩 어긴 사본이 각각 실패한다. 4번(허용된 쓰기 도구가 선언에 없다)은 지금의 설정에서는 통과하고(전용 신청은 시험용 에이전트에만 허용돼 있다. 선언에 있다), 선언에서 지운 사본에서 실패한다.
- `make check`, `make check-integration`이 통과한다. `architect`(`contracts/policy/`의 예를 고친다. 작성자와 다른 서브에이전트), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable. 권한 규칙의 원본이다.
- 채우는 수용 기준: AC-M3-04, 05, 06, 16의 판정. 경계에 거는 것은 T-094, 승인 창구는 T-092다.
- `packages/policy/`를 고치는 PR은 `security-reviewer` 검토를 받는다(`docs/04-module-map.md`).
- 부서의 이름은 컨텍스트 패키지의 것과 글자까지 같다. 정책에 없는 이름(`docs/prd/prd-m3.md` 4.3절)은 자료에 넣지 않는다.
- 단계 2의 `identity_source: token`은 규칙이 이미 읽을 수 있게 쓰되, 자료를 바꾸는 것은 T-106이다.

## 결과

**만든 것**

- `packages/policy/`: `transfer.rego`(규칙 `request`, `decide`, `list`), `authz.rego`(`system.authz`), `data/aiagenthub/org/data.json`(합성 사용자 일곱, 한도 3,000,000원. `contracts/policy/org.schema.json`의 첫 예와 같다), `controls.yaml`, `tests/`(Rego 시험 43개), `integration/`(받은 OPA를 서버로 띄우는 시험 49개), `README.md`.
- `scripts/fetch-opa.sh`, `scripts/opa.env`: OPA 1.23.3의 정적 링크판을 플랫폼 셋의 SHA-256으로 고정해 `.cache/opa/`에 받는다. agentgateway를 받는 방법과 같다. 받지 못하거나 값이 다르면 실패한다.
- `scripts/check_policy.py`: `contracts/policy/README.md`의 "검사" 여섯과, 계약의 예에 든 `data_version`이 진짜 자료의 판과 같은지를 본다. `scripts/code-checks.sh`(`make check`)가 부른다. `scripts/check-integration.sh`는 `OPA_BIN`을 넘긴다. CI는 두 명령을 그대로 부르므로 `.github/workflows/`는 고치지 않았다.
- `scripts/check_contracts.py`: `contracts/approvals/`의 OpenAPI 둘을 본다. 옆 파일을 가리키는 `$ref`(`openapi.yaml#/…`)를 풀고, `contracts/` 밖의 파일은 읽지 않는다. `contracts/policy/`의 스키마와 예는 이미 보고 있었다.
- `contracts/policy/result.schema.json`의 예 셋의 `data_version`을 진짜 자료의 판(`b17ab522…`)으로 맞췄다.
- `contracts/policy/README.md`: 띄우는 명령을 경로 셋과 `--skip-version-check`로 고치고, 목록의 거부 사유, 질의 인자, `token`에서 실리지 않은 값의 읽기를 적었다(`architect` 검토의 지적).
- `docs/decisions/ADR-T087-01-policy-verdict-details.md`: 계약의 글이 정하지 않은 판정의 세부.
- `docs/backlog/inbox/T-087-opa-skip-version-check.md`: 계약과 구성에 필요한 일의 제안.

**검증**

- `make check` 통과. 정책 검사의 출력은 `정책 검사 통과 (사용자 7, Rego 시험 PASS: 43/43)`.
- `make check-integration` 통과(클라우드 세션, 351개).
- 검사 여섯을 하나씩 어긴 사본이 실패하는 것은 `scripts/tests/test_check_policy.py`가 본다. 4번은 지금의 설정에서 통과하고, 선언을 비운 사본에서 시험 설정의 허용 때문에 실패한다.
- `transfer.rego`와 `authz.rego`의 규칙 본문을 한 줄씩 지운 사본을 모두 돌렸다. 시험이 잡지 못한 줄은 둘이고 둘 다 겹쳐 둔 확인이라 지워도 판정이 같다(`positive_integer`의 `is_number`, `from_department`의 `is_string`).
- OPA의 라이선스는 Apache-2.0이다(저장소 `open-policy-agent/opa`의 v1.23.3 `LICENSE`를 받아 확인).

**확인한 사실**

- 첫 시험 서른넷은 `규칙 with input as 물음 == 기대`의 모양이었고 언제나 통과했다. `with`가 `물음 == 기대`를 물음으로 삼는다. 금액 검사를 뺀 사본이 통과해서 드러났고, 판정을 먼저 변수에 받는 모양으로 모두 고쳤다.
- OPA 1.23.3의 `opa run`은 뜰 때 GitHub에 새 판을 묻는다. `--skip-version-check`로 끈다. 계약의 명령에 넣었다.
- `?explain=full`을 붙인 물음은 `system.authz`에서 질의 인자를 막지 않으면 200이다. 막았다.
- 정책 디렉터리 전체를 OPA에 넘기면 `controls.yaml`이 `data.tools`로 읽히고 자료가 `data.data.aiagenthub.org`가 되어 모든 판정이 판 없는 기본값이 된다. 넘길 경로는 `transfer.rego`, `authz.rego`, `data` 셋이다.

**가정한 것과 확인하지 못한 것**

- 계약의 글이 비어 있던 곳은 ADR-T087-01대로 읽었다. 자료에 없는 이름은 목록에서도 `not_permitted`다(계약의 표에도 적었다).
- macOS(arm64)와 Linux arm64의 SHA-256은 릴리스의 `.sha256` 파일에서 옮겨 적었고 그 환경에서 받아 보지는 않았다.
- `identity_source: token`의 규칙은 Rego 시험으로만 보았다. 진짜 토큰에서 온 값으로 보는 것은 T-106이다.

**새로 생긴 일**

- `docs/backlog/inbox/T-087-opa-skip-version-check.md`. `contracts/gateway/README.md`와 `contracts/approvals/approval-record.schema.json`의 예에 든 옛 `data_version`도 거기 적었다.
- 받을 작업 파일의 "참고"에 직접 적었다. T-094(버전 확인 끄기, OPA에 넘길 경로, 겹친 키, `contracts/gateway/`의 옛 예), T-092(모르는 이름의 사유, `contracts/approvals/`의 옛 예), T-106(`token`의 규칙이 이미 있다는 것, 자기 승인의 글자 견주기)이다.
