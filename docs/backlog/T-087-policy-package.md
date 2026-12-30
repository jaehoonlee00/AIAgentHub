---
id: T-087
title: 정책 패키지(Rego, 자료, 통제 선언)와 그 검사
role: architect
status: todo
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
- `make check`, `make check-integration`이 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다. `contracts/policy/`를 고쳤으면 `architect` 검토도 받는다(작성자와 다른 서브에이전트).

## 참고

- 권하는 모델: Fable. 권한 규칙의 원본이다.
- 채우는 수용 기준: AC-M3-04, 05, 06, 16의 판정. 경계에 거는 것은 T-094, 승인 창구는 T-092다.
- `packages/policy/`를 고치는 PR은 `security-reviewer` 검토를 받는다(`docs/04-module-map.md`).
- 부서의 이름은 컨텍스트 패키지의 것과 글자까지 같다. 정책에 없는 이름(`docs/prd/prd-m3.md` 4.3절)은 자료에 넣지 않는다.
- 단계 2의 `identity_source: token`은 규칙이 이미 읽을 수 있게 쓰되, 자료를 바꾸는 것은 T-106이다.

## 결과

(끝낼 때 채운다)
