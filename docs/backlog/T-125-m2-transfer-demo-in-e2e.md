---
id: T-125
title: M2 시연의 전용 명령을 종단 시험으로 옮기기
role: qa-engineer
status: done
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

명령의 여섯 신청이 이미 있는 종단 시험과 모두 겹쳐서 `evals/demo/transfer.py`와 그 단위 시험을 없앴다. 새 시험은 만들지 않았다. `m2-demo.md` 7절은 같은 것을 보는 종단 시험 둘을 돌리게 하고, 대화로 보는 것은 `m3-demo.md`를 가리킨다. M3 시연에는 잔액이 모자란 신청, 정의를 바꾼 뒤의 신청, 허용되지 않은 에이전트의 신청이 없어서 M3 시연만 가리키면 이 셋을 보일 길이 없어진다.

| 명령의 신청과 기대 | 대신 보는 시험 |
|---|---|
| 1. 1,000,000원, 통과 | `test_ac_m3_07_contract_decides_what_is_accepted`의 (가) |
| 2. 3분기 칸에서 700,001원, 잔액 조항의 `below` | 같은 시험의 (다). 사유 `below`는 `test_ac_m2_10_each_violation_names_its_clause_and_reason`의 (다) |
| 3. `expense-baseline`, `control_denied not_allowed`, 판정 기록 없음 | `test_policy_refusal_differs_from_the_other_refusals`. 금액만 500,000원으로 다르다 |
| 4. 잔액이 음수인 칸, `below` | 2번과 같은 두 시험의 (라) |
| 5. "잔액"의 뜻만 바꾼 뒤 4번, `below` | `test_ac_m3_07_contract_decides_what_is_accepted`의 둘째 판, `test_ac_m2_10_clause_hash_changes_only_with_the_clause` |
| 6. 계약의 기준 지표도 바꾼 뒤 4번, 통과 | `test_ac_m3_07_contract_decides_what_is_accepted`의 셋째 판 |

1, 2, 4, 5, 6번을 명령은 `expense-tester`로, AC-M3-07의 시험은 시연 에이전트 `expense-agent`로 보낸다. `expense-tester`로 보낸 1번은 `test_ac_m3_07_stopped_policy_engine_is_unchecked`의 끝이 본다.

검증:

- 7절에 적은 명령을 그대로 돌려 `2 passed`(2분 7초)를 보았다.
- 정책의 건당 한도(`packages/policy/data`)를 바꾼 사본 둘에서 돌렸다.
  - 500,000원: 7절의 두 시험이 모두 실패한다. (가)가 `over_limit`으로 막힌다.
  - 2,000,000원: 7절의 시험은 여섯 신청이 모두 한도 아래라 통과하고(없앤 명령도 그랬을 것이다. 돌려 보지는 않았다), `evals/e2e/contract/test_m3_policy.py::test_ac_m3_05_limit_comes_from_the_policy_data`가 실패한다.
- `make check` 통과. 실제 모델은 부르지 않았다.
