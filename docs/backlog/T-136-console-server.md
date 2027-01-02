---
id: T-136
title: 콘솔의 서버와 api-hop
role: backend-dev
status: done
phase: 4
milestone: M4
depends_on: [T-131]
owns: [apps/console/server/, contracts/console/, docs/architecture/m4.md]
---

## 목표

사람을 로그인시키고, 토큰을 쥐고, 정해진 요청만 두 서비스로 넘기는 서버와, `runtime`으로만 잇는 TCP 중계(`api-hop`)를 만든다. 약속은 `contracts/console/README.md`와 `openapi.yaml`이 모두 적었다. 권한은 판정하지 않는다.

## 산출물

- 로그인 잇기, 세션과 확인값, 요청을 받아들이는 규칙 일곱, 갱신, 로그아웃, 넘기기(이벤트 스트림 포함), 화면의 파일과 CSP, 설정, 로그.
- 같은 묶음의 다른 실행 파일 `api-hop`. 로그에 내용은 남기지 않지만 시작했다는 한 줄은 남긴다. 비밀을 찾는 종단 시험이 로그가 빈 서비스를 실패로 본다.
- PR 142의 남은 제안 다섯. 앞의 셋은 계약에 적고 구현하고 시험한다.
  1. 갱신의 답을 받지 못했고 그쪽의 접근 토큰이 이미 끝났으면 넘기지 않고 503 `identity_unavailable`. 아직 몇 초 살아 있을 때 일반 요청을 어떻게 할지도 정해 적는다.
  2. 로그인 3번에서 `console_session`이 둘 이상 실려 오면 아는 것은 모두 끊는다.
  3. 로그아웃에서 Keycloak이 답하지 않으면 503이 아니라 200과 `keycloak: unknown`이다. 시간 표에 따로 적는다.
  4. `openapi.yaml`의 화면의 주소, `/login`, `/assets`의 답에 `Host`가 틀릴 때의 400을 더한다.
  5. `docs/architecture/m4.md` 5절의 표에서 "쿠키가 없다"를 "남는 위험"의 Keycloak 쿠키로 이어 준다.

## 완료 기준

- 받아들이는 규칙마다 걸리는 요청을 보내고, **그때 가짜 서비스가 받은 것이 0건**인 것을 본다.
- `docs/architecture/m4.md` 10절이 이 작업에 맡긴 것을 시험으로 본다: 함께 온 요청의 갱신, 스트림이 도는 중과 갱신을 기다리는 중의 로그아웃, 한 서비스만 오래 쓴 뒤 다른 서비스 부르기.
- 첫째와 둘째 토큰의 이름이나 `sid`가 다르거나 둘째 로그인이 실패하면 세션이 없고, 받은 토큰을 로그아웃했다.
- 로그, 답, 예외에 토큰, 코드, `state`, 쿠키, 확인값, 사람의 이름이 없다. 서버의 접근 로그가 꺼져 있다.
- `openapi.yaml`에 있는 경로와 메서드가 서버가 여는 것과 같은지 시험이 견준다.
- `make check`가 통과한다. `security-reviewer`, `architect`(`contracts/`), `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-01, 02, 03, 04, 06, 07, 11, 12, 13, 15, 20, 21, 22.
- 시제품은 `docs/spikes/console-min/`에 있다. 버릴 코드이고, 조회에서 확인값을 보지 않는 것처럼 계약과 다른 곳이 있다.
- 시험은 가짜 Keycloak과 가짜 서비스 둘로 한다. 진짜 구성은 T-141이 붙인다.
- M4에서 가장 긴 줄에 있다. T-137과 함께 돌고 경로가 겹치지 않는다. 화면에 닿는 계약을 바꾸게 되면 조정자를 거쳐 T-137에 알린다.

## 결과

콘솔의 서버(`python -m aiagenthub_console`)와 `api-hop`(`python -m aiagenthub_console.hop`)을 만들었다. 코드의 자리와 이 코드가 정한 것은 `apps/console/server/README.md`에 있다.

- **확인.** 가짜 Keycloak과 가짜 서비스 둘을 HTTP로 붙인 시험 155개가 통과한다. 완료 기준은 `test_gate.py`(규칙마다 서비스가 받은 것 0건), `test_login.py`, `test_renew.py`, `test_logout.py`, `test_relay.py`, `test_screens.py`(계약의 경로와 메서드), `test_startup.py`(로그와 접근 로그)가 본다. 비밀과 사람의 이름이 로그에 없는 것은 `conftest.py`가 시험마다 본다. 규칙을 하나씩 약하게 고친 사본 서른여섯 가지에서 시험이 실패하는 것도 보았다.
- **PR 142의 남은 제안 다섯**을 계약에 적고, 앞의 셋을 구현하고 시험했다. 갱신의 답을 받지 못하면 5초 넘게 남은 토큰만 쓴다.
- **계약에 더 적은 것.** 로그아웃하지 않고 버리기만 하는 토큰 셋(다른 탭의 새 로그인이 함께 끊긴다), 세션이 끝난 뒤의 답(조회 401, 넘긴 바꾸는 요청 504), `runtime`이 내려가 있으면 질문이 503이 아니라 504가 되는 까닭(`api-hop`이 연결을 먼저 받는다), `CONSOLE_ORIGIN`의 꼴, 로그의 사건, `api-hop`의 인자. `openapi.yaml`의 `/login`에서 내는 일이 없는 503을 뺐다. 화면이 다루는 값은 그대로다.
- **`owns` 밖의 수정 하나.** `evals/e2e/browser/test_browser_reaches_console.py`는 콘솔의 뼈대를 설정 없이 띄워서, 설정이 필수가 되자 CI의 종단 시험에서 실패했다. 그 시험이 설정을 주게 고쳤다.
- **확인하지 못한 것.** 진짜 Keycloak과 두 서비스에 붙이는 것은 T-141이, 진짜 브라우저로 보는 것은 브라우저 종단 시험이 한다.
- **새로 생긴 일.** `docs/backlog/inbox/T-136-answers-wait-40ms.md`, `docs/backlog/inbox/T-136-login-required-wording.md`.
