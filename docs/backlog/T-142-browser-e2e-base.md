---
id: T-142
title: 브라우저 종단 시험의 기반
role: qa-engineer
status: doing
phase: 5
milestone: M4
depends_on: [T-134, T-137, T-141]
owns: [evals/src/, evals/tests/, evals/README.md, evals/e2e/conftest.py, evals/e2e/base/, evals/e2e/browser/, infra/compose.e2e.yaml, scripts/, .github/]
---

## 목표

브라우저 기준을 나눠 맡을 셋(T-143, T-144, T-145)이 함께 쓰는 도구를 만든다. 셋이 서로 기다리지 않고 돌게 하려는 것이다.

## 산출물

- 사람마다 따로인 브라우저(쿠키가 섞이지 않는다)를 열고 로그인 화면으로 로그인하는 도우미. 화면의 글, 나간 요청, 콘솔의 메시지를 읽는 도우미.
- 콘솔과 서비스가 **받은 요청과 저장소의 값**을 함께 보는 길. 화면의 글만으로 통과시키지 않기 위해서다(`docs/prd/prd-m4.md` 5절).
- 접근 토큰의 수명을 줄인 영역, Keycloak에서 로그인 끊기, 다른 출처의 페이지(다른 호스트, 같은 호스트의 다른 포트)를 여는 작은 서버, 기록 파일을 못 읽게 하기.
- `evals/README.md`에 M4의 기준 25개의 자리와 도구의 표. `evals/tests/test_definitions.py`가 M3와 같게 표와 PRD를 견준다.
- 기반의 시험 하나: 로그인해 조회 질문을 보내고 도구 호출과 답을 본다.

## 완료 기준

- 기반의 시험이 CI에서 돈다. 실패하면 화면의 그림이 남고, 그림과 출력에 토큰, 쿠키, 비밀번호가 없다.
- CI의 종단 시험의 시간을 재어 "결과"에 적는다. 셋이 시험을 더하면 몫의 시간 제한(30분)에 가까워질 것으로 보이면 여기서 몫을 늘린다(`scripts/ci.py`의 `HEAVY`도). 뒤의 셋은 CI를 고치지 않는다.
- `make check`, `make e2e`가 통과한다. `code-reviewer`와 `security-reviewer`(CI, 시험의 비밀) 검토를 받았다.

## 참고

- 브라우저 시험은 단계 2의 구성에서만 돈다. 표시는 `stage2_only`다.
- 시험이 직접 읽은 기록과 콘솔의 답을 견주려면 `transfer_trail`을 쓴다. 승인 창구의 코드와 함께 쓰지 않는다.

## 결과

(끝낼 때 적는다)
