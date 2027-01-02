---
id: T-112
title: M3 회고와 다음 마일스톤 제안
role: product-planner
status: done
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

**한 일.**

- **회고.** `docs/prd/m3-retro.md`. PRD 1절의 질문 여덟의 답, 경로마다 더해진 줄 수, 계획과 달랐던 것, 검토의 비용, 고칠 규칙, 남은 것의 처리.
- **다음 마일스톤의 제안.** `docs/prd/m4-proposal.md`. 권장안은 폐쇄망 검증이고, 준비 없이 시작하는 앞의 절반(외부망을 끊고 가짜 모델로)과 준비가 필요한 뒤의 절반(오픈 모델)으로 나눈다. 2027-01-01에 이 작업의 스레드에서 폐쇄망 검증과 운영 콘솔 가운데 하나를 고르게 물었다. 2027-01-02에 운영 콘솔로 답을 받았다(ADR-0018). 첫 작업은 T-126~T-129다.
- **작업 파일 넷.** 마일스톤의 결정과 상관없이 시작할 수 있다.

| 작업 | 역할 | depends_on | 하는 일 |
|---|---|---|---|
| T-122 | architect | T-112 | 단계 2의 계약의 글 |
| T-123 | backend-dev | T-112 | 한 메시지의 전용 두 건 |
| T-124 | backend-dev | T-122 | 신원과 금고의 남은 빈틈 |
| T-125 | qa-engineer | T-112 | M2 시연의 전용 명령을 종단 시험으로 |

T-122, T-123, T-125는 경로가 겹치지 않아 함께 돌 수 있다.

- **제안함의 다섯을 모두 처리했다.** 파일은 지웠다. T-102의 것은 T-125, T-103의 것은 T-123, T-107과 T-108과 T-109의 것은 T-122다. PR 댓글에만 있던 것과 미뤄 둔 것의 처리는 회고 6절에 있다.
- **`docs/03-workflow.md`.** "계약 먼저"의 예외에 `contracts/approvals/writer.openapi.yaml`을 더하고, 반영하지 않은 제안을 PR의 마지막 댓글에 모으게 했다. 병합 조건은 바뀌지 않는다.
- **`docs/00-charter.md`**(`owns` 밖. 이 작업의 산출물이 시킨 것이다). 결정 표에 ADR-0017 한 줄.

**가정한 것과 확인하지 못한 것.**

- 줄 수는 `git diff --numstat 39b9907 fad3a1f`로 더해진 줄을 경로마다 센 것이다. 시험은 `tests/`와 `integration/` 아래의 것이다.
- "수정 필요"가 나온 PR의 수는 댓글의 앞부분을 글로 찾은 어림이다. 실제 모델의 비용은 작업 파일의 어림을 더한 것이고 청구된 금액이 아니다.
- M4의 비용은 어림이다. GPU의 시간(20~40시간)은 근거가 약하다. vLLM을 CPU로 띄우는 것은 돌려 보지 않았다.
