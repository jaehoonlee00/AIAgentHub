---
id: T-007
title: 지출 문의 에이전트의 정의
role: product-planner
status: todo
phase: 4
milestone: M1
depends_on: [T-005]
owns: [packages/agent-defs/]
---

## 목표

M1 시연에 쓸 `expense-agent`의 정의를 만든다. 판단 규칙, 용어, 답 형식만 적고 계산과 권한은 도구와 게이트웨이에 맡긴다.

## 산출물

- `packages/agent-defs/expense-agent/agent.yaml`. 도구는 조회 도구 셋이다.
- `packages/agent-defs/expense-agent/AGENTS.md`. 적어도 아래를 담는다.
  - 금액은 도구 결과에 있는 값만 쓰고 스스로 계산하지 않는다.
  - 자료를 찾지 못하면 그렇게 답하고 금액을 제시하지 않는다.
  - 후속 질문에서 빠진 조건은 앞 대화에서 이어받는다.
  - 도구를 쓸 수 없었으면 그 사실을 답한다.
  - 답에 편성, 집행, 약정, 가용 잔액을 구분해 적고, 규정에 어긋난 지출은 건별로 한도와 초과액을 적는다.

## 완료 기준

- `agent.yaml`이 `contracts/agent-def/agent.schema.json`에 맞고, 도구 이름이 `contracts/tools/expense-ledger.json`에 있다. T-006의 검사가 아직 없으면 `uv run --with jsonschema --with pyyaml`로 확인한다.
- 지침에 `docs/prd/prd-v0.md` 4절의 금액, 부서, 출장 번호가 들어 있지 않다. 정답을 지침에 적으면 AC-05가 의미를 잃는다.
- `make check`가 통과한다.

## 참고

- 채우는 수용 기준: AC-02, AC-05, AC-11, AC-14. 실제 모델로 답이 맞는지는 T-022에서 본다.
- 시험용 에이전트 `expense-tester`는 여기에 두지 않는다. T-015가 `evals/`에 만든다.

## 결과

(끝낼 때 채운다)
