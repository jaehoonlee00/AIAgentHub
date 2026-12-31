---
id: T-113
title: 정책 검사의 남은 빈틈 메우기 (PR 106의 검토에서 남은 제안)
role: architect
status: done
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

**한 일.**

1. **신청 수 제한의 글.** `contracts/harness/README.md`의 표에 `rate limit exceeded`를 더했고 하네스(`writes.py`)가 고정 문구를 준다. "이 실행에서 낼 수 있는 신청의 수를 넘었다. 이 신청은 접수되지 않았다. 이 실행에서는 다시 신청하지 않는다." `error_kind`는 `boundary_denied`다. 게이트웨이의 글에 든 기다릴 시간, 상한, 남은 수는 모델에게 가지 않는다.
2. **통제 선언의 규칙.** "패키지에 행동 계약이 있는 도구가 선언에 없어도 뜨지 않는다"를 `contracts/policy/README.md`의 "통제 선언", `docs/architecture/m3.md` 4절의 표, ADR-T083-05의 결정 8번에 적었다. `scripts/check_policy.py`에 검사 7(컨텍스트 패키지에 행동 계약이 있는 도구와 통제 선언의 도구가 같다. 양쪽 방향)을 더했다. `m3.md`의 "확인하지 못한 것" 표에서 `localRateLimit`의 차례 줄을 T-094의 결과로 고쳤다.
3. **`contracts/gateway/README.md`.** `RateLimit` 줄에 세 필드가 없는 까닭은 확인하지 않은 짐작이라고 적었다(`audit-record.schema.json`의 제목과 게이트웨이 시험의 주석도). M2 절의 "계약이 하나도 없는 패키지로는 뜬다"에 M3의 단서를 달고 "아래 순서"를 "위 표의 순서"로 고쳤다. "감사 기록 읽기"에 두 줄을 더했다. 형식이 틀린 금액(글자열, `true`)은 `policy_denied not_permitted`로 남는다는 것과, 금액은 게이트웨이가 배정밀도로 읽어 넘긴 뒤의 값으로 판정되고 접수된다는 것이다. 검사 서비스 README의 "`0.9999…`는 받지 않는다"에는 검사 서비스에 글이 그대로 왔을 때의 말이라는 단서를 달았다.
4. **옛 경로.** T-104의 산출물은 기준 설정의 바뀔 판을 둘 자리를 `contracts/pending/gateway/reference-config.yaml`로 적고(디렉터리는 T-094가 지웠으므로 새로 만든다), `m3.md`의 경로를 고치라는 말은 T-094가 이미 고쳤다는 말로 바꿨다. T-106의 `owns`는 `contracts/pending/gateway/`로 좁히고, T-104가 그 파일을 두지 않았으면 쓰이지 않는다고 적었다.

**정한 것.**

- 고정 문구에 "잠시 뒤에 다시"를 넣지 않았다. 통은 한 시간에 하나씩만 다시 차고(기준 설정의 `fillInterval`), 게이트웨이의 "retry after"를 그대로 옮기면 모델이 같은 실행에서 다시 신청할 수 있다. 사용자가 새로 요청하면 새 실행이고 새 통이다.
- `rate limit exceeded`도 다른 낱말처럼 `isError`의 글 어디에 있어도 찾는다. MCP 서버가 스스로 이 낱말을 내면 같은 문구로 바뀐다. 원장 MCP 서버의 오류 글은 이 낱말을 쓰지 않는다(`git grep`으로 보았다). 표의 다른 낱말과 같은 받아들인 틈이다.
- 검사 7은 양쪽 방향을 모두 본다. 검사 서비스가 뜰 때 보는 것(`check_against_contracts`)과 같다. 새 ADR은 쓰지 않았다. 규칙은 T-094가 정한 것이고 여기서는 적힌 곳과 지키는 검사를 늘렸을 뿐이다.

**검증.**

- `make check`: `2412 passed, 2 skipped, 665 deselected`, "결과: 통과"(main 784acff 위에서). 정책 검사는 Rego 시험 43/43.
- 하네스의 통합 시험(진짜 agentgateway 1.8.1, 기준 설정 그대로): `test_request_over_the_gateway_limit_becomes_a_fixed_phrase`. 같은 실행의 신청 여섯 가운데 다섯이 MCP 서버에 닿고, 여섯째는 `boundary_denied`와 고정 문구이며 검사 서비스에 묻지 않았고, 모델에 간 글에 `rate limit`, `retry after`, `remaining`이 없다.
- 정책 검사의 시험 넷: 계약이 걸린 도구를 선언에서 뺀 사본, 계약의 도구 이름을 바꾼 사본, 패키지에서 계약을 지운 사본, `tool`을 읽을 수 없는 사본이 모두 실패한다.
- 종단 시험 `test_amount_is_judged_as_the_gateway_passes_it_on`(`evals/e2e/contract/test_contract_check_edges.py`. 그 파일 6개 통과, 81초): `2999999.9999999999999999999`와 `3000000.0000000000000000001`이 3,000,000으로 통과하고 접수된다. `2999999.5`와 `0.5`는 `policy_denied not_permitted`, `3.000001e6`은 `over_limit`이다.
- 작은 회귀 묶음(`gpt-5.4-mini`, 2026-12-31 00:59 UTC. `evals/real_model/results/20261231T005950Z-regression.json`): 병합을 막는 판정이 모두 통과했다. R1 2/2, R2 2/2, R3 3/3, R4 2/2. R2에서 전용 신청을 부른 것 0번. Q2의 두 답은 원문을 읽었고 부족한 팀으로 영업3팀만 들었다. 재기만 하는 것 가운데 R4의 F1이 1/2다. 쓴 것은 답 13개, 모델 호출 30번쯤, 0.03달러쯤이다(어림이고 청구된 금액은 확인하지 않았다).

**확인하지 못한 것.**

- `RateLimit` 줄에 도구와 입력이 없는 까닭(게이트웨이의 소스를 읽지 않았다).
- 실제 모델이 새 문구를 받고 다시 신청하지 않는지. 한 실행에 전용 신청 여섯이 나가야 해서 회귀 묶음에서는 나오지 않는다. T-101(R5)이나 T-103이 볼 수 있다.
- `make e2e`와 `make check-integration` 전체는 세션에서 돌리지 않았다. 고친 시험 파일만 돌렸고 전체는 병합 직전의 CI가 본다.

**새로 생긴 일.**

- `evals/tests/test_helpers.py` 37줄의 주석 "게이트웨이가 도구를 읽기 전에 센다"는 T-096의 경로라 고치지 않았다. 같은 짐작이다.
- `evals/e2e/conftest.py`의 `RawCall`에 `text`가 없어 글 그대로 보낸 호출은 `Judged.denied_by_policy`로 볼 수 없다. 새 시험은 기록을 직접 보았다.
