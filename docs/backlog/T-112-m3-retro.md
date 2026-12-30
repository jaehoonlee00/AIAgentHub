---
id: T-112
title: M3 회고와 다음 마일스톤 제안
role: product-planner
status: todo
phase: 6
milestone: M3
depends_on: [T-111]
owns: [docs/prd/m3-retro.md, docs/prd/m4-proposal.md, docs/backlog/]
---

## 목표

M3에서 확인된 것과 남은 것을 정리하고, 다음 마일스톤의 후보와 권장안을 사람에게 낸다. 고르지 않은 것은 폐쇄망 검증과 운영 콘솔이고 그 순서는 정해지지 않았다(ADR-0014).

## 산출물

- `docs/prd/m3-retro.md`: 된 것과 안 된 것, 일하는 방식에서 고칠 것, `docs/backlog/inbox/`에 쌓인 제안의 처리.
- 미뤄 둔 것을 다시 본다.
  - 집행률의 근거 금액과 F1, F2(M3의 판정과 회귀 묶음에서 잰 값을 보고 고치는 작업을 만들지 정한다. `docs/prd/prd-m3.md` 5.2절).
  - 패키지의 "편성" 뜻풀이에 전용을 한 줄 적기(T-103이 잰 "옛 값과 새 값을 섞는 답"의 수를 보고 정한다).
  - 지시가 든 거절 사유 뒤의 신청(T-103이 잰 값).
  - `app.context_packages`에 `CHECK` 두기(ADR-T057-01이 미뤘고 M3에서도 하지 않았다).
  - 다른 낱말 안의 "내년", "작년", `/`로 나열한 분기(`docs/prd/m2-retro.md` 6절).
  - 금고에 넣는 비밀의 범위를 넓힐지(모델 키, Langfuse의 키, 서명 키. PRD 6절).
  - 서비스 사이의 상호 확인과 암호화(`docs/architecture/m3.md` 8절).
- `docs/prd/m4-proposal.md`: 후보마다 무엇을 보이는지, 사람이 준비할 것, 권장안과 이유.
- 헌장의 결정 표에 M3에서 내려진 사람 결정이 빠진 것이 있으면 한두 줄로 더한다.

## 완료 기준

- 다음 마일스톤은 스레드에서 사람에게 묻는다(질문 하나에 결정 하나. `docs/02-decision-policy.md`). 답을 받으면 ADR로 남긴다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable.

## 결과

(끝낼 때 채운다)
