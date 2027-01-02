---
id: T-132
title: 비밀번호 방식을 끄고 인가 코드로 토큰 받기
role: platform-dev
status: todo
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

(끝낼 때 적는다)
