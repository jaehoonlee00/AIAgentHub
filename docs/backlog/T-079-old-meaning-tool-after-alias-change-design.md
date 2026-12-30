---
id: T-079
title: 뜻을 바꾼 말을 M1의 도구가 옛 뜻으로 답하는 길을 코드로 막는 설계
role: architect
status: done
phase: 6
milestone: M2
depends_on: [T-078]
owns: [docs/decisions/ADR-T079-01-tool-output-matches-asked-metric.md, contracts/harness/, contracts/context/README.md, contracts/pending/, contracts/telemetry/README.md, contracts/gateway/README.md, docs/architecture/m2.md, docs/prd/prd-m2.md]
---

## 목표

"잔액"이 집행 잔액을 가리키게 바꾼 판에서 실제 모델이 `query_budget_metric`이 아니라 `get_budget_status`를 부르면, 이 도구는 가용 잔액만 주므로 옛 뜻의 값으로 답한다. 정의를 바꿨는데 답이 따라 바뀌지 않는다. M2가 보이려던 것의 틈이고, M3의 전용 신청은 잔액에 기대므로 쓰기를 열기 전에 막는다. 막는 방법을 정해 계약과 ADR로 남긴다. 구현은 T-080이다.

## 본 것

- 바꾼 판의 Q5("영업3팀 2026년 하반기 해외출장비 얼마나 남았어?")를 23번 물어 1번 났다. 답은 "가용 잔액 300,000원, -400,000원"이었고 맞는 답은 집행 잔액 2,100,000원이다(`evals/real_model/results/20261230T093758Z.json`의 AC-M2-16 2번째).
- 첫 판에서는 두 도구의 지표가 같아 드러나지 않는다. T-054의 판정에서도 첫 판의 "잔액" 질문에 `get_budget_status`를 고른 것이 있었다(AC-11 1번, AC-14 2번).
- 자동 시험은 가짜 모델이 정해 둔 도구를 부르므로 잡지 못한다.

## 산출물

- `docs/decisions/ADR-T079-01-tool-output-matches-asked-metric.md`: 질문의 말이 가리키는 지표가 그 도구가 주는 지표(`bindings.json`의 `tool_outputs`)에 없을 때 하네스가 어떻게 할지. 보내지 않고 고정 문구로 시맨틱 조회를 쓰게 할지, 다른 방법일지 정한다. 버린 대안과 남는 틈을 적는다.
- `contracts/harness/`와 필요하면 `contracts/context/README.md`에 규칙을 적는다. ADR-T066-01의 "묻지 않은 지표의 조회 막기"와 같은 자리에 놓이는지, 견주는 순서가 어떤지 적는다.
- T-080이 가짜 모델로 확인할 경우의 목록(막히는 것, 막히면 안 되는 것).
- 설계가 `contracts/context/bindings.json`이나 그 스키마처럼 구현 쪽의 사본을 시험이 견주는 파일을 바꾸면, 바꿀 내용을 `contracts/pending/`에 두고 T-080이 옮기게 한다(`docs/03-workflow.md`의 "계약 먼저"). 실패 종류(`error_kind`)를 새로 두면 `contracts/telemetry/README.md`, `contracts/gateway/README.md`, `docs/architecture/m2.md`의 해당 표도 함께 고친다. T-080의 `owns`에 없는 경로가 더 필요하면 "결과"에 적는다.

## 완료 기준

- **PRD 4.7절의 Q8-2와 부딪히는지 먼저 본다.** "영업2팀은 얼마나 남았어?"는 바꾼 판에서도 M1의 도구로 가용 잔액을 답하는 것이 정답으로 적혀 있다. 막는 규칙이 이것과 부딪히면 PRD를 고치지 않는다. 시연 질문의 정답은 기획자의 것이다. 부딪히지 않는 규칙을 먼저 찾고, 없으면 멈춰서 부딪히는 자리와 선택지를 "결과"와 `docs/backlog/inbox/`에 적고 조정자에게 알린다. `product-planner`가 그 줄을 정한 뒤에 잇는다.
- 지침의 글로 고치지 않는다. 이 모델은 지침의 자리와 순서에 다른 답까지 흔들린다(T-046, T-074).
- M1의 수용 기준(AC-05, 11, 14)의 대화가 이 규칙으로 막히지 않는다는 것을 글로 보였다.
- **실제 모델은 부르지 않는다.** 설계는 기록된 대화(`evals/real_model/results/`)와 코드로 한다. 실제 모델로 재야만 정할 수 있는 것이 나오면 호출 수와 비용의 어림을 적고 멈춰 조정자에게 알린다.
- `make check`가 통과한다. `contracts/`를 고치므로 `architect`(작성자와 다른 서브에이전트)와 `code-reviewer`, 도구 경계에 닿으므로 `security-reviewer` 검토를 받았다.

