---
id: T-106
title: 승인 창구의 토큰 검증, 정책이 역할과 부서를 토큰에서 읽기
role: backend-dev
status: done
phase: 4
milestone: M3
depends_on: [T-103, T-104, T-115, T-120]
owns: [services/approvals/, packages/policy/, services/gateway/, contracts/gateway/reference-config.yaml, contracts/pending/gateway/, contracts/policy/, contracts/pending/policy/, scripts/check_policy.py, scripts/tests/test_check_policy.py]
---

## 목표

승인 창구가 Keycloak의 토큰만 받고, 정책이 역할과 책임지는 부서를 자료가 아니라 토큰에서 온 값으로 읽는다(`identity_source: token`). 규칙은 그대로이고 읽는 곳만 바뀐다. 계약은 T-104가 굳힌 것이다.

## 산출물

- 승인 창구: 로그인 토큰의 검증(`contracts/identity/README.md`. 진입 API와 같은 열 가지이고 대상은 `aiagenthub-approvals`, 클라이언트는 `aiagenthub-desk`다. 진입 API에 낸 토큰을 받지 않는다). `IDENTITY_MODE`가 없거나 모르는 값이면 뜨지 않는다. `oidc`에서는 `X-User-Id`를 읽지 않는다. 정책의 물음에 토큰의 역할과 부서를 넣는다(클레임이 없으면 빈 목록). 도구 토큰은 여전히 받지 않는다.
- 승인 창구가 실행 서비스의 503 `credentials_unavailable`을 알아보고 같은 코드로 답한다(`ledger.py`의 `_REFUSALS`. 지금은 모르는 코드라 `execution_unknown`으로 읽는다). 실행 서비스가 그 코드를 내는 것(T-107)을 기다리지 않고 가짜 실행 서비스로 시험한다.
- 승인권자의 명령에 `--token-file`(`contracts/approvals/README.md`). 토큰을 인자로 받지 않는다.
- 검사 서비스와 게이트웨이: 도구 토큰의 선택 클레임을 검사 서비스가 받아 정책의 물음(`subject.roles`, `subject.owns`)에 넣는다(`contracts/gateway/README.md`의 "역할과 부서를 싣는 길"). 게이트웨이는 두 값을 형까지 그대로 넘기므로 검사 서비스가 형식을 보고, 틀리거나 둘 가운데 하나만 왔으면 `control_denied identity`로 거부한다. 설정 검사(`check_config.py`)에 7번과 8번을 더한다. T-104가 둔 바뀔 판 `contracts/pending/gateway/reference-config.yaml`을 `contracts/gateway/reference-config.yaml`로 통째로 옮기고 두 설정과 한 PR에서 바꾼다(`docs/03-workflow.md`의 "계약 먼저"). 옮긴 뒤 `contracts/pending/gateway/`를 지운다. **`contracts/pending/README.md`와 `contracts/README.md`는 고치지 않는다.** `pending/`의 다른 파일은 T-107이 옮기고 남은 README는 T-108이 정리한다(`contracts/pending/README.md`의 "옮기는 방법").
- 정책의 자료: 단계 2의 구성이 쓰는 자료(`identity_source: token`, `users`는 비어 있다)를 `packages/policy/data-token/aiagenthub/org/data.json`에 둔다(`contracts/policy/README.md`의 배치와 "자료"). 단계 1의 자료(`data/`)와 시험은 그대로 둔다. `scripts/check_policy.py`는 지금 `data/` 아래의 파일 하나만 본다. 두 자료를 모두 보게 넓힌다(형식, `token`이면 `users`가 빈 것, 두 자료의 한도가 같은 것).
- 정책의 자료의 방식을 실행 때 확인하기(ADR-T120-01, `contracts/policy/README.md`의 "자료의 방식을 확인하기"). 셋을 한 PR에서 바꾼다. 하나만 바뀌면 모든 판정이 `policy_invalid`다.
  - `transfer.rego`: 세 규칙의 답에 `data_version`과 함께 자료의 `identity_source`를 붙인다. 자료에 없으면 정의되지 않아 기본값으로 간다.
  - 승인 창구: `oidc`이면 `decide`와 `list`의 답이 `token`이 아닐 때 503 `policy_unavailable`로 닫는다. 기록은 `unchecked`, `policy_invalid`다.
  - 검사 서비스: 도구 토큰의 두 클레임이 (빈 목록이어도) 실려 왔으면 답이 `token`이 아닐 때 `policy_unchecked policy_invalid`로 닫는다. 새 설정을 두지 않는다. 값이 빈 것과 키가 없는 것을 가른다.
  - 두 곳 모두 `allow`를 보기 전에 견주고, `policy.unchecked` 로그의 `detail`에 `identity_source`를 적는다. `header`와 두 클레임이 없는 토큰에서는 견주지 않는다.
  - `contracts/pending/policy/result.schema.json`을 `contracts/policy/`로 통째로 옮기고 `contracts/pending/policy/`를 지운다.
  - `infra/tests/test_compose.py`의 한 줄(`allowed.keys() == {"allow", "data_version"}`)에 `identity_source`를 더한다. 진짜 OPA의 답을 키까지 견주는 `integration` 시험이라 두지 않으면 떨어진다. 경로 밖의 한 줄이므로 PR 설명에 적는다.
