---
id: T-023
title: M1 회고와 다음 마일스톤 제안
role: product-planner
status: todo
phase: 6
milestone: M1
depends_on: [T-021]
owns: [docs/prd/m1-retro.md, docs/prd/m2-proposal.md, docs/backlog/]
---

## 목표

M1에서 배운 것을 정리하고, 다음에 무엇을 할지 사람이 고를 수 있게 제안한다.

## 산출물

- `docs/prd/m1-retro.md`: PRD 1절의 질문 다섯에 대한 답, 계획과 달랐던 것, 병렬 작업에서 부딪힌 것, 고칠 규칙.
- `docs/prd/m2-proposal.md`: PRD 7절의 후보를 비교하고 순서를 권한다. 후보마다 보여 줄 것, 필요한 것, 위험을 적는다.
- `docs/backlog/inbox/`에 남은 제안을 작업으로 옮기거나 이유를 적고 닫는다.

## 완료 기준

- 다섯 질문마다 근거(시험 결과나 PR)를 적었고, 확인하지 못한 것은 그렇게 적었다. 질문 5는 T-022의 상태를 따른다.
- 다음 마일스톤의 순서를 `docs/02-decision-policy.md`의 형식으로 사람에게 물었다. 답을 받기 전에는 M2의 작업을 만들지 않는다.
- `inbox/`에 처리하지 않은 제안이 없다. `make check`가 통과한다.

## 참고

T-013이 제안했으나 M1에서 하지 않기로 한 것이다. `m2-proposal.md`에서 해당 후보의 "필요한 것"에 넣는다.

- **도구 호출 수의 상한.** `AGENT_MAX_MODEL_CALLS`는 모델 호출만 센다. 모델이 응답 하나에 도구 호출을 많이 넣으면 모두 동시에 나간다(보안 검토에서 150개를 확인했다). 도구 결과에 섞인 지시문이 이를 유도하면 게이트웨이와 원장에 부하가 몰린다. 응답 하나의 호출 수나 동시 실행 수를 제한하고, 넘었을 때의 동작을 `contracts/common.md`와 `contracts/harness/README.md`에 먼저 적는다. 미룬 이유: M1은 루프백에서 합성 데이터를 조회만 하고, 생략한 것으로 `docs/architecture/m1.md` 7절에 이미 있다.
- **쓰기 도구의 멱등 키.** 도는 도중에 끊긴 도구 호출은 재개하면 새 `call_id`로 다시 나가서, 받는 쪽이 같은 동작인지 알 수 없다. 시간 초과 때 모델에게 돌려주는 고정 문구도 이미 실행됐을 수 있다는 것을 알리지 않는다. 재개해도 바뀌지 않는 멱등 키를 `contracts/gateway/`와 `contracts/harness/`에 넣는다. **쓰기 도구를 여는 작업보다 앞서야 한다.** 미룬 이유: M1은 조회만 하고, 쓰기의 중복 실행 방지는 PRD 6절의 범위 밖이다.

## 결과

(끝낼 때 채운다)
