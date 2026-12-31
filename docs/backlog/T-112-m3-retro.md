---
id: T-112
title: M3 회고와 다음 마일스톤 제안
role: product-planner
status: todo
phase: 6
milestone: M3
depends_on: [T-111]
owns: [docs/prd/m3-retro.md, docs/prd/m4-proposal.md, docs/backlog/, docs/03-workflow.md]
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
- T-118이 미룬 것을 처리한다. 하지 않기로 한 것은 이유를 회고에 한 줄로 적는다.
  - `docs/03-workflow.md`의 "계약 먼저": 구현과 시험이 견주는 계약 파일에 `contracts/approvals/writer.openapi.yaml`(실행 서비스의 시험이 오류 코드의 목록을 견준다)이 빠져 있다. 미룬 까닭: 계약만 먼저 고치면 `make check`가 막으므로 틀린 채 병합되지 않는다. 같은 자리의 "지금은 디렉터리가 없고"는 T-108이 `contracts/pending/`을 지우면 다시 맞는다. 맞는지 본다.
  - 전용의 두 부서를 가리는 줄의 보강(PR 109의 마지막 댓글. `libs/context/`, `contracts/context/`의 스키마 두 사본): `between`과 `only_from`, `only_to`의 겹침 검사, `between`을 아는 낱말로 치는 것을 묶는 시험, 스키마의 `between` 설명, "0원"과 "1,원"이 금액으로 지나는 것. 미룬 까닭: 지금 패키지에서는 일어나지 않고 줄의 방향이 틀리지 않는다. 그 낱말 목록을 다시 고칠 때 함께 한다. 긴 메시지의 시간 시험은 여유가 있지만(잰 값 최대 18.3, 문턱 40) CI에서 흔들리면 회고를 기다리지 않고 고친다.
  - `services/harness/tests/test_writes.py`의 `test_other_rpc_errors_are_not_denials`에 `rate limit exceeded (…)` 한 줄, `services/mcp-servers/expense-ledger/tests/test_writer_units.py`의 시작 실패 시험에 기준 지표의 조항이 둘인 경우. 미룬 까닭: 지금 맞게 돌고, 나중에 코드가 바뀔 때를 위한 시험이다.
- `docs/prd/m4-proposal.md`: 후보마다 무엇을 보이는지, 사람이 준비할 것, 권장안과 이유.
- 헌장의 결정 표에 M3에서 내려진 사람 결정이 빠진 것이 있으면 한두 줄로 더한다.

## 완료 기준

- 다음 마일스톤은 스레드에서 사람에게 묻는다(질문 하나에 결정 하나. `docs/02-decision-policy.md`). 답을 받으면 ADR로 남긴다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable.

## 결과

(끝낼 때 채운다)
