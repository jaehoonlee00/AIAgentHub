---
id: T-088
title: 하네스의 쓰기 도구 규칙과 고정 문구, 진입 API의 submitted_requests
role: backend-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-085]
owns: [services/harness/, services/api/, contracts/harness/README.md, evals/e2e/conftest.py, evals/e2e/base/, evals/e2e/contract/, evals/e2e/context/, evals/e2e/failure_boundary/, evals/e2e/main_path/, evals/e2e/smoke/, evals/src/, evals/tests/]
---

## 목표

하네스가 쓰기 도구를 부를 때의 규칙(`contracts/harness/README.md`의 "쓰기 도구를 부를 때")과 경계가 거부한 호출의 고정 문구를 구현하고, 진입 API의 세션 조회에 접수된 신청의 번호를 싣는다. `docs/architecture/m3.md` 9절의 차례 1이다. 원장 MCP 서버나 게이트웨이의 M3 작업을 기다리지 않는다. 가짜 모델과 가짜 MCP 서버로 시험한다.

## 산출물

- 하네스: `X-Tool-Step-Id`(재개에서 같고 새 호출에서 다르다), 응답 하나의 도구 호출 수 10(`AGENT_MAX_TOOL_CALLS_PER_RESPONSE`)과 쓰기 호출 하나, 상태 도구의 결과를 모델에게 준 실행에서 쓰기 호출을 보내지 않기(`AGENT_HUMAN_TEXT_TOOLS`), 경계가 거부한 글을 고정 문구로 바꾸기, 쓰기 호출이 끊겼을 때의 문구. 이벤트의 새 `error_kind` 셋.
- 진입 API: 세션 조회의 `submitted_requests`(`contracts/api/openapi.yaml`).
- 검토에서 넘어온 것.
  - `AGENT_HUMAN_TEXT_TOOLS`에 없는 이름만 넣으면 규칙이 조용히 꺼진다. **여기서는 시작 실패로 막지 않는다.** 기본값의 이름(`get_transfer_requests`)은 T-091 전에는 도구 계약에 없고 T-096 전에는 시연 에이전트의 도구 목록에 없으며, 하네스는 정의를 요청마다 읽는다. 계약이 정한 시작 실패는 빈 값뿐이다(`contracts/common.md`). 이름을 견주는 검사는 T-096이 `make check`에 둔다.
  - 상태 도구의 호출이 하네스에서 막혀 오류 결과만 대화에 남은 때에도 쓰기를 막는지 시험으로 고정한다(막는 쪽이다).
  - `submitted_requests`는 신청 번호로 한 번만 싣는다. 재개가 같은 단계를 다시 보내면 같은 번호의 `tool.completed`가 둘일 수 있다.
- PR 95(T-080)의 검토에서 넘어온 것 셋.
  - 사용자 메시지를 하나도 읽지 못하면 6번 규칙은 막고 8번 규칙은 보낸다. "메시지가 없는 세션"과 "읽지 못한 것"을 가르지 않는다. `contracts/harness/README.md`의 알려진 한계에 적는다.
  - 8번 규칙은 "갈 곳이 있는가"를 에이전트의 도구 목록으로만 본다. 정책이 사용자에 따라 조회 도구를 거부하게 되면 막힌 뒤 답하지 못한다. M3의 정책은 전용 신청에만 걸리고 조회는 누구나 하므로(`docs/prd/prd-m3.md` 6절) M3에서는 나지 않는다. 같은 곳에 한계로 적는다.
  - `services/harness/tests/test_context_units.py`의 `test_the_tool_input_is_not_looked_at`의 이름을 실제로 보는 것에 맞춘다.

## 완료 기준

- 하네스의 시험(가짜 모델, 헤더를 적는 가짜 MCP 서버): 전용 신청이 둘 든 응답은 하나도 보내지 않고 모델이 "한 번에 하나"를 받는다. 도구 호출 150개가 든 응답은 0개가 닿고 실행이 끝난다(AC-M3-11). 재개한 같은 단계의 호출에 같은 `X-Tool-Step-Id`가 온다(AC-M3-10). `policy_denied`, `policy_unchecked`, `contract_violation`, `contract_unchecked`, `control_denied`의 글이 각각 정해진 문구로 모델에게 간다(AC-M3-04, 21). 낱말이 글의 어디에 있어도 찾는다.
- 경계가 거부한 글이 하네스에 실제로 어떤 꼴로 오는지(앞에 붙는 글)를 진짜 게이트웨이를 붙인 `integration` 시험으로 한 번 본다. T-083이 확인하지 못한 것이다.
- `tool.completed`의 `result`가 도구의 결과를 JSON 그대로 담는지 확인한다. 아니면 `submitted_requests`를 읽는 방법을 `architect`와 다시 정하고 멈춘다.
- 이 변경으로 깨지는 M1, M2의 종단 시험(M2에서는 `contract_violation …`의 글이 모델에게 그대로 갔다)을 뜻을 지켜 고치고 무엇을 왜 고쳤는지 PR에 적는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(`contracts/harness/README.md`), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable.
- 채우는 수용 기준: AC-M3-01(`submitted_requests`), 04, 10, 11, 21.
- **고정 문구는 모델에 가는 글이다.** 다만 이 PR 뒤에도 시연 에이전트에는 쓰기 도구가 없어 이 문구가 나오는 길이 조회의 계약 거부뿐이다. 작은 회귀 묶음(`docs/prd/prd-m3.md` 5.3절)은 T-096이 지침과 함께 돌린다. 여기서는 실제 모델을 부르지 않는다.
- 응답 하나의 호출 수 10이 실제 모델에게 좁은지는 T-090과 T-103이 평가 기록에서 센다.
- `services/harness/`와 `services/api/`는 한 프로세스다(ADR-T004-01). 그래서 한 작업이다.

## 결과

(끝낼 때 채운다)
