---
id: T-148
title: M4 회고와 다음 마일스톤 제안
role: product-planner
status: todo
phase: 6
milestone: M4
depends_on: [T-147]
owns: [docs/prd/m4-retro.md, docs/prd/m5-proposal.md, docs/backlog/, docs/00-charter.md, docs/03-workflow.md]
---

## 목표

M4에서 확인된 것과 남은 것을 정리하고, 다음 마일스톤의 후보와 권장안을 사람에게 낸다.

## 산출물

- `docs/prd/m4-retro.md`: `docs/prd/prd-m4.md` 1절의 질문 여섯의 답(질문 1은 항목마다 조합으로 끝난 것과 직접 만든 것을 줄 수와 함께), 계획과 달랐던 것, 일하는 방식에서 고칠 것.
- M4의 PR마다 "남은 제안" 댓글과 `docs/backlog/inbox/`에 쌓인 것을 작업으로 만들거나 까닭을 적어 닫는다. 아래도 다시 본다.
  - `docs/prd/m3-retro.md` 6절에서 아직 미룬 줄과, `docs/architecture/m4.md` 8절의 생략한 것.
  - PR 136의 남은 제안 1~4(전용 두 건의 고정 문구, 거부된 신청을 다른 건과 함께 다시 요청하는 경우, 남는 막을 계약에 적기, 막은 호출의 수 세기). 모델에 가는 글을 고칠 때 함께 잰다.
  - T-147이 센 두 부서의 뒤바뀜.
- `docs/prd/m5-proposal.md`: 후보마다 무엇을 보이는지, 사람이 준비할 것, 비용의 어림, 권장안과 이유. 폐쇄망 검증은 아직 하지 않은 후보다(`docs/prd/m4-proposal.md`).
- 헌장의 결정 표에 빠진 L0 ADR이 있으면 한 줄씩 더한다.

## 완료 기준

- 다음 마일스톤은 스레드에서 사람에게 묻는다(질문 하나에 결정 하나. `docs/02-decision-policy.md`). 답을 받으면 ADR로 남긴다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 결과

(끝낼 때 적는다)
