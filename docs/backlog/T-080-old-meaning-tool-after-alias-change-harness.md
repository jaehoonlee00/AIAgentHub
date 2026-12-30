---
id: T-080
title: 뜻을 바꾼 말을 M1의 도구가 옛 뜻으로 답하는 길을 하네스에서 막는다
role: backend-dev
status: done
phase: 6
milestone: M2
depends_on: [T-079]
owns: [services/harness/, libs/context/, evals/e2e/context/, evals/tests/, evals/src/, evals/demo/, docs/prd/m2-demo.md]
---

## 목표

T-079가 정한 규칙(ADR-T079-01, `contracts/harness/`)을 구현한다. 질문의 말이 가리키는 지표를 주지 않는 도구로 그 질문에 답하는 길을 코드로 막는다.

## 산출물

- `services/harness/`(필요하면 `libs/context/`)의 구현과 단위 시험.
- `contracts/`는 건드리지 않는다. T-079는 `contracts/pending/`에 아무것도 두지 않았고 `bindings.json`과 스키마도 그대로다. 그래서 `owns`에서 `contracts/context/`와 `contracts/pending/`을 뺐고, T-083(`contracts/`)과 함께 돌 수 있다. 계약을 고쳐야 하는 것이 나오면 멈추고 `docs/backlog/inbox/`에 적는다.
- 가짜 모델의 기본 대본(`evals/src/`)이나 시연 도구와 절차(`evals/demo/`, `docs/prd/m2-demo.md`)가 새 규칙과 어긋나면 맞춘다. 정답 값은 바꾸지 않는다.
- 종단 시험: 바꾼 판에서 가짜 모델이 Q5에 `get_budget_status`를 부르게 하고, T-079가 정한 대로 되는지(보내지 않음, 고정 문구, 이어지는 시맨틱 조회의 값) 본다. T-079의 "막히면 안 되는 것"도 본다.
- 함께 볼 것: 하네스의 `asks_for`와 `_user_messages`가 도구 호출의 `try` 밖에 있다(PR 77의 `security-reviewer`). 이 자리를 고치게 되면 예외가 날 때 보내지 않고 고정 문구로 끝나게 감싼다. 고치지 않으면 "결과"에 적는다.

## 완료 기준

- 고치기 전의 코드에서 새 종단 시험이 실패하고 고친 뒤 통과한다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. M1과 M2의 종단 시험을 고치지 않았다. 고쳐야 하면 까닭을 "결과"에 적는다.
- **실제 모델은 부르지 않는다.** 모델에 가는 글(시스템 메시지, 도구 설명, 조회 조건의 글)이 달라지는지 `evals/tests/test_scope_texts.py`로 본다. 달라지면 "결과"에 달라진 대화를 적는다. 실제 모델로 다시 잴지는 M3의 평가 범위(T-081)가 정한 작은 회귀 묶음으로 본다.
- `code-reviewer`와, 도구 경계에 닿으므로 `security-reviewer` 검토를 받았다.

## 결과

### 한 일

- 하네스가 물은 지표를 주지 않는 도구의 호출을 게이트웨이로 보내지 않는다(계약의 "컨텍스트 패키지" 8번, ADR-T079-01). `error_kind`는 `not_provided`이고 로그는 `tool.not_provided`(`info`) 한 줄이다. 순서는 `not_available`, 6번(`not_asked`), 8번이다.
- 도구마다 주는 지표는 `libs/context`의 새 함수 `tool_outputs()`가 `bindings.json`에서 읽는다. 값은 물은 지표와 같은 꼴(`metric.<키>`)이다. 하네스의 코드에 도구의 이름은 없다.
- 고정 문구(`services/harness/src/aiagenthub_harness/context.py`의 `NOT_PROVIDED`): "이 도구는 사용자가 물은 지표를 주지 않아서 부르지 않았다. 지표의 이름을 받는 조회 도구에 사용자가 쓴 말 그대로 넘겨 조회한다. 이 도구가 주는 다른 지표의 값으로 대신 답하지 않는다." 계약이 정한 내용 셋을 담았고 도구와 지표의 이름은 없다.
- **함께 볼 것을 고쳤다.** `_user_messages`와 물은 지표의 계산(`asks_for`, 새 `provides`)을 `try` 안으로 옮겼다. 예외가 나면 보내지 않고 `call_failed`의 고정 문구로 끝나며, 로그는 지금의 `tool.failed`(`error_type`만)다. 6번에도 같이 걸린다.
- `contracts/`는 고치지 않았다. 지침(`AGENTS.md`)과 도구 설명도 고치지 않았다.

### 가짜 모델로 본 경우 (T-079의 "결과"의 번호)