## 참고

- 옮겨 온 제안: `inbox/T-053-balance-question-answered-by-m1-tool.md`. 파일은 T-055가 지웠다.
- 하네스는 이미 묻지 않은 지표의 조회를 게이트웨이로 보내지 않는다(ADR-T066-01). 견주는 것은 `metric_arguments`에 적힌 시맨틱 조회의 입력뿐이고 `get_budget_status`는 보지 않는다.

## 결과

### 정한 것

물은 지표를 주지 않는 도구의 호출을 하네스가 게이트웨이로 보내지 않는다(ADR-T079-01, `contracts/harness/README.md` "컨텍스트 패키지" 8번).

- `bindings.json`의 `tool_outputs`에 있는 도구의 호출이면, 물은 지표(ADR-T066-01의 것 그대로)가 모두 그 도구가 주는 지표에 들어야 보낸다. 하나라도 없으면 `error_kind`가 `not_provided`인 실패와 고정 문구를 돌려준다. 문구는 조회 도구에 사용자가 쓴 말 그대로 넘겨 조회하라는 것이다.
- 물은 지표가 비어 있으면 보낸다. 에이전트의 도구 목록에 `metric_arguments`의 도구가 없으면 견주지 않는다.
- 자리는 ADR-T066-01과 같다. 순서는 `not_available`, 6번(`not_asked`), 8번(`not_provided`)이다.
- `bindings.json`과 그 스키마는 바꾸지 않았다. `contracts/pending/`은 만들지 않았다. T-080은 `contracts/`를 건드리지 않는다.
- 실패 종류 `not_provided`를 새로 두었다. `contracts/harness/event.schema.json`, `contracts/telemetry/README.md`, `contracts/gateway/README.md`, `docs/architecture/m2.md`의 표를 함께 고쳤다.

### PRD 4.7절의 Q8과 부딪힌 것

부딪혔다. Q5와 Q8-2는 꼴이 같아(부서 하나에 "얼마나 남았어?") Q5의 길만 막는 규칙이 없다. 범위로 가르면(칸 하나는 보내기) 칸 하나 질문이 옛 뜻으로 남는다. 조정자에게 알렸고, 조정자가 따로 스레드를 띄우지 않고 이 PR에서 `product-planner` 서브에이전트의 판단을 받아 Q8 줄을 고치라고 정했다. 그래서 `owns`에 `docs/prd/prd-m2.md`를 더했다. 고친 것은 4.7절 표의 Q8 줄 하나이고 기획자 서브에이전트가 썼다.

- 바꾼 판의 Q8-2 정답은 "집행 잔액 3,900,000원"(시맨틱 조회)이다. 금액은 그대로다. 그 칸의 약정이 0이다. Q8의 첫 질문은 두 판에서 그대로다.
- M2의 완료 판정(2026-12-30) 뒤에 정답 칸을 바꾼 것이다. 바꾼 판의 Q8을 보는 수용 기준은 없어 판정은 그대로다(AC-M2-16은 Q1, Q2, Q5, AC-M2-19는 첫 판).
- 시연 대화(4.1절), "잔액"의 정의, 금액이 그대로라 사람에게 올리지 않았다(`docs/02-decision-policy.md`). 기획자의 판단은 PR에 남겼다.
- `docs/prd/prd-m3.md` 5.3절의 묶음(R1~R5)은 Q8-2를 쓰지 않고 R1(M1의 첫 질문)은 그대로다. AC-M3-22의 AC-11은 첫 판이라 맞는다.

### M1의 수용 기준이 막히지 않는 까닭

첫 판에서 AC-05("초과": 초과 집행액, 집행, 편성), AC-11의 후속 질문("남았": 가용 잔액, 편성, 집행, 약정), AC-14("잔액": 같다)의 물은 지표는 모두 `get_budget_status`의 `tool_outputs`(편성, 집행, 약정, 가용 잔액, 초과 집행액)에 든다. 표는 ADR-T079-01에 있다.

### T-080이 가짜 모델로 볼 경우

`expense-agent`와 진짜 패키지(`finance-budget`)에서다. "바꾼 판"은 `terms.balance.metric`을 `execution_balance`로 바꾼 것이다.

막히는 것(`not_provided`, 게이트웨이의 감사 기록 0건, MCP 서버가 받은 호출 0건, `tool.started`와 `tool.completed`의 짝과 스팬은 남음)

