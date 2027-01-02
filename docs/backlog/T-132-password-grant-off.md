---
id: T-132
title: 비밀번호 방식을 끄고 인가 코드로 토큰 받기
role: platform-dev
status: done
phase: 4
milestone: M4
depends_on: [T-129]
owns: [infra/keycloak/, infra/tools/, infra/tests/, infra/compose.stage2.yaml, infra/README.md, evals/src/aiagenthub_evals/keycloak.py, evals/tests/, evals/README.md, evals/e2e/conftest.py, evals/e2e/identity/, .env.example, contracts/identity/README.md]
---

## 목표

콘솔을 붙이기 전에 Keycloak의 영역을 `contracts/identity/README.md`의 "화면의 로그인"대로 맞춘다. 비밀번호 방식에 기대던 명령과 시험은 로그인 화면의 폼을 채워 인가 코드로 토큰을 받는다(`docs/decisions/ADR-T128-06-password-grant-off.md`).

## 산출물

- `infra/keycloak/realm.json`: 계약의 표에 있는 값 전부. `security-admin-console`은 끄고 `account-console`은 파일에 적지 않는다(적으면 뜨지 않는다).
- `infra/tools/login.py`와 `evals/src/aiagenthub_evals/keycloak.py`: 인가 코드와 PKCE로 토큰을 받는다. 밑그림은 `docs/spikes/console-min/checks.py`의 `by_code`다. 명령의 인자와 출력, 도우미의 함수는 그대로다.
- 돌아올 주소의 포트를 한 곳에서 받게 한다. 구성이 콘솔의 포트를 바꾸면 영역, 명령, 시험이 함께 바뀌어야 한다(T-141과 종단 시험의 구성이 쓴다). 구성의 파일이 새 변수를 읽으면 `.env.example`에도 그 이름이 있어야 한다.
- `contracts/identity/README.md`에서 비밀번호 방식을 "M4에서 끈다", "켜 둔 동안에는"이라고 적은 곳을 지금의 일로 고친다.
- 구성 시험: 띄운 영역에서 계약의 표의 값을 읽어 견준다. 세 클라이언트의 비밀번호 방식이 `unauthorized_client`로 거절되는 것을 진짜 요청으로 본다.

## 완료 기준

- **영역, `login.py`, `keycloak.py`를 이 PR 하나에서 바꿨다.** 나누면 사이에 단계 2의 시험이 모두 멈춘다.
- 시험의 단언과 뜻이 바뀌지 않았다. 바뀐 시험마다 까닭을 PR에 적는다.
- 비밀번호, 코드, 토큰이 실패한 시험의 출력과 로그에 남지 않는다(`aiagenthub_evals.secret`).
- `make check`, `make check-integration`, `make e2e`가 통과한다. 신원을 바꾸므로 `E2E_STAGE=2 make e2e`도 한 번 돌린다(47분쯤. CI는 돌리지 않는다).
- `security-reviewer`, `architect`(`contracts/`), `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-01의 영역 쪽, AC-M4-24.
- Keycloak의 로그인 쿠키에는 `Secure`와 `Version=1`이 붙어 httpx의 쿠키 상자로는 평문 HTTP에서 400이 난다. 이름과 값만 손으로 잇는다(T-127).
- `master` 영역의 관리자 로그인은 비밀번호 방식 그대로다.

## 결과

영역의 비밀번호 방식을 모두 끄고, `login.py`와 시험의 로그인을 로그인 화면의 폼을 채워 인가 코드와 PKCE로 받게 바꿨다. 두 서비스의 코드는 바뀌지 않았다.

- **돌아올 주소의 포트는 구성의 변수 `CONSOLE_PORT` 하나에서 온다**(기본 8020). 영역의 파일에는 `http://localhost:${CONSOLE_PORT}/callback`으로 적고, Keycloak이 뜰 때 컨테이너의 환경 변수로 바꿔 읽는다(26.8.4에서 확인). `login.py`는 셸의 같은 변수를 읽고, 종단 시험은 `evals/e2e/conftest.py`의 `CONSOLE_PORT`(18020)를 구성과 도우미에 함께 준다. T-141은 콘솔의 포트를 여는 데 이 변수를 쓰면 된다.
- 비밀번호는 로그인 화면이 적은 호스트가 아니라 처음 부른 서버로만 보낸다. 로그인하는 사이의 쿠키, 코드, 확인값도 `Secret`으로 감싼다. 쿠키만 있어도 비밀번호 없이 토큰이 나온다.
- 구성 시험이 띄운 영역에서 계약의 표를 읽어 견주고, 세 클라이언트에 맞는 비밀번호를 바로 넣어 `unauthorized_client`를 본다. PKCE가 없는 요청과 주소가 다른 요청도 거절된다.
- 바뀐 단언은 둘이다. `test_stage2.py`가 두 클라이언트의 `standardFlowEnabled`를 `False`로 보던 것을 계약의 표대로 `True`로 바꿨다. `test_secret.py`의 로그인 경우는 요청이 하나에서 셋으로 늘어 단계마다 나눴다. 종단 시험의 단언은 하나도 바꾸지 않았다.
- 돌린 것: `make check`, 통합 시험 654개, 단계 2의 종단 시험 144개(`E2E_STAGE=2`), 단계 1의 종단 시험. 종단 시험은 사본 둘이나 셋으로 나눠 함께 돌렸다. 그때 실패한 것은 원래의 구성에서 다시 돌려 통과했다. 까닭은 PR에 적었다.
