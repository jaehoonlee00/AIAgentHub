---
id: T-021
title: M1 통합 검증 보고와 시연 절차
role: qa-engineer
status: todo
phase: 5
milestone: M1
depends_on: [T-018, T-019, T-020]
owns: [docs/prd/m1-verification.md, docs/prd/m1-demo.md, evals/]
---

## 목표

M1의 수용 기준이 실제로 채워졌는지 처음부터 다시 돌려 확인하고, 사람이 그것만 읽고 판단할 수 있는 보고를 쓴다.

## 산출물

- `docs/prd/m1-verification.md`: 기준 16개마다 통과 여부, 확인 방법, 확인하지 못한 것. 헌장의 M1 성공 기준 여섯 단계와도 맞춘다.
- `docs/prd/m1-demo.md`: PRD 4절의 시연을 사람이 따라 할 수 있는 명령. 강제 종료와 재개, Langfuse 화면, 감사 기록 보기를 담는다.

## 완료 기준

- 깨끗한 복제본과 새 볼륨에서 `make check`, `make check-integration`, `make e2e`를 돌린 결과가 보고에 있다.
- Langfuse를 함께 띄워 하네스가 보낸 트레이스를 세션 ID로 찾고, 중단 전과 재개 뒤의 실행, 입력과 출력, 걸린 시간이 보이는지 확인했다. 화면을 갈무리해 보고에 넣거나, 못 했으면 이유를 적었다.
- 가짜 모델로 시연 절차를 적힌 그대로 따라 해 봤고, 실제 모델로 확인해야 할 단계를 표시했다.
- 자동 기준 13개 가운데 통과하지 못한 것이 있으면 `docs/backlog/inbox/`에 제안이 있다.
- 실모델 기준 3개를 확인하지 못했으면 "가짜 모델로 경로만 확인"이라고 적고 M1을 완료로 쓰지 않는다.
- `make check`가 통과한다.

## 참고

- T-018이나 T-019가 `inbox/`에 고칠 것을 남겼으면 이 작업보다 먼저 고친다. `product-planner`가 번호를 붙여 작업으로 만들고 이 작업의 `depends_on`에 더한다. 조정자는 T-018과 T-019의 보고에 제안이 있으면 그 작업부터 돌린다.

## 결과

(끝낼 때 채운다)
