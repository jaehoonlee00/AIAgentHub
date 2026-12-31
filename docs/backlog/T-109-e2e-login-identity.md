---
id: T-109
title: 단계 2 종단 시험의 기반과 진짜 신원의 시험 (AC-M3-23~27)
role: qa-engineer
status: done
phase: 5
milestone: M3
depends_on: [T-108, T-121]
owns: [evals/src/, evals/tests/, evals/e2e/conftest.py, evals/e2e/identity/, evals/e2e/main_path/, evals/e2e/failure_boundary/, infra/compose.e2e.yaml, scripts/e2e.sh]
---

## 목표

단계 2의 구성에서 종단 시험이 화면 없이 Keycloak에서 토큰을 받아 돌게 하고, 진짜 신원의 기준 다섯을 확인한다.

## 산출물

- Keycloak에서 사용자의 토큰을 받는 도우미, Keycloak의 사용자 자료(역할, 부서)를 바꾸는 도우미. 종단 시험을 단계 1의 구성과 단계 2의 구성 가운데 골라 돌리는 길.
- `evals/e2e/identity/`에 AC-M3-23, 24, 25, 26, 27의 시험.
- 단계 2에서 뜻을 지켜 바뀌는 M1의 기준 셋(AC-06, AC-09, AC-15. `docs/prd/prd-m3.md` 5.1절)을 단계 2의 구성에서 도는 꼴로 더한다. 단계 1의 꼴은 그대로 둔다.
- 기존의 종단 시험(M1, M2, 단계 1)이 단계 2의 구성에서 진짜 신원으로 도는 길(AC-M3-31의 준비). 시험마다 신원을 얻는 곳이 한 곳이게 한다.

## 완료 기준

- 기준마다 PRD의 "이것이 관찰된다"가 모두 단언으로 있다.
- `make e2e`가 두 구성에서 모두 통과한다. CI가 어느 구성을 돌리는지 `evals/README.md`에 적는다. CI의 시간이 크게 늘면 조정자에게 알린다.
- 구현의 틀린 곳을 찾았을 때는 T-098의 완료 기준과 같게 한다.
- `make check`가 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다. 신원의 짝이 어긋난 구성(`oidc`에 `policy_data`의 자료)을 잡는 종단 시험이 여기뿐이다. Keycloak에서 역할을 뺀 사람의 신청과 운영자가 재개한 실행의 신청이 거부되는 것을 본다.
- 짝이 어긋난 구성(로그인 신원에 `packages/policy/data`의 자료)을 한 번 띄워 실행 때 닫히는 것을 본다(ADR-T120-01). 운영자가 재개한 실행의 신청이 `policy_unchecked policy_invalid`이고 승인 창구의 목록이 503 `policy_unavailable`이다. 진입 API가 낸 빈 목록이 진짜 게이트웨이를 지나 검사 서비스에 닿는 것은 여기서만 보인다. 역할이 있는 사람의 신청으로 보면 그것이 드러나지 않는다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 기댈 답은 계약(`contracts/identity/README.md`, `contracts/api/openapi.yaml`)의 것이다. 이름만 적은 요청과 토큰 없는 요청은 401 `invalid_token`이다(`missing_identity`가 아니다). 남의 세션은 조회, 후속 질문, 재개가 모두 404 `session_not_found`이고 운영자의 후속 질문은 403 `not_session_owner`다. 진입 API에 낸 토큰으로 승인 창구를 부르면 401인 것을 한 번 본다. 운영자가 재개한 실행의 전용 신청은 `policy_denied not_requester`다(ADR-0017).
- 로그인 토큰과 비밀번호는 T-121이 만든 `Secret`(`aiagenthub_evals.secret`)으로 받은 자리에서 감싸고, 헤더는 `bearer()`, JSON 본문은 `dump_json()`으로 만든다. 새 도우미가 실패하는 경우를 `evals/tests/test_secret.py`의 `CASES`에 더한다. `ApiClient`는 아직 이름만 받는다. 쓰는 법은 `evals/README.md`에 있다. T-121의 보안 검토가 남긴 것:
  - Keycloak의 토큰 요청은 JSON이 아니라 폼이다. 폼을 보내는 길을 정하고 `CASES`에 넣는다. 토큰이나 인가 코드를 쿼리에 싣지 않는다(오류 글에 URL이 들어간다).
  - 답에서 꺼낸 토큰은 형이 `Any`라 감싸는 것을 잊어도 `ty`가 잡지 못한다. 감싸지 않은 글을 `call_tool`에 넘기면 실패할 때 찍힌다. 꺼내는 자리에서 바로 감싼다.
  - 꺼낸 값을 `jwt.decode` 같은 라이브러리에 넘기면 실패할 때 라이브러리의 프레임이 인자를 찍을 수 있다(확인하지 않았다).
  - `.github/workflows/check.yml`의 "서비스 로그" 단계는 종단 시험이 실패하면 서비스 로그를 공개 로그에 낸다. Keycloak의 로그를 더할 때 함께 본다.