| 경우 | 종단 시험(`evals/e2e/context/test_not_provided_metric.py`) | 하네스의 시험(`services/harness/tests/`) |
|---|---|---|
| 1. 바꾼 판 Q5, 이어지는 조회 2,100,000과 집행 잔액 | 본다(감사 기록, MCP 서버, 스팬까지) | 본다 |
| 2. 바꾼 판 Q8에 이은 Q8-2, 조회 3,900,000과 집행 잔액 | 본다 | 본다 |
| 3. 첫 판 "집행률은?" | 본다 | 본다 |
| 4. "집행률은?" 뒤의 "예산 현황 알려 줘" | 본다 | 본다 |
| 5. "초과액과 집행률은?" | 본다 | 본다 |
| 6. 바꾼 판 "부족한 팀이 있어?" | 본다 | 본다 |
| 7. 첫 판 Q8과 Q8-2, 바꾼 판 Q8 첫 질문 | 본다 | 본다 |
| 8. 첫 판 영업9팀의 "잔액"(`found: false`) | 본다 | 본다(가짜 서버라 값은 보지 않는다) |
| 9. 지표의 말이 없는 세션 | 본다(바꾼 판) | 본다 |
| 10. `list_expenses`, `check_expense_policy` | 본다(두 판) | 본다 |
| 11. `context`가 없는 에이전트(`expense-baseline`) | 본다 | 본다 |
| 12. `context`는 있고 조회 도구가 목록에 없는 에이전트 | 보지 않는다 | 본다 |
| 13. 6번 규칙 그대로, 조회 도구에는 8번을 걸지 않음 | 본다 | 본다 |
| 셈하다 난 예외는 `call_failed` | 보지 않는다 | 본다(6번과 8번, 메시지 모으기와 지표 셈하기) |

12번은 종단 구성에 그런 에이전트를 띄우려면 도구 경계의 허용 목록까지 고쳐야 해서 하네스의 시험으로만 보았다.

### 완료 기준

- **고치기 전의 코드에서 새 종단 시험이 실패한다.** 하네스와 라이브러리의 소스만 `main`의 것으로 되돌려 새 시험 파일을 돌리자 16개 가운데 막혀야 하는 7개가 실패하고 막히면 안 되는 9개는 통과했다. 고친 뒤에는 16개 모두 통과한다.
- `make check` 통과. `make e2e` 통과(97개). `make check-integration` 통과(302개).
- **M2의 종단 시험 하나를 고쳤다.** `evals/e2e/context/test_answer_values.py`의 마지막 단언이다. 바꾼 판에서도 Q8-2가 M1의 도구로 가용 잔액을 받는 것을 전제했는데, T-079가 PRD 4.7절의 바꾼 판 Q8-2 정답을 "시맨틱 조회로 집행 잔액 3,900,000원"으로 바꿨고 새 규칙이 그 M1 도구 호출을 막는다. 그래서 바꾼 판에서는 Q8 첫 질문의 도구 셋만 앞과 견주고, Q8-2는 조회의 값(3,900,000)과 지표(집행 잔액)를 본다. 첫 판의 단언과 표의 값은 그대로다. M1의 종단 시험은 고치지 않았다.
- 가짜 모델의 대본: 첫 판의 대본(`TURNS`, 기본 대본)은 그대로 두고 바꾼 판의 Q8-2만 `CHANGED_TURNS`에 더했다(`conversation(..., changed=True)`). 정답 값은 바꾸지 않았다.
- 시연: `evals/demo/ask.py`에 `--changed`를 더했고 `docs/prd/m2-demo.md` 4절에 바꾼 뒤의 Q8, Q8-2와 실제 모델에서 막힌 호출이 어떻게 보이는지를 적었다. 2절의 표(첫 판)는 그대로다.
- **실제 모델은 부르지 않았다.**
- **모델에 가는 글.** `evals/tests/test_scope_texts.py`는 고치지 않았고 통과한다. 시스템 메시지(지침, 용어 정의, 조회 조건)와 도구 설명은 어느 대화에서도 달라지지 않는다. 새로 가는 글은 막힌 호출의 도구 결과로 가는 고정 문구 하나다. 이 문구가 가는 대화는 모델이 물은 지표를 주지 않는 도구를 부른 때뿐이다. T-068과 T-054가 잰 대화 가운데서는 바꾼 판에서 "얼마나 남았어?", "잔액", "부족"에 `get_budget_status`를 부른 것(AC-M2-16의 Q5에서 23번에 1번)과, 첫 판에서 "집행률" 질문에 그 도구를 부른 것이 있었다면 그것이다. 첫 판의 M1 기준(AC-05, 11, 14)의 대화에는 가지 않는다.

### 가정한 것과 확인하지 못한 것

- 고정 문구를 실제 모델이 따르는지, 막힌 뒤의 조회가 앞 대화의 범위를 잇는지는 재지 않았다(ADR-T079-01의 "남는 틈" (라), (마)). 가짜 모델은 대본대로 부른다.
- `metric_arguments`와 `tool_outputs`에 함께 든 도구가 지금은 없다. 그런 도구가 생기면 6번이 먼저 걸리게 짰지만 그 순서를 실제 도구로 보는 시험은 없다. 함께 든 도구가 없다는 것은 시험이 지킨다(`test_provided_metrics_come_from_the_bindings`).
- 8번의 계산은 `tool_outputs`의 도구 호출마다 그 세션의 사용자 메시지 전부를 다시 읽는다. 긴 세션의 한계(계약의 "알려진 한계")는 그대로다.

### 새로 생긴 일

없다. 실제 모델로 새 문구를 재는 일은 T-079가 남긴 `docs/backlog/inbox/T-079-regression-set-misses-changed-version.md`에 이미 있다.
