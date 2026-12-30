---
id: T-080
title: 뜻을 바꾼 말을 M1의 도구가 옛 뜻으로 답하는 길을 하네스에서 막는다
role: backend-dev
status: todo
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

(끝낼 때 채운다)
