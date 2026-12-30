---
id: T-088
title: 하네스의 쓰기 도구 규칙과 고정 문구, 진입 API의 submitted_requests
role: backend-dev
status: done
phase: 4
milestone: M3
depends_on: [T-085]
owns: [services/harness/, services/api/, contracts/harness/README.md, evals/e2e/conftest.py, evals/e2e/base/, evals/e2e/contract/, evals/e2e/context/, evals/e2e/failure_boundary/, evals/e2e/main_path/, evals/e2e/smoke/, evals/src/, evals/tests/, contracts/api/openapi.yaml, docs/architecture/m3.md, docs/backlog/T-095-compose-approvals-and-writer.md, contracts/gateway/README.md]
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

**한 일**

- 하네스(`services/harness/`). 규칙과 문구는 `writes.py`에, 차례는 `middleware.py`의 `_refused`에 있다.
  - 모든 도구 호출에 `X-Tool-Step-Id`를 보낸다. `langgraph_checkpoint_ns`의 `tools:<id>`에서 읽고, 얻지 못했거나 UUID가 아니면 보내지 않는다.
  - 응답 하나의 도구 호출이 `AGENT_MAX_TOOL_CALLS_PER_RESPONSE`(기본 10, 1~50)를 넘으면 하나도 보내지 않는다(`too_many_calls`). 쓰기 호출이 둘 이상이면 쓰기 호출을 모두 보내지 않는다(`one_write_per_response`).
  - `AGENT_HUMAN_TEXT_TOOLS`(기본 `get_transfer_requests`)의 도구를 사용자의 마지막 메시지 뒤에 불렀으면 쓰기 호출을 보내지 않는다(`write_after_human_text`). 빈 값은 시작 실패다. 없는 이름은 막지 않는다(작업 파일대로).
  - 경계가 거부한 글을 고정 문구로 바꾼다(`boundary_denied`). 쓰기 호출이 결과 없이 끝나면 "반영됐는지 알 수 없다"는 문구를 준다.
- 진입 API(`services/api/`). 세션 조회에 `submitted_requests`를 싣는다. 신청 번호로 한 번만, 접수한 순서로 싣는다. 접수된 신청이 없으면 빈 목록이다.
- `contracts/harness/README.md`. 확인한 것(아래)과 넘어온 한계 둘을 적었다. 규칙의 뜻은 바꾸지 않았다.
- `test_the_tool_input_is_not_looked_at`의 이름을 `test_always_is_not_asked_and_an_asked_metric_must_be_provided`로 고쳤다.

**확인한 것**

- **경계가 거부한 글이 하네스에 오는 꼴**(agentgateway 1.8.1, `services/harness/tests/test_gateway.py`). 검사 서비스가 답한 거부는 `isError`로, 앞에 붙는 글 없이 `reason` 그대로 온다. `mcp: mcpGuardrails rejected: `는 감사 기록에만 붙는다. `guardrail check failed`는 `isError`가 아니라 JSON-RPC 오류(`-32603`)로 온다. M2까지는 이것이 `call_failed`였고 이제 `boundary_denied`다. 하네스는 두 자리에서 낱말을 찾는다.
- **`tool.completed`의 `result`는 도구의 결과를 JSON 그대로 담는다.** 가짜 MCP 서버가 돌려준 JSON 글이 이벤트에 그대로 있고(`test_one_write_with_queries_is_sent`), 진짜 원장을 거친 `query_budget_metric`의 결과도 M2부터 하네스가 JSON으로 읽고 있다. 진짜 접수 도구의 결과는 T-091 뒤에 종단 시험(T-098)이 본다.
- 재개한 같은 단계의 호출에 같은 `X-Tool-Step-Id`가 온다. 프로세스를 죽였다 살려 보았다(`test_resumed_step_sends_the_same_step_id`). 같은 세션의 새 질문은 다른 값이다.

**깨져서 고친 M1, M2의 종단 시험** (둘. 뜻은 그대로다)

- `evals/e2e/base/test_m2_tools.py::test_question_while_the_check_is_down`, `evals/e2e/contract/test_contract_check_edges.py::test_question_goes_on_while_the_check_is_down`. 검사 서비스가 내려간 동안 하네스를 거친 조회의 `error_kind`가 `call_failed`에서 `boundary_denied`로 바뀌었다. 기대값을 고치고, 모델에게 간 글이 "지금은 확인할 수 없어 접수되지 않았다"이고 `guardrail`이 없다는 단언을 더했다. 실행이 끝까지 가고 호출이 원장에 닿지 않는다는 단언은 그대로다.
- `contract_violation …`의 글이 모델에게 그대로 가는 것을 보는 종단 시험은 없었다. 그 시험들은 게이트웨이를 직접 부른다.