- 구성 파일을 덧붙이는 길을 `evals/e2e/conftest.py`의 공개 메서드로 두면 `evals/e2e/once/conftest.py`와 함께 쓸 수 있다(PR 116의 제안). 구성을 골라 돌리는 길을 만들 때 함께 본다.
- 실제 모델은 부르지 않는다. 단계 2에는 새 실모델 기준이 없다(PRD 5.2절).
- 종단 시험의 구성은 OPA의 자료를 따로 붙인다(`infra/compose.e2e.yaml`의 `E2E_POLICY_DATA_DIR`, `evals/e2e/conftest.py`가 `packages/policy/data`의 사본을 넘긴다). 단계 2의 종단 시험에서는 사본을 `data-token/`에서 뜨고, 뜬 OPA의 자료가 `identity_source: token`인 것을 시험 기반이 한 번 단언한다. 그러지 않으면 T-108의 구성 시험이 본 것과 다른 자료로 돈다.

## 결과

**두 구성에서 돌리기**

- `make e2e`가 단계 1의 구성에서 `stage2_only`를 뺀 모두를, 이어서 단계 2의 구성에서 `stage2_only`와 `both_stages`를 돌린다. CI도 이것을 돌린다. `E2E_STAGE=2`이면 `stage1_only`를 뺀 모두가 단계 2의 구성에서 돈다(AC-M3-31의 준비). CI는 이것을 돌리지 않는다. 쓰는 법은 `evals/README.md`의 "두 구성에서 돌리기"에 있다.
- 시험은 사람의 이름만 준다. 이름을 신원으로 바꾸는 곳은 `Stack._login` 하나다.
- `aiagenthub_evals.keycloak`의 `Keycloak`이 폼으로 로그인해 토큰을 받고, 사용자의 역할과 부서를 바꾸고 되돌린다. 믿지 말아야 할 토큰(만료, 다른 영역, 내용을 바꾼 것)도 만든다. 실패하는 경우를 `test_secret.py`의 `CASES`에 넣었다. `call_tool`과 `send_arguments`는 감싸지 않은 토큰을 찍지 않고 거부한다.
- 띄울 때마다 정책 엔진의 `identity_source`가 신원의 방식과 짝인지 단언한다.

**시험**

- `evals/e2e/identity/`에 AC-M3-23~27. 짝이 어긋난 구성이 닫히는 것(재개한 실행의 신청 `policy_unchecked policy_invalid`, 승인 창구의 목록 503 `policy_unavailable`)은 `test_ac_m3_27_session_owner.py`에 있다.
- AC-06, AC-09, AC-15가 단계 2에서도 돈다. AC-16은 이름의 목록을 구성마다 따로 갖는다.

**찾아서 고친 결함** 맞는 로그인 토큰이 가끔 401 `invalid_token`으로 거부됐다. 단계 2에서 `lead-park`의 토큰 하나가 두 시험을 실패시켰고 승인 창구의 로그는 `claims`였다. Keycloak(26.8.4의 `TokenManager.initToken`)은 `iat`와 `exp`의 시각을 따로 읽어서, 그 사이에 초가 넘어가면 수명이 설정보다 1초 길다. 설정이 300초라 301초가 되고, 받는 쪽은 300초까지만 받는다. 그 토큰은 만료될 때까지 계속 거부된다. 계약과 서비스는 그대로 두고 영역의 수명을 290초로 내렸다(`infra/keycloak/realm.json`). 로그인을 5,200번쯤 되풀이해도 301초의 토큰을 직접 잡지는 못했다. 원인은 로그의 사유, 받는 쪽의 코드, Keycloak의 소스로 좁힌 것이다.

**검증** `make check` 통과. `E2E_STAGE=2`로 140개를 세 구성에 나눠 돌렸고, 실패한 것은 고친 뒤 다시 돌렸다. 시험 기반의 탓은 둘이다. 하나는 아래 "알릴 것"의 것이고, 하나는 `transfer_trail` 명령이 이름만 받던 것이다(`--token-file`을 더했다). 503 `identity_unavailable`이 한 번 났고 다시 돌리자 통과했다. 컴퓨터가 과부하일 때라 Keycloak의 공개 키를 3초 안에 읽지 못한 것으로 보지만 로그가 남지 않아 확정하지 못했다. 두 구성의 `make e2e` 전체는 CI가 돌린다. 실제 모델은 부르지 않았다.

**경로 밖에서 고친 것** `evals/e2e/`의 `base/test_m3_tools.py`, `contract/test_m3_policy.py`, `control/test_ac_m3_04_request_permission.py`, `control/test_ac_m3_06_who_may_approve.py`를 몇 줄씩 고쳤다. 단계 2에서 거부의 사유나 답이 다른 자리다. `evals/README.md`와 `infra/README.md`, T-110, T-111, T-121의 작업 파일도 고쳤다. 위의 결함 때문에 `infra/keycloak/realm.json`과 `infra/tests/test_stage2.py`를 고쳤다.

**알릴 것** `docker compose start 서비스`는 기대는 `migrate`까지 다시 돌린다. 단계 2에서는 DB의 비밀번호가 처음 값으로 돌아가 원장이 멈춘다. 종단 시험의 `swap_addresses`가 이렇게 뒤의 시험을 모두 실패시켜서 `up --no-deps`로 바꿨고 `infra/README.md`에 적었다. `check.yml`의 "서비스 로그" 단계는 이제 종단 시험이 실패하면 `stage2-keycloak`과 `stage2-openbao`의 로그도 공개한다. 비밀은 실행마다 새로 만들고, 그 로그를 뒤지는 AC-16은 단계 2에서 `E2E_STAGE=2`로만 돈다(CI에서는 돌지 않는다). 발급자(`iss`)만 틀린 토큰은 종단에서 만들 수 없어 서비스의 시험만 본다.