- 이 작업이 고치는 파일에 남아 있던 것(PR 102, PR 107의 검토). 한 줄짜리만 여기서 하고 커지면 `docs/backlog/inbox/`로 돌린다.
  - `cli.py`: `--json` 출력이 저장된 사유의 Cf 글자를 그대로 찍는다(`ensure_ascii=True`). `request_id`를 형식을 보지 않고 경로에 붙인다.
  - `ledger.py`의 주석 "승인 창구를 부르는 쪽의 20초"를 `contracts/common.md`의 25초로.
  - `scripts/check_policy.py`의 검사 7이 객체가 아닌 `package.yaml`을 말없이 건너뛴다. 오류로 적는다.
  - `services/approvals/README.md`에 하지 않은 것을 적는다: 받는 본문을 읽는 시간의 제한, OPA와 실행 서비스의 답의 크기 상한, 이벤트 루프에서 도는 `fsync`, 거절 본문의 중복 키(마지막 값), `%2F`로 적은 경로, 짝 없는 서러게이트가 든 답의 500.

## 완료 기준

- `opa test`: `token`에서 물음에 실린 역할과 부서로 판정하고 자료의 사용자를 읽지 않는다. 역할이 실리지 않은 물음(운영자의 재개)의 신청은 `not_requester`다.
- 승인 창구의 시험: AC-M3-23의 거부 넷. 토큰의 부서가 바뀌면 코드와 정책의 파일을 고치지 않고 판정이 바뀐다(AC-M3-26).
- 검사 서비스의 시험: 정책의 자료가 `token`일 때 클레임이 없는 도구 토큰의 전용 신청은 `policy_denied not_requester`다(`policy_data`에서는 지금처럼 자료로 판정한다). 도구의 입력에 역할을 끼워도 읽지 않는다. 형식이 틀린 클레임(목록이 아닌 값, 상한을 넘는 수, 형식에 맞지 않는 이름)은 `control_denied identity`다.
- 승인 창구의 시험에 더할 것: `alg`가 `none`인 토큰, 공개 키를 비밀 삼아 `HS256`으로 서명한 토큰, `use`가 `enc`인 키의 `kid`, 형식에 맞지 않는 `preferred_username`(끝에 줄바꿈이 붙은 것 포함), `exp - iat`가 300을 넘는 토큰, `Authorization` 헤더가 둘인 요청, `azp`가 다른 토큰, 진입 API의 대상으로 낸 토큰, 키를 못 읽을 때의 503 `identity_unavailable`, `credentials_unavailable`을 전하는 것.
- 정책의 자료가 `policy_data`인데 `oidc`로 온 물음이 닫힌다. `contracts/gateway/README.md`의 "다섯 경우가 갈리는 곳"의 표를 칸마다 본다. 승인 창구에서는 부서가 있는 사람과 역할과 부서를 모두 뺀 사람의 `decide`와 `list`를, 검사 서비스에서는 자료의 `users`에 재무 담당자로 있는 이름으로 두 클레임이 값이 있는 토큰과 둘 다 빈 목록인 토큰(역할을 뺀 사람, 운영자의 재개, `exp`가 지난 뒤가 모두 이 꼴이다)을 본다. 둘 다 `policy_unchecked policy_invalid`다. 두 클레임이 없는 토큰은 지금처럼 자료로 판정한다. 하나만 있는 토큰은 `control_denied identity`다.
- 정책의 답에 `identity_source`가 없거나 모르는 값이면 `header`에서도 받지 못한 판정이다.
- 승인 창구의 시험: 결정에서 실행 서비스에 연결하지 못하면 503 `ledger_unavailable`이고 `result`는 앞서 읽은 값이다. 거절의 200이 `rejected`가 아닌 답이면 `execution_unknown`이다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(기준 설정과 정책의 계약을 옮긴다), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 채우는 수용 기준: AC-M3-23(승인 창구), 25, 26.
- T-115(두 변수를 구성에 먼저 넣기, `services/approvals/`의 `pyjwt` 선언) 뒤에 시작한다. 통합 시험이 승인 창구를 직접 띄우는 자리에 `IDENTITY_MODE=header`를 넣는다.
- 계약은 `contracts/identity/`, `contracts/gateway/README.md`, `contracts/approvals/`, `contracts/policy/README.md`의 "자료"이고 이유는 ADR-T104-01이다.
- 이름, 역할, 부서의 형식은 `re.fullmatch`로 본다(승인 창구와 검사 서비스 모두). 스키마 검증기는 끝의 줄바꿈을 받는다.
- 옛 결정(ADR-T083-08)을 가리키는 주석이 `packages/policy/transfer.rego`, `packages/policy/tests/transfer_test.rego`, `services/approvals/src/aiagenthub_approvals/identity.py`에 남아 있다. `packages/policy/README.md`의 한 곳도 그 결정을 가리킨다. ADR-T104-01로 고친다.
- `packages/policy/README.md`의 "구성(`infra/`)에 넣는 일은 …에 적어 두었다"는 문장을 지운다. T-095가 그 명령으로 구성에 넣었고, 문장이 가리키는 제안 파일은 T-118이 지웠다.
- T-105, T-107과 함께 돈다. 진입 API가 클레임을 싣는 것(T-105)을 기다리지 않고, 시험이 만든 토큰으로 시험한다.
- T-087이 알린 것: `identity_source: token`의 규칙과 Rego 시험은 이미 있다(`packages/policy/`, ADR-T087-01). 물음에 실리지 않은 `roles`와 `owns`는 빈 목록으로 읽어 `not_requester`, `not_budget_owner`가 되고, 목록이 아닌 값과 빈 이름은 `not_permitted`다. 자기 승인은 `subject.id`와 `requested_by`를 글자 그대로 견준다. 토큰의 어느 클레임을 `subject.id`로 쓰는지, 신청할 때와 승인할 때 같은 글자(대소문자까지)로 오는지를 확인한다. 다르면 자기 승인이 허용된다.
- `identity_source`가 `token`일 때 정책은 빈 글만 이름이 아니라고 본다. 공백 한 칸인 이름이나 빈 부서 이름은 걸러 내지 않는다. 승인 창구와 검사 서비스가 `subject.id`의 형식을 본 뒤에 정책에 묻게 한다(조정자가 전한 것).

