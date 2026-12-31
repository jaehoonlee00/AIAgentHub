---
id: T-113
title: 정책 검사의 남은 빈틈 메우기 (PR 106의 검토에서 남은 제안)
role: architect
status: doing
phase: 4
milestone: M3
depends_on: [T-094]
owns: [contracts/harness/README.md, contracts/policy/README.md, contracts/gateway/README.md, contracts/gateway/audit-record.schema.json, docs/architecture/m3.md, docs/decisions/ADR-T083-05-policy-engine-and-control-declaration.md, scripts/check_policy.py, scripts/tests/test_check_policy.py, packages/policy/README.md, services/harness/, services/gateway/contract-check/README.md, services/gateway/tests/test_gateway.py, evals/e2e/contract/test_contract_check_edges.py, evals/real_model/results/, docs/backlog/T-104-stage-two-contracts.md, docs/backlog/T-106-approvals-and-policy-token-identity.md]
---

## 목표

T-094(PR 106)의 검토 셋(`code-reviewer`, `security-reviewer`, `architect`)이 막지 않는 제안으로 남긴 것 가운데 계약과 문서의 빈틈, 그리고 그것을 지키는 검사와 시험을 한 PR에서 닫는다. 규칙과 계약은 `architect`로 정하고 구현은 `backend-dev`로 한다. 설계의 뜻은 바꾸지 않는다.

## 산출물

1. **신청 수 제한에 걸린 호출의 글.** `contracts/harness/README.md`의 "경계가 거부한 호출의 글" 표에 `rate limit exceeded`를 더하고 하네스가 고정 문구를 주게 한다. 지금은 게이트웨이의 `rate limit exceeded (retry after …)`가 그대로 모델에 간다.
2. **"계약이 있는 도구는 통제 선언에 있어야 뜬다".** `contracts/gateway/README.md`에만 있는 이 규칙을 `contracts/policy/README.md`, `docs/architecture/m3.md`, ADR-T083-05에 한 줄씩 적고 `scripts/check_policy.py`에 검사 하나를 더한다. `m3.md`의 "확인하지 못한 것" 표에서 `localRateLimit`의 차례 줄을 T-094의 결과로 고친다.
3. **`contracts/gateway/README.md`의 글.** `RateLimit` 줄에 세 필드가 없는 까닭이 추정임을 적는다. M2 절의 "계약이 없는 패키지로는 뜬다"에 M3의 단서를 단다. 금액을 글자열로 보내면 `policy_denied not_permitted`로 남는다는 줄을 더한다. 검사 서비스 README의 "`0.9999…`는 받지 않는다"를 게이트웨이를 거친 뒤의 사실로 고치고 종단 시험 하나로 박아 둔다.
4. **작업 파일의 옛 경로.** T-106의 `owns`와 T-104의 산출물에 남은, 지워진 `contracts/pending/`을 지금의 것으로 고친다.

## 완료 기준

- 진짜 agentgateway에 기준 설정 그대로를 건 하네스의 시험에서, 같은 실행의 여섯째 전용 신청에 모델이 고정 문구를 받고 게이트웨이의 글(`retry after`)을 받지 않는다.
- 통제 선언과 컨텍스트 패키지의 계약이 어긋난 사본에서 `make check`의 정책 검사가 실패한다(양쪽 방향).
- 종단 구성에서 `2999999.9999999999999999999`가 3,000,000으로 판정되고 접수되는 것, 배정밀도로도 정수가 아닌 금액은 접수되지 않는 것을 본다.
- `make check`가 통과한다. `architect`, `security-reviewer`, `code-reviewer` 검토를 받았다.

## 실제 모델을 부르기 전에

1번이 하네스가 모델에 주는 글을 바꾸므로 작은 회귀 묶음(`evals/real_model/README.md`)을 병합 전에 한 번 돌린다.

- 어림: 실행 9개(R1 2, R2 2, R3 3, R4 2), 모델 호출 30번쯤, `gpt-5.4-mini` 0.03달러쯤. 1달러 아래다.
- 문턱과 횟수: 묶음이 정한 그대로다(`docs/prd/prd-m3.md` 5.3절). 떨어진 항목이 있으면 `--retry`로 한 번만 다시 돌린다.
- 상한: `--max-calls` 기본값 90.
- 새 문구는 실행 하나에 전용 신청이 여섯 번 나가야 모델에 가므로 이 묶음의 질문에서는 나오지 않는다. 묶음은 하네스의 글을 고친 변경이 다른 답을 흔들지 않았는지만 본다.

## 참고

- 권하는 모델: Fable.
- T-095(구성)와 T-096(에이전트 정의)이 함께 돈다. 둘의 `owns`는 고치지 않는다. 네트워크 `policy`를 나누는 자리(`contracts/policy/README.md`의 "OPA를 띄우는 방법", `m3.md` 1절의 네트워크 표와 6절의 "남는 위험")는 T-095가 고친다.
- 원문은 PR 106의 검토 댓글 셋이다.

## 결과

(끝낼 때 채운다)
