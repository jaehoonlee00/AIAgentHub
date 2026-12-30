---
id: T-075
title: 조회 조건의 글이 풀리는 말만 적고 "작년"을 연도로 셈하게 하기
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-067, T-068, T-074]
owns: [libs/context/, contracts/context/, packages/context/, services/harness/, services/mcp-servers/expense-ledger/, services/gateway/contract-check/, evals/src/, evals/e2e/, evals/tests/, docs/backlog/inbox/]
---

## 목표

ADR-T074-01을 구현한다. T-067이 붙이는 "이 대화의 조회 조건"이 실제 모델에서 새 오답 둘을 만들었다(T-068). "부족한 팀이 있어?"에 답하지 못하고, "작년"을 이어 물으면 올해의 값으로 답한다. 규칙은 `contracts/context/README.md`의 "앞에 말한 해에서 셈하는 말"과 "대화의 조회 조건"에 있다. 원인과 잰 수는 T-074의 "결과"에 있다.

## 산출물

- **지표의 말.** `conversation_scope`의 지표의 말 줄과 "앞 질문의 지표의 말(…)을 잇는다"의 괄호 안이 도구가 지표로 푸는 이름만 적는다. 풀리지 않는 말은 `uses`를 따라가 바꿔 적는다.
- **`relative_years`.** `contracts/context/package.schema.json`과 라이브러리의 사본, 검사의 규칙 9, `Package`에서 읽는 길. 정의가 아니다. `SECTIONS`, id, 해시, 고르기, 용어 정의, "이름 풀기"에 넣지 않는다.
- **연도의 셈과 까닭의 줄.** 문장은 계약에 적힌 것을 글자 그대로 쓴다.
- **패키지.** `packages/context/finance-budget/package.yaml`에 재작년(-2), 작년(-1, 별칭 "지난해"), 올해(0), 내년(1)을 더한다. 시험과 평가가 쓰는 패키지의 사본과 고정값(판의 해시 등)을 맞춘다.
- `contracts/context/README.md`의 "T-075가 이 줄을 지운다"는 줄을 지운다. 계약의 예시에 적힌 판이 옛 것이 되는 것은 그대로 둔다(계약의 "정의의 id와 해시").
- T-068의 제안 둘(`docs/backlog/inbox/T-068-shortage-word-is-not-a-metric.md`, `T-068-last-year-answered-with-this-year.md`)을 지운다. 이 작업이 그것이다.

## 완료 기준

- 아래가 단위 시험에 있다.
  - "영업본부 2026년 하반기 출장비 얼마나 남았어?" 다음의 "팀별로는? 부족한 팀이 있어?"에 `- 지표의 말: 잔액 (이번 질문)`이 적힌다. "잔액"이 집행 잔액을 가리키는 판에서도 "잔액"이다. 지표가 없는 말이 지표의 말로 적히지 않는다.
  - `libs/context/tests/test_scope.py`의 `test_each_axis_takes_the_latest_message_that_names_it`("부족해?"에 "부족"을 기대한다)를 새 규칙으로 고친다.
  - "부족해?" 다음의 "영업2팀은?"에 "앞 질문의 지표의 말(잔액)"이 적힌다.
  - "영업1팀 2026년 4분기 국내출장비 …" 다음의 "작년은 얼마나 남았어?"에 `- 연도: 2025 (이번 질문)`과 까닭의 줄이, 그다음의 "영업2팀은?"에 `- 연도: 2025 (앞 질문)`과 같은 까닭의 줄이 적힌다. 그다음에 "2026년은?"을 물으면 까닭의 줄이 사라진다.
  - "작년은?"을 두 번 물어도 2025다. "재작년은?"은 2024이고 2025가 함께 적히지 않는다. "올해는?"은 2026이고 까닭의 줄이 없다. 연도를 말한 적이 없는 대화의 "작년은?"은 연도의 줄을 만들지 않는다. "2024년이랑 작년"은 2024와 2023이고 까닭의 줄이 없다. "2026년 …" 다음의 "작년이랑 올해는?"도 2025와 2026이고 까닭의 줄이 없다.
  - "영업1팀 2026년 4분기 국내출장비 잔액은?" 다음의 "영업1팀 국내출장비 작년 4분기 잔액은?"에는 글이 붙지 않는다(빈 글). 뜻한 것이다(ADR-T074-01의 "받아들이는 것").
  - 지표가 없는 말 둘이 `uses`로 서로를 가리키는 패키지에서도 글이 나온다(끝없이 돌지 않는다). `uses`를 깊이 먼저 따라간 순서로 적힌다.
  - `relative_years`의 이름이 정의의 이름이나 축의 값과 겹치는 패키지, `offset`이 없거나 범위 밖인 패키지가 검사에서 떨어진다. `relative_years`가 없는 패키지는 앞과 똑같이 읽힌다.
  - `context.always`에 `relative_years`의 키를 적은 에이전트 정의가 `agent_definition_invalid`다.
- **이 변경으로 글이 달라지는 대화가 무엇인지 시험으로 보인다.** T-068이 잰 대화(`evals/real_model/criteria.py`의 `CRITERIA`와 `MEASURES`의 세션)마다 질문을 차례로 넣어 조회 조건의 글을 만들고, 이 변경 앞의 글과 달라지는 것이 Q2의 줄과 `range-year`, `range-year-team`의 줄뿐임을 단언한다. 앞의 글은 시험에 글자로 적어 둔다. T-076이 다시 잴 범위의 근거다. 이 단언이 깨지면(다른 대화의 글도 달라지면) 고치지 말고 T-076의 범위에 더해야 한다고 "결과"에 적고 조정자에게 알린다.
- 가짜 모델의 종단 시험이 통과한다. 대본(`evals/src/aiagenthub_evals/scenarios.py`)을 고쳐야 하면 고친다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `code-reviewer`와 `architect`(계약과 스키마) 검토를 받았다.

## 참고

- 머리글, 그 밖의 줄, 지침(`AGENTS.md`), 물은 지표(`asked_metrics`)는 고치지 않는다(ADR-T074-01의 3번).
- 실제 모델을 부르지 않는다. 재는 것은 T-076이다.
- `contracts/context/package.schema.json`은 라이브러리의 사본과 글자까지 견주는 시험이 있다(`libs/context/tests/test_copies.py`). 계약만 먼저 고치는 PR을 열지 않고 `docs/03-workflow.md` "계약 먼저"의 예외(사본을 견주는 계약 파일)대로 이 PR에서 함께 고친다. 항목의 꼴은 계약의 글이 이미 정했다.
- 패키지를 고치면 판이 바뀐다. 판이나 정의의 해시를 글자로 적어 둔 시험과 문서가 있는지 찾는다. 정의의 해시는 바뀌지 않는다(정의의 내용을 고치지 않는다).
- 원장과 검사 서비스는 같은 라이브러리로 패키지를 읽는다. 코드를 고칠 일은 없을 것으로 보지만 시험의 패키지 사본이 있으면 맞춘다. `owns`에 둘을 넣은 까닭이다.
- T-074의 시제품(프로젝트 파일 `t-074/prototype.patch`)은 낱말을 코드에 적고 전역 변수를 쓴다. 글이 어떻게 나와야 하는지만 참고한다.

## 결과

(끝낼 때 채운다)
