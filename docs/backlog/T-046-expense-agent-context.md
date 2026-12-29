---
id: T-046
title: expense-agent의 정의를 컨텍스트 패키지에 맞추기
role: product-planner
status: todo
phase: 4
milestone: M2
depends_on: [T-037, T-038, T-043, T-045]
owns: [packages/agent-defs/]
---

## 목표

시연 에이전트가 예산 용어의 뜻을 지침이 아니라 패키지에서 받게 한다. 하네스가 정의를 붙이게 되고(T-043) 허용 규칙에 새 도구가 들어간(T-045) 뒤에 한다. 먼저 하면 계약 검사가 실패하고 M1의 실모델 기준이 흔들린다(`docs/architecture/m2.md` 9절).

## 산출물

- `packages/agent-defs/expense-agent/agent.yaml`: `context`(패키지 `finance-budget`와 `context.always`)와 도구 `query_budget_metric`을 넣는다.
- `AGENTS.md`: "용어" 절에서 예산 용어의 뜻풀이를 뺀다. 뜻풀이의 원본은 패키지 하나다(AC-M2-02).
- T-037이 패키지에서 뺀 답의 규칙 셋을 "판단 규칙"이나 "답 형식"에 넣는다: 뜻이 갈리는 말("잔액", "남은 예산")로 물으면 그 말이 가리키는 지표로 답하고 답에 지표의 이름을 밝힌다. 규정 초과액, 숙박 한도와 초과 여부는 규정 점검 도구의 결과로만 말한다.
- 합계와 비율은 조회 도구의 결과로만 말하고 스스로 계산하지 않는다는 것, 조회가 "정의되지 않음"을 돌려주면 답할 수 없다고 하고 금액을 내지 않는다는 것(AC-M2-17)을 판단 규칙으로 둔다. 조회 절차나 계산을 지침에 적지 않는다.

## 완료 기준

- `AGENTS.md`에 패키지의 지표, 조직, 비목, 기간의 뜻풀이가 남아 있지 않다. 패키지의 `label`과 `aliases`를 `AGENTS.md`에서 찾아 뜻을 푸는 문장이 없는지 본 방법을 "결과"에 적는다.
- `make check`(계약 검사, 게이트웨이의 설정 검사), `make check-integration`, `make e2e`가 통과한다. 깨지는 시험이 `evals/`에 있으면 한두 줄만 자기 PR에서 고치고 PR 설명 맨 위에 적는다. 더 크면 멈추고 조정자에게 알린다(T-047, T-050이 `evals/`를 쥐고 있다).
- 실제 모델로 Q1과 M1의 첫 질문을 한 번씩 돌려 답의 원문을 PR에 붙인다. 판정은 T-054가 한다. 여기서는 정의를 바꾼 뒤 눈에 띄게 어긋난 것이 없는지만 본다. 모델 키는 이미 연결돼 있다(`evals/real_model/README.md`).
- `security-reviewer`(도구 목록의 변경)와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-02, AC-M2-14, AC-M2-16, AC-M2-17.
- 도구가 하나 늘면 `evals/e2e/main_path/test_ac02_definition.py`의 두 줄(도구 목록을 셋과 견주는 곳)이 깨진다. 이 PR에서 고친다. 리뷰어가 코드를 읽어 찾은 것이고 돌려 본 것은 아니다. 하네스의 시험은 T-043이 실제 정의에 기대지 않게 해 두었다. 그래도 깨지면 T-043의 완료 기준이 채워지지 않은 것이므로 조정자에게 알린다.
- 판단 규칙, 용어, 답 형식만 둔다. 절차나 계산을 적고 싶어지면 도구나 코드의 일이다(`.claude/agents/product-planner.md`).

## 결과

(끝낼 때 채운다)
