---
id: T-019
title: 중단, 경계, 트레이스, 비밀의 종단 시험
role: qa-engineer
status: doing
phase: 5
milestone: M1
depends_on: [T-016, T-017]
owns: [evals/e2e/failure_boundary/]
---

## 목표

구성요소가 죽거나 경계를 돌아가려 할 때도 기준이 지켜지는지 전체를 띄워 확인한다.

## 산출물

- AC-07, AC-08, AC-09, AC-12, AC-13, AC-15, AC-16의 시험. 기준 하나에 시험이 하나 이상이고 이름에 번호를 넣는다.

## 완료 기준

- `make e2e`에서 일곱 기준의 시험이 통과하거나, 아래 규칙대로 `xfail`과 `inbox/` 제안이 있다. 세 번 이어 돌린 결과를 결과에 적는다.
- `docs/prd/prd-v0.md` 5절에 적힌 관찰을 빠짐없이 확인한다. AC-08은 `expense-tester`의 대조군까지, AC-15는 같은 때 보낸 정상 호출의 성공까지 본다.
- AC-09는 `runtime` 컨테이너를 SIGKILL로 죽인다. 첫 도구의 `tool.received`는 전체에서 한 줄이다.
- AC-16은 모델 키와 함께 도구 토큰과 서명 키도 찾는다. 트레이스, 감사 기록, DB 전체, 모델 요청 본문, 모든 서비스의 로그를 뒤진다. 찾는 함수가 일부러 심은 문자열을 찾아내는지도 확인한다.
- 통과하지 못한 기준은 시험을 느슨하게 고치지 않고 `docs/backlog/inbox/`에 고칠 모듈을 제안한다. 그 시험은 `xfail`로 두고 결과에 적는다. 고치는 작업이 `xfail`을 지운다.
- `security-reviewer` 검토를 받았다. `make check`가 통과한다.

## 참고

- T-018과 동시에 진행할 수 있다. 공용 도구나 `conftest.py`를 고쳐야 하면 그 부분만 작은 PR로 먼저 병합한다.

## 결과

(끝낼 때 채운다)
