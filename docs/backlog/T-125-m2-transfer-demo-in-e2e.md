---
id: T-125
title: M2 시연의 전용 명령을 종단 시험으로 옮기기
role: qa-engineer
status: todo
phase: 4
milestone: M4
depends_on: [T-112]
owns: [evals/demo/, evals/e2e/contract/, docs/prd/m2-demo.md]
---

## 목표

`python -m evals.demo.transfer`(`docs/prd/m2-demo.md` 7절)는 M3에서 정책과 허용 목록이 바뀐 뒤 표와 어긋난 채로 있었고, T-102가 손으로 돌릴 때까지 아무도 몰랐다. 단위 시험은 결과를 부르는 말만 본다. 시연이 조용히 깨지지 않게 한다.

## 산출물

- 여섯 신청의 기대(`EXPECTED`)를 종단 시험이 이미 보는 것(`evals/e2e/contract/`, `evals/e2e/control/`)과 견준다.
  - 모두 겹치면 그 명령을 없애고 `m2-demo.md` 7절이 같은 것을 보이는 M3 시연을 가리키게 한다.
  - 겹치지 않는 것이 있으면 명령의 여섯 신청을 종단 시험 하나로 돌린다. 기대를 두 곳에 적지 않는다.

## 완료 기준

- 정책의 건당 한도를 바꾼 사본에서 그 시험이 실패한다. 명령을 없앴으면 그것을 대신 보는 시험이 실패하는 것을 적는다.
- `make check`와 고친 시험이 통과한다. `code-reviewer` 검토를 받았다. 실제 모델은 부르지 않는다.

## 결과

(끝낼 때 채운다)
