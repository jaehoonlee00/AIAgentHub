---
id: T-079
title: 뜻을 바꾼 말을 M1의 도구가 옛 뜻으로 답하는 길을 코드로 막는 설계
role: architect
status: todo
phase: 6
milestone: M2
depends_on: [T-078]
owns: [docs/decisions/ADR-T079-01-tool-output-matches-asked-metric.md, contracts/harness/, contracts/context/README.md, contracts/pending/, contracts/telemetry/README.md, contracts/gateway/README.md, docs/architecture/m2.md]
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

(끝낼 때 채운다)