1. 바꾼 판, Q5에 `get_budget_status`. 이어서 대본이 `query_budget_metric`("잔액")을 부르면 2,100,000과 집행 잔액이 온다.
2. 바꾼 판, Q8에 이은 Q8-2에 `get_budget_status`. 이어지는 조회의 값은 3,900,000, 지표는 집행 잔액이다.
3. 첫 판, "영업1팀 2026년 4분기 국내출장비 집행률은?"에 `get_budget_status`.
4. 첫 판, "집행률은?"이 앞에 있는 세션의 "예산 현황 알려 줘"에 `get_budget_status`(받아들이는 것).
5. 첫 판, 한 메시지에 "초과"와 "집행률"을 함께 물은 때의 `get_budget_status`.
6. 바꾼 판, "부족한 팀이 있어?"("부족"은 "잔액"에 기댄다)에 `get_budget_status`.

막히면 안 되는 것

7. 첫 판의 Q8(도구 셋)과 Q8-2의 `get_budget_status`. 바꾼 판의 Q8 첫 질문의 도구 셋.
8. 첫 판, "영업9팀 2026년 4분기 국내출장비 잔액이 얼마야?"의 `get_budget_status`(`found: false`가 온다).
9. 지표의 말이 한 번도 없는 세션의 "영업1팀 2026년 4분기 국내출장비 예산 현황 알려 줘".
10. 두 판 모두, `list_expenses`와 `check_expense_policy`는 물은 지표가 무엇이든 보낸다.
11. `context`가 없는 에이전트(`expense-baseline`)의 `get_budget_status`는 바꾼 판에서도 보낸다.
12. `context`는 있고 도구 목록에 `query_budget_metric`이 없는 임시 에이전트의 `get_budget_status`는 바꾼 판의 "얼마나 남았어?"에도 보낸다.
13. 6번 규칙은 그대로다. `query_budget_metric`의 호출에는 8번을 걸지 않는다.

그 밖에: 도구 목록에 없는 도구는 `not_available`이 먼저다. 물은 지표를 셈하다 예외가 나면 보내지 않고 `call_failed`다. 하네스의 코드에 도구의 이름을 적지 않는다.

### T-080이 고치게 되는 것

- `evals/e2e/context/test_answer_values.py`의 마지막 단언은 바꾼 판에서도 Q8-2가 M1의 도구로 가는 것을 전제한다. 바꾼 판에서는 Q8 첫 질문의 도구 셋만 앞과 견주고 Q8-2는 조회의 값과 지표를 본다. M2의 종단 시험을 고치는 것이므로 T-080의 "결과"에 까닭을 적는다.
- 가짜 모델의 기본 대본(`evals/src/aiagenthub_evals/scenarios.py`)의 Q8-2는 판에 따라 달라져야 한다.
- `docs/prd/m2-demo.md` 62줄은 첫 판의 표라 그대로 맞다. 뜻을 바꾼 뒤의 절에서 Q8을 다시 묻게 하면 그때 적는다.
- T-080의 `owns`에 없는 경로는 필요하지 않다.

### PR 90의 제안에서 반영한 것

- `contracts/gateway/README.md`: 끝난 일을 예정처럼 적은 줄(T-046, T-048)과, 종단 시험이 고정 문구를 단언한다고 읽히던 줄.
- `docs/architecture/m2.md` 8절과 `contracts/harness/README.md`: 물은 지표를 셈하는 도구 호출이 `metric_arguments`(T-080부터는 `tool_outputs`도)의 도구뿐이라는 것, PR 77 재검토의 0.97초.
- 반영하지 않은 것: `contracts/db/README.md` 30줄, `contracts/tools/README.md` 18줄. `owns` 밖이다.

### T-083을 T-080의 병합 전에 시작해도 되는가

된다. T-083이 T-080을 기다리게 한 까닭은 경로였다(T-080이 `contracts/pending/`의 것을 `contracts/context/`로 옮길 수 있어서). 이 설계는 `contracts/pending/`에 아무것도 두지 않아 T-080은 `contracts/`를 고치지 않는다. T-083에 필요한 것은 규칙이고, 이 PR이 병합되면 `main`에 있다. 구현의 결과는 필요하지 않다. 긴 세션의 계산이 `tool_outputs`의 도구 호출에도 돈다는 것은 계약에 적었다. 조정자가 이 판단을 받아들여, 이 PR에서 T-083의 `depends_on`에서 T-080을 빼고 T-080의 `owns`에서 `contracts/context/`와 `contracts/pending/`을 뺐다. 두 작업 파일의 그 줄들이 이 작업의 `owns` 밖에서 고친 것이다.

### 가정한 것과 확인하지 못한 것

- 실제 모델은 부르지 않았다. 고정 문구를 모델이 따르는지, 막힌 뒤의 조회가 앞 대화의 범위를 잇는지는 보지 못했다(ADR의 "남는 틈" (라), (마)).
- 고정 문구의 글자는 T-080이 정한다. 계약은 담을 내용 셋만 정했다.

### 새로 생긴 일

- `docs/backlog/inbox/T-079-regression-set-misses-changed-version.md`: M3의 작은 회귀 묶음이 모두 첫 판이라 새 문구를 재지 못한다.