**검증**

- `make check` 통과.
- `make check-integration` 통과. 하네스의 새 시험은 `test_writes.py`(43개), `test_gateway.py`(거부 6개), API는 `test_session_lists_the_requests_it_submitted`다.
- `make e2e`는 97개 가운데 위의 둘만 실패했고, 고친 뒤 그 둘을 다시 돌려 통과했다.
- 실제 모델은 부르지 않았다.

**가정한 것과 확인하지 못한 것**

- 쓰기 호출의 "결과 없이 끝남"은 보내기를 시작한 뒤의 실패 모두로 보았다(연결 실패, HTTP 오류 포함). 닿지 않은 것이 분명한 경우를 따로 가리지 않는다. 보내기 전에 끝난 것(토큰, 단계 id)은 조회와 같은 문구다.
- 사람이 쓴 글의 규칙은 그 이름의 도구 **호출**이 사용자의 마지막 메시지 뒤에 있으면 막는다. 하네스가 막은 호출과 도구 목록에 없는 이름의 호출도 든다(막는 쪽).
- MCP 서버가 스스로 낸 `isError`의 글에 표의 낱말이 있으면 그것도 고정 문구로 바뀐다. 하네스가 둘을 가릴 수 없다. 계약의 한계에 적었다.
- 고정 문구가 실제 모델에게 어떻게 읽히는지는 보지 않았다(T-096의 작은 회귀 묶음).
- `submitted_requests`는 세션을 조회할 때마다 그 세션의 성공한 도구 결과를 모두 읽어 JSON으로 푼다. 긴 세션에서 느려질 수 있다. 재지 않았다.

**경로 밖에서 고친 것** (앞의 셋은 조정자가 이 PR에서 고치라고 했고 넷째는 `architect`의 검토가 요구했다. 그래서 `owns`에 네 파일을 더했다. 모두 글 한두 줄이고 뜻을 바꾸지 않는다)

- `docs/backlog/T-095-compose-approvals-and-writer.md`의 "참고": `AGENT_HUMAN_TEXT_TOOLS`를 빈 글로 넘기면 하네스가 뜨지 않는다는 줄.
- `docs/architecture/m3.md` 10절의 "확인하지 못한 것" 가운데 이 작업이 확인한 둘.
- `contracts/api/openapi.yaml`의 `submitted_requests` 설명: "구현되기 전에는 이 항목이 없다"를 구현에 맞게(번호마다 한 번, 없으면 빈 목록).
- `contracts/gateway/README.md`의 두 줄: 하네스를 거친 호출에서 모델이 거부의 글을 그대로 받는다는 것과, 검사 서비스가 내려간 때 `call_failed`라는 것을 "M2까지"로 고치고 M3의 동작을 적었다.

**검토에서 고친 것** (첫 검토는 커밋 `5ece20e`)

- `architect`: 위의 `contracts/gateway/README.md` 두 줄(막는 지적).
- `security-reviewer`의 제안: JSON-RPC 오류의 글에서는 `guardrail check failed`만 찾는다. 다른 JSON-RPC 오류에 표의 낱말이 있어도 쓰기 호출에는 "알 수 없다"를 준다. 꼴이 틀린 이벤트가 세션 조회를 깨뜨리지 않게 했다. 설정의 주석을 사실에 맞췄다.
- `code-reviewer`의 제안: M1의 시험 글에 잘못 끼어든 가져오기 한 줄을 뺐다.
- 반영하지 않고 넘기는 것: 접수 도구와 상태 도구의 작업(T-091)은 오류 글에 입력을 그대로 싣지 않고, 상태 도구의 결과 맨 위에 `request_id`와 `status`를 두지 않는다(두면 `submitted_requests`에 실린다). `localRateLimit`에 걸린 전용 신청의 글(`rate limit exceeded …`)은 표에 없어 그대로 모델에게 간다. 게이트웨이의 설정을 옮기는 작업이 실제 꼴을 보고 표에 넣을지 `architect`가 정한다. 조회 도구가 경계에서 거부될 때도 "접수되지 않았다"가 간다. 실제 모델이 어떻게 읽는지는 T-096의 작은 회귀 묶음이 본다.
