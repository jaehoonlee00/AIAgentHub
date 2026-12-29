---
id: T-058
title: 패키지 검사가 막는 보이지 않는 글자를 계약대로 넓히기
role: backend-dev
status: doing
phase: 4
milestone: M2
depends_on: [T-041, T-057]
owns: [libs/context/, contracts/context/README.md]
---

## 목표

T-057이 `contracts/context/README.md`의 검사 규칙 1에 "보이지 않는 글자"의 표를 두고 범위를 넓혔는데(ADR-T057-02) `aiagenthub_context`는 옛 범위(범주 Cc, Cf, Zl, Zp, Cs)만 막는다. 계약이 코드보다 넓다. `영업1팀`과 `영업1팀ㅤ`(한글 채움 글자 U+3164)처럼 눈으로 가릴 수 없는 두 값을 가진 패키지가 검사를 통과하고 검사 서비스는 둘을 다른 부서로 본다. 코드를 계약에 맞춘다.

제안의 원본은 `docs/backlog/inbox/T-057-context-check-invisible-characters.md`였다. 이 작업 파일로 옮기고 지웠다.

## 산출물

- `libs/context/`의 글자 검사를 계약의 표와 같게 한다. 범주 Co와 Cn, U+0020이 아닌 Zs, 한글 채움 글자, 변형 선택자, 그리지 않는 결합 글자, 빈 꼴로 그려지는 글자를 더한다. 목록의 원본은 계약의 표다.
- 시험은 표의 줄마다 글자 하나씩으로 본다. 부서의 값에 U+3164를 붙인 패키지가 틀린 패키지로 나오고 `finance-budget`의 판이 그대로다.
- `libs/context/README.md`의 "계약에 없는데 이 코드가 정한 것"에서 계약으로 옮겨진 줄을 빼고 계약을 가리킨다.
- 계약의 규칙 1 아래 "코드가 따라올 때까지는 … 위 두 줄만 막는다"는 줄을 지운다. `contracts/`에서 고치는 것은 이 한 줄뿐이다.
- T-041(PR 51)의 재검토에서 반영하지 않은 막지 않는 제안 일곱 가지 가운데 `libs/context/` 안에서 할 만한 것을 하고, 하지 않는 것은 이유를 적는다.

## 완료 기준

- 위 시험이 `make check`에 들어가 통과한다.
- 공개된 함수의 이름과 꼴이 바뀌지 않는다. `services/harness/`(T-043), `services/gateway/contract-check/`(T-044), `uv.lock`을 고치지 않는다.
- `code-reviewer`, `security-reviewer`(검사는 통제다), `architect`(계약의 한 줄) 검토를 받았다.

## 참고

- M2 검증(T-053)이 이 작업에 기댄다. 이 PR에서 T-053의 `depends_on`에 T-058을 더한다. 그러지 않으면 검증이 집행되지 않는 규칙을 통제로 센다.

## 결과

(끝낼 때 채운다)