## 결과

**한 일.**

- 승인 창구(`services/approvals/`): `IDENTITY_MODE`(`header`, `oidc`)를 필수로 읽는다. `oidc`에서는 `contracts/identity/README.md`의 표 열 줄을 차례로 보고, 공개 키는 처음 필요할 때 읽는다(새 파일 `jwks.py`). 역할과 부서를 비었어도 정책의 물음에 싣고, 판정의 `identity_source`가 `token`이 아니면 허용이든 거부든 쓰지 않는다. `credentials_unavailable`을 전한다. 명령에 `--token-file`을 더했다.
- 정책(`packages/policy/`): 세 규칙의 답이 자료의 `identity_source`를 싣는다. 단계 2의 자료 `data-token/`을 더했다. 단계 1의 `data/`는 그대로다.
- 검사 서비스와 게이트웨이의 설정(`services/gateway/`): 두 설정이 `roles`와 `owns`를 토큰에서 넘긴다. 검사 서비스는 둘이 함께 있는지와 형식을 보고 물음에 넣으며, 자료의 방식을 견준다. 설정 검사는 기준 설정까지 함께 바꿔도 두 식이 빠지거나 다른 곳에서 읽으면 실패하고, 허용 규칙에 역할이나 부서가 나와도 실패한다.
- `contracts/pending/gateway/`와 `contracts/pending/policy/`를 제자리로 옮겼다.
- `scripts/check_policy.py`: 두 자료를 모두 보고, 디렉터리마다 정해진 방식인지와 두 한도가 같은지 본다. 객체가 아닌 `package.yaml`은 계약이 없는 것으로 읽지 않고 실패한다.

**`owns` 밖에서 고친 것.** `infra/tests/test_compose.py`의 한 곳. 띄운 OPA의 답의 키를 정확히 견주는 시험에 `identity_source`를 더했다.

**검증.**

- `make check`: `3094 passed, 2 skipped`(T-105, T-116을 받아 맞춘 뒤), `== 결과: 통과`.
- `make check-integration`(맞추기 전): 591개 통과(74 + 340 + 177. 세 몫으로 나눴다)
- `make e2e`(맞추기 전): `133 passed`. 맞춘 뒤의 것은 CI가 돌린다

**가정한 것과 확인하지 못한 것.** 토큰과 공개 키는 시험이 만든 것이다. 진짜 Keycloak이 낸 토큰으로는 돌려 보지 않았다(구성은 T-108, 종단 시험은 T-109). 진입 API가 클레임을 싣는 것(T-105)과도 아직 붙여 보지 않았다. 지금의 구성은 모두 `header`와 `data/`라 동작이 바뀌지 않는다.

**계약이 막지 않는 것.** `iat`가 미래인 로그인 토큰은 승인 창구도 받는다(진입 API와 같다. PR 125의 검토). 만들려면 Keycloak의 서명 키가 있어야 한다. 뒤에 한 작업으로 함께 맞춘다.

**다음 작업이 알 것.** 단계 2의 구성(T-108)은 OPA에 `data` 자리에 `packages/policy/data-token`을 붙인다. 둘을 함께 붙이지 않는다.

**새로 생긴 일.** `contracts/gateway/README.md`의 감사 기록 설명에 `reason`이 `DownstreamDisconnect`일 수 있다고 적는 제안(T-120의 막지 않는 제안)은 이 작업의 `owns` 밖이라 넣지 않았다. 승인 창구에서 하지 않은 것은 `services/approvals/README.md`에 적었다.

**사람 결정이 필요한 것.** 없다.
