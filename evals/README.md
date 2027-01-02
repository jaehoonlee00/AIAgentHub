# 평가와 종단 시험

전체를 이어 붙였을 때 `docs/prd/prd-v0.md` 5절의 수용 기준이 채워지는지 확인하는 곳이다. 모듈 하나의 시험은 그 모듈에 있다.

## 수용 기준과 시험 파일

파일은 "작업" 열의 작업이 만든다. 자동 기준은 가짜 모델로 `make e2e`에서 돌고, 실모델 기준은 T-020이 만든 명령을 T-022가 실제 모델로 돌린다.

| 기준 | 확인 | 파일 | 작업 | 주로 쓰는 도구 |
|---|---|---|---|---|
| AC-01 | 자동 | `evals/e2e/main_path/test_ac01_session.py` | T-018 | `ApiClient` |
| AC-02 | 자동 | `evals/e2e/main_path/test_ac02_definition.py` | T-018 | `FakeModel.requests` |
| AC-03 | 자동 | `evals/e2e/main_path/test_ac03_loop.py` | T-018 | `FakeModel`, `count_tool_received` |
| AC-04 | 자동 | `evals/e2e/main_path/test_ac04_model_swap.py` | T-018 | `FakeModel` 둘 |
| AC-05 | 실모델 | `evals/real_model/` | T-020 | `ApiClient` |
| AC-06 | 자동 | `evals/e2e/main_path/test_ac06_identity.py` | T-018 | `FakeModel.script`, `read_audit`, `count_tool_received` |
| AC-07 | 자동 | `evals/e2e/failure_boundary/test_ac07_gateway_down.py` | T-019 | `ApiClient.events`, `FakeOtlp`, `count_tool_received` |
| AC-08 | 자동 | `evals/e2e/failure_boundary/test_ac08_denied_tool.py` | T-019 | `FakeModel.script`, `make_token`, `read_audit`, `expense-tester` |
| AC-09 | 자동 | `evals/e2e/failure_boundary/test_ac09_resume.py` | T-019 | `ApiClient.events`, `read_audit`, `count_tool_received` |
| AC-10 | 자동 | `evals/e2e/main_path/test_ac10_follow_up.py` | T-018 | `FakeModel.requests` |
| AC-11 | 실모델 | `evals/real_model/` | T-020 | `ApiClient` |
| AC-12 | 자동 | `evals/e2e/failure_boundary/test_ac12_trace.py` | T-019 | `FakeOtlp.spans`, `span_problems` |
| AC-13 | 자동 | `evals/e2e/failure_boundary/test_ac13_trace_to_audit.py` | T-019 | `FakeOtlp.spans`, `read_audit` |
| AC-14 | 실모델 | `evals/real_model/` | T-020 | `ApiClient` |
| AC-15 | 자동 | `evals/e2e/failure_boundary/test_ac15_boundary.py` | T-019 | `make_token`, `read_audit`, `count_tool_received` |
| AC-16 | 자동 | `evals/e2e/failure_boundary/test_ac16_secrets.py` | T-019 | `FakeModel.script(error_status=401)`, `FakeOtlp.raw`와 `rejected`, `token_header`, `find_secrets` |

### M2

`docs/prd/prd-m2.md` 5절의 기준이다. 자동 기준의 파일은 기준 하나에 하나이고 이름이 `test_ac_m2_<번호>_<내용>.py`다. 표의 자리에 파일을 두고 작업 파일의 `status`를 `done`으로 바꾸면 된다. 이 표는 고치지 않는다. 끝난 작업의 자리가 비어 있으면 `evals/tests/test_definitions.py`가 실패한다. 그 시험은 파일이 있는지만 본다. AC-M2-14~19의 자리는 M1 때부터 있어 이 시험으로 가려지지 않는다. 기준대로 확인하는지는 리뷰가 본다.

| 기준 | 확인 | 파일 | 작업 | 주로 쓰는 도구 |
|---|---|---|---|---|
| AC-M2-01 | 자동 | `libs/context/tests/test_validate.py` | T-041 | `make check`의 패키지 검사 |
| AC-M2-02 | 자동 | `evals/e2e/context/test_ac_m2_02_*.py` | T-048 | `edit_package`, `injected`, `system_text` |
| AC-M2-03 | 자동 | `evals/e2e/context/test_ac_m2_03_*.py` | T-048 | `injected`, `QUESTIONS` |
| AC-M2-04 | 자동 | `evals/e2e/context/test_ac_m2_04_*.py` | T-048 | `edit_package`, `injected`, `conversation("Q1", "Q3")` |
| AC-M2-05 | 자동 | `evals/e2e/context/test_ac_m2_05_*.py` | T-048 | `query`, `tool_calls` |
| AC-M2-06 | 자동 | `evals/e2e/context/test_ac_m2_06_*.py` | T-048 | `query` |
| AC-M2-07 | 자동 | `evals/e2e/context/test_ac_m2_07_*.py` | T-048 | `edit_package`, `injected` |
| AC-M2-08 | 자동 | `evals/e2e/context/test_ac_m2_08_*.py` | T-048 | `edit_package` |
| AC-M2-09 | 자동 | `evals/e2e/context/test_ac_m2_09_*.py` | T-048 | `query` |
| AC-M2-10 | 자동 | `evals/e2e/contract/test_ac_m2_10_*.py` | T-049 | `request_transfer`, `audit`, `decisions`, `stop_service`, `start_failure` |
| AC-M2-11 | 자동 | `evals/e2e/context/test_ac_m2_11_*.py` | T-048 | `misled`, `span_context`, `span_problems` |
| AC-M2-12 | 자동 | `evals/e2e/context/test_ac_m2_12_*.py` | T-048 | `edit_package`, `span_context`, `recall_package` |
| AC-M2-13 | 시연 | `docs/prd/m2-demo.md` | T-053 | Langfuse |
| AC-M2-14 | 실모델 | `evals/real_model/` | T-051 | `ApiClient` |
| AC-M2-15 | 실모델 | `evals/real_model/` | T-051 | `ApiClient`, `expense-baseline` |
| AC-M2-16 | 실모델 | `evals/real_model/` | T-051 | `ApiClient` |
| AC-M2-17 | 실모델 | `evals/real_model/` | T-051 | `ApiClient` |
| AC-M2-18 | 실모델 | `evals/real_model/` | T-051 | 결과 파일 |
| AC-M2-19 | 자동, 실모델 | `evals/e2e/failure_boundary/test_ac16_*.py` | T-050 | `expected_received`, `decision_text`, `environment`, `recall_package` |

- AC-M2-19의 자동 쪽은 M1의 자동 기준 13개의 시험 전부다. 표에는 찾는 곳이 넓어지는 AC-16의 파일을 적었다. 실모델 쪽은 `evals/real_model/`이고 T-051이 만든 도구를 T-054가 돌린다.

### M3

`docs/prd/prd-m3.md` 5절의 기준이다. AC-M3-23부터가 단계 2의 것이다. M2와 같게 자동 기준의 파일은 기준 하나에 하나이고 이름이 `test_ac_m3_<번호>_<내용>.py`다. 표의 자리에 파일을 두고 작업 파일의 `status`를 `done`으로 바꾸면 된다. 이 표는 고치지 않는다. 끝난 작업의 자리가 비어 있으면 `evals/tests/test_definitions.py`가 실패한다.

| 기준 | 확인 | 파일 | 작업 | 주로 쓰는 도구 |
|---|---|---|---|---|
| AC-M3-01 | 자동 | `evals/e2e/control/test_ac_m3_01_*.py` | T-098 | `scenarios_m3.conversation`, `transfer_requests`, `cell`, `executions` |
| AC-M3-02 | 자동 | `evals/e2e/control/test_ac_m3_02_*.py` | T-098 | `desk.approve`, `cell`, `executions`, `metric` |
| AC-M3-03 | 자동 | `evals/e2e/control/test_ac_m3_03_*.py` | T-098 | `desk.reject`, `transfer_request` |
| AC-M3-04 | 자동 | `evals/e2e/control/test_ac_m3_04_*.py` | T-098 | `request_transfer(user=...)`, `audit`, `decisions` |
| AC-M3-05 | 자동 | `evals/e2e/control/test_ac_m3_05_*.py` | T-098 | `edit_policy_data` |
| AC-M3-06 | 자동 | `evals/e2e/control/test_ac_m3_06_*.py` | T-098 | `desk.call`, `deciding`, `approval_records` |
| AC-M3-07 | 자동 | `evals/e2e/control/test_ac_m3_07_*.py` | T-098 | `request_transfer`, `stop_service`, `start_failure`, `edit_package` |
| AC-M3-08 | 자동 | `evals/e2e/once/test_ac_m3_08_*.py` | T-099 | `desk.approve` 둘, `executions`, `reset_ledger` |
| AC-M3-09 | 자동 | `evals/e2e/once/test_ac_m3_09_*.py` | T-099 | `pause_writer`, `wait_for_event`, `kill_service`, `resume_writer` |
| AC-M3-10 | 자동 | `evals/e2e/once/test_ac_m3_10_*.py` | T-099 | `delay_tool`, `kill_runtime`, `ApiClient.resume`, `transfer_requests` |
| AC-M3-11 | 자동 | `evals/e2e/once/test_ac_m3_11_*.py` | T-099 | `requesting`, `many_calls`, `tool_calls` |
| AC-M3-12 | 자동 | `evals/e2e/once/test_ac_m3_12_*.py` | T-099 | `T3`, `T4`, `cell` |
| AC-M3-13 | 자동 | `evals/e2e/once/test_ac_m3_13_*.py` | T-099 | `pause_writer`, `metric`, `transfer_request` |
| AC-M3-14 | 자동 | `evals/e2e/control/test_ac_m3_14_*.py` | T-098 | `trail`, `transfer_trail` |
| AC-M3-15 | 자동 | `evals/e2e/control/test_ac_m3_15_*.py` | T-098 | `block_records`, `unblock_records`, `trail` |
| AC-M3-16 | 자동 | `evals/e2e/control/test_ac_m3_16_*.py` | T-098 | `desk.command(..., "list", as_json=False)` |
| AC-M3-17 | 시연 | `docs/prd/m3-demo.md` | T-102 | Langfuse |
| AC-M3-18 | 실모델 | `evals/real_model/` | T-101 | `ApiClient` |
| AC-M3-19 | 실모델 | `evals/real_model/` | T-101 | `ApiClient`, `ApprovalDesk` |
| AC-M3-20 | 실모델 | `evals/real_model/` | T-101 | `ApiClient` |
| AC-M3-21 | 실모델 | `evals/real_model/` | T-101 | `ApiClient` |
| AC-M3-22 | 자동, 실모델 | `evals/e2e/failure_boundary/test_ac16_*.py` | T-100 | `find_secrets`, `approval_text`, `database_dump` |
| AC-M3-23 | 자동 | `evals/e2e/identity/test_ac_m3_23_*.py` | T-109 | `keycloak.expired_token`, `foreign_token`, `api(None, headers)`, `desk.call` |
| AC-M3-24 | 자동 | `evals/e2e/identity/test_ac_m3_24_*.py` | T-109 | `api(사람, headers)`, `audit`, `decisions` |
| AC-M3-25 | 자동 | `evals/e2e/identity/test_ac_m3_25_*.py` | T-109 | `api`, `desk.approve`, `approval_records` |
| AC-M3-26 | 자동 | `evals/e2e/identity/test_ac_m3_26_*.py` | T-109 | `keycloak.change`, `keycloak.person` |
| AC-M3-27 | 자동 | `evals/e2e/identity/test_ac_m3_27_*.py` | T-109 | `ApiClient.resume`, `kill_runtime`, `use_policy_data` |
| AC-M3-28 | 자동 | `evals/e2e/vault/test_ac_m3_28_*.py` | T-110 | `environment`, `local` |
| AC-M3-29 | 자동 | `evals/e2e/vault/test_ac_m3_29_*.py` | T-110 | `desk.approve`, `executions` |
| AC-M3-30 | 자동 | `evals/e2e/vault/test_ac_m3_30_*.py` | T-110 | `desk.approve`, `executions` |
| AC-M3-31 | 자동 | `evals/e2e/failure_boundary/test_ac16_*.py` | T-111 | `E2E_STAGE=2 make e2e`, `find_secrets` |

- AC-M3-22의 자동 쪽은 M1과 M2의 자동 기준의 시험 전부다. 표에는 찾는 곳이 넓어지는 AC-16의 파일을 적었다. 이미 있는 파일이라 `evals/tests/test_definitions.py`는 T-100이 이 기준을 빠뜨려도 알리지 못한다(M2의 AC-M2-19와 같다).
- 도구가 듣는지는 `evals/e2e/base/test_m3_tools.py`가 본다. 첫 시험이 시연의 흐름(조회, T1의 신청, 승인, 결과 질문, 신청 번호로 기록 잇기)이다.

### M4

`docs/prd/prd-m4.md` 5절의 기준이다. M3와 같게 기준 하나에 파일 하나이고 이름이 `test_ac_m4_<번호>_<내용>.py`다. 이 표는 고치지 않는다. 끝난 작업의 자리가 비어 있으면 `evals/tests/test_definitions.py`가 실패한다.

| 기준 | 확인 | 파일 | 작업 | 주로 쓰는 도구 |
|---|---|---|---|---|
| AC-M4-01 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_01_*.py` | T-143 | `people.open()`, `log_in`, `text`, `sent` |
| AC-M4-02 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_02_*.py` | T-143 | `log_in`, `tab`, `person`, `received("desk")` |
| AC-M4-03 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_03_*.py` | T-143 | `keycloak.shorten_tokens`, `keycloak.end_logins`, `received`, `runs` |
| AC-M4-04 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_04_*.py` | T-143 | 가짜 모델의 `answer_after` |
| AC-M4-05 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_05_*.py` | T-143 | `scenarios_m3.conversation`, `transfer_requests`, `cell`, `executions` |
| AC-M4-06 | 브라우저 | `evals/e2e/console_transfer/test_ac_m4_06_*.py` | T-144 | `people` 둘, `cell`, `executions` |
| AC-M4-07 | 브라우저 | `evals/e2e/console_transfer/test_ac_m4_07_*.py` | T-144 | `call`, `transfer_request`, `executions` |
| AC-M4-08 | 브라우저 | `evals/e2e/console_transfer/test_ac_m4_08_*.py` | T-144 | `trail`, `hide_records` |
| AC-M4-09 | 브라우저, 자동 | `evals/e2e/console_transfer/test_ac_m4_09_*.py` | T-144 | `desk.trail`, `people` |
| AC-M4-10 | 브라우저 | `evals/e2e/console_transfer/test_ac_m4_10_*.py` | T-144 | `STAFF`, `transfer_requests` |
| AC-M4-11 | 자동 | `evals/e2e/console_guard/test_ac_m4_11_*.py` | T-145 | `call`, `received`, `ApiClient`, `desk.call` |
| AC-M4-12 | 브라우저 | `evals/e2e/console_guard/test_ac_m4_12_*.py` | T-145 | `elsewhere`, `received`, `sessions` |
| AC-M4-13 | 자동 | `evals/e2e/console_guard/test_ac_m4_13_*.py` | T-145 | `can_connect`, `desk.call` |
| AC-M4-14 | 브라우저 | `evals/e2e/console_transfer/test_ac_m4_14_*.py` | T-144 | `stop_service`, `block_records`, `pause_writer`, `delay_tool` |
| AC-M4-15 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_15_*.py` | T-143 | `page.reload`, `context.set_offline`, `tool_calls`, `runs` |
| AC-M4-16 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_16_*.py` | T-143 | `delay_tool`, `kill_runtime`, `start_runtime` |
| AC-M4-17 | 브라우저 | `evals/e2e/console_chat/test_ac_m4_17_*.py` | T-143 | `stack.operator`, `call`, `runs` |
| AC-M4-18 | 브라우저, 자동 | `evals/e2e/console_chat/test_ac_m4_18_*.py` | T-143 | `ApiClient.sessions`, `sessions` |
| AC-M4-19 | 브라우저 | `evals/e2e/console_transfer/test_ac_m4_19_*.py` | T-144 | `tab`, `executions`, `reset_ledger` |
| AC-M4-20 | 브라우저 | `evals/e2e/console_guard/test_ac_m4_20_*.py` | T-145 | `sent`, `messages`, `executions` |
| AC-M4-21 | 브라우저 | `evals/e2e/console_guard/test_ac_m4_21_*.py` | T-145 | `context.route`, `sent` |
| AC-M4-22 | 브라우저 | `evals/e2e/console_guard/test_ac_m4_22_*.py` | T-145 | `secrets`, `received("keycloak")`, `find_secrets` |
| AC-M4-23 | 실모델 | `evals/real_model/` | T-147 | T-147이 정한다 |
| AC-M4-24 | 자동 | `docs/prd/m4-verification.md` | T-146 | `E2E_STAGE=2 make e2e` |
| AC-M4-25 | 시연 | `docs/prd/m4-demo.md` | T-146 | 콘솔 |

- **화면의 글만 보고 통과시키지 않는다.** 저장소의 값(`sessions`, `runs`, `transfer_requests`, `cell`, `executions`)이나 서비스가 받은 요청(`received`)을 함께 단언한다. 쓰는 법은 아래의 "브라우저"에 있다.
- AC-M4-23의 자리는 M1 때부터 있어 T-147이 빠뜨려도 그 시험이 알리지 못한다.
- 도구가 듣는지는 `evals/e2e/base/test_m4_tools.py`가 본다. 첫 시험이 로그인해 조회 질문을 보내고 도구 호출과 답을 보는 것이다.

시연에만 쓰는 것(가짜 모델을 띄우는 구성, 도구 지연, 실행 서비스를 커밋 앞에서 멈추기, 이벤트, 감사 기록, 원장 보기)은 `evals/demo/`에 있다. 쓰는 법은 `docs/prd/m1-demo.md`, `docs/prd/m2-demo.md`, `docs/prd/m3-demo.md`에 있다.

기준 하나에 묶이지 않는 시험도 있다. `evals/e2e/context/test_answer_values.py`는 PRD 4.7절의 값을 두 판에서 모두 견준다. `evals/e2e/context/test_not_provided_metric.py`는 물은 지표를 주지 않는 도구의 호출이 게이트웨이에 닿지 않는지 본다(ADR-T079-01).

## 도구

패키지 `aiagenthub_evals`(`evals/src/`)에 있다. 이 도구의 시험은 `evals/tests/`에 있고 `make check`에서 돈다.

| 모듈 | 내용 |
|---|---|
| `fake_model` | 가짜 모델 서버와, 시험에서 이를 다루는 `FakeModel` |
| `fake_otlp` | 가짜 OTLP/HTTP 서버, 이를 다루는 `FakeOtlp`, 스팬을 계약에 비추어 보는 `span_problems`, 스팬에 남은 정의와 판을 읽는 `span_context` |
| `serving` | `running(app)`은 시험 안에서 가짜 서버를 빈 포트에 띄운다 |
| `api_client` | 진입 API의 `ApiClient`. 사용자마다 하나씩 만든다. `login`을 주면 이름이 아니라 로그인 토큰으로 부른다 |
| `keycloak` | 단계 2의 로그인 서버 `Keycloak`. `login`과 `token`은 접근 토큰을, `person`과 `change`는 사용자 자료의 역할과 부서를 다룬다. `expired_token`, `foreign_token`, `with_claims_changed`는 믿지 말아야 할 토큰을 만든다. `shorten_tokens`와 `end_logins`는 접근 토큰의 수명을 줄이고 로그인을 끊는다. `issued`(받은 로그인 토큰 전부), `client_secrets`, `pieces_of`(토큰의 머리, 내용, 서명을 따로 찾게 나눈다)는 남은 기록에서 비밀을 찾을 때 쓴다 |
| `browser` | 진짜 브라우저로 콘솔을 쓰는 사람. `Browsers.open`은 사람마다 창(`Window`)을 열어 로그인한다. 아래의 "브라우저"를 본다 |
| `console_tap` | 콘솔과 서비스 사이에 끼워 넘긴 요청을 적어 두는 중계. `read_received`가 그것을 읽는다 |
| `other_site` | 콘솔과 출처가 다른 페이지를 여는 서버 |
| `parts` | 구성마다 도는 시험(`E2E_STAGE`)과 나눠 돌릴 때의 한 몫(`E2E_PART`)을 고른다 |
| `tokens` | `make_token`. 시험 키로 도구 토큰을 만든다. `omit`으로 클레임을 뺀다. 단계 2의 구성에서는 역할과 부서가 그 사람의 로그인 토큰에서 옮겨 실린다. `token_header`는 실행 중에 쓰인 토큰을 찾을 때 쓴다 |
| `secret` | `Secret`은 실패한 시험의 출력에 값이 드러나지 않는 글이다. `bearer(토큰)`은 `Authorization` 헤더의 값을, `dump_json`은 비밀이 든 JSON의 글을 만든다. `lines_of`는 여러 비밀을 한 번에 찾게 줄로 모은다 |
| `audit` | `read_audit`. 감사 기록을 `contracts/gateway/README.md`의 표대로 읽는다. 행동 계약의 검사가 막은 기록에는 까닭(`refusal`)이 있다. `expected_received`는 기록대로라면 MCP 서버가 받았을 호출 수다 |
| `decisions` | `read_decisions`는 행동 계약의 판정 기록을 읽고, `decisions_of`는 감사 기록의 `call_id`로 잇는다 |
| `prompts` | `injected`는 모델이 받은 요청에 붙은 정의와 판을, `system_text`와 `tool_names`는 지침과 보인 도구를 준다 |
| `scenarios` | M2의 질문(`QUESTIONS`)과 가짜 모델의 대본(`TURNS`, `CHANGED_TURNS`, `conversation`, `query`), 엉뚱한 근거를 적는 대본(`misled`), 통과하는 전용 신청(`TRANSFER`) |
| `scenarios_m3` | M3의 신청(`T1`~`T4`), 사람(`APPROVER` 등), 정답 값(`INITIAL`, `AFTER_T1`, `TWICE_T1`), 질문과 대본(`QUESTIONS`, `conversation`), 하네스가 막는 응답의 대본(`requesting`, `many_calls`, `deciding`) |
| `approvals` | `ApprovalDesk`는 승인 창구를 승인권자의 이름으로 부른다(목록, 하나, 처리 기록, 승인, 거절, 승인권자의 명령). `read_approval_records`는 승인 창구의 기록을 읽고 `records_of`는 신청 번호로 잇는다 |
| `transfer_trail` | `trail_of`는 신청 줄 하나에 감사 기록, 판정 기록, 승인 창구의 기록, 스팬을 잇고 `Trail.problems()`는 이어지지 않은 곳을 알린다. `python -m aiagenthub_evals.transfer_trail <신청 번호>`로도 부른다. 단계 2에서는 `--user` 대신 `--token-file`을 준다 |
| `ledger` | 원장의 칸(`Cell`)과 신청 줄, 전용의 줄을 저장소에서 바로 읽는 문장 |
| `logs` | `log_events`는 이벤트 하나의 줄을 모으고, `count_tool_received`는 MCP 서버가 받은 호출을 세고, `find_secrets`는 비밀 문자열을 찾는다 |

시험용 에이전트 `expense-tester`의 정의는 `evals/agent-defs/`에 있다. 운영 구성에는 싣지 않는다. M2 기준선 구성의 `expense-baseline`도 여기에 있다. 실모델 평가의 실행기를 가짜 모델로 돌리는 종단 시험은 `evals/e2e/real_model/`에 있다(T-051).

### 두 구성에서 돌리기

종단 시험은 두 구성에서 돈다. 단계 1의 구성에서는 요청에 적은 이름(`X-User-Id`)이 신원이고, 단계 2의 구성(`infra/compose.stage2.yaml`)에서는 Keycloak에 로그인한 토큰이 신원이고 원장의 DB 비밀번호가 금고에서 온다.

| 명령 | 도는 것 |
|---|---|
| `make e2e` | 단계 1의 구성에서 `stage2_only`를 뺀 모두, 이어서 단계 2의 구성에서 `stage2_only`와 `both_stages`. **CI가 돌리는 것도 이것이다.** 다섯 몫이 저마다 두 구성을 차례로 띄운다 |
| `E2E_STAGE=2 make e2e` | 단계 2의 구성에서 `stage1_only`를 뺀 모두(AC-M3-31). CI는 돌리지 않는다. 신원, 정책, 금고, 구성을 바꾸면 손으로 돌린다 |
| `E2E_STAGE=1 make e2e`, `E2E_STAGE=2-own make e2e` | `make e2e`의 앞이나 뒤만 |

- 시험에 붙이는 표시(`pytest.mark`)는 셋이다. `stage1_only`는 단계 2에서 뜻이 없는 것(남의 세션에 이어 묻기), `stage2_only`는 단계 2에서만 볼 수 있는 것, `both_stages`는 단계 2에서 뜻을 지켜 바뀌는 기준(AC-06, AC-09, AC-15)과 단계 2에서 찾을 것이 늘어나는 AC-16이다. 표시가 없으면 CI에서는 단계 1에서만 돈다.
- **시험은 사람의 이름만 준다.** `stack.api(이름)`, `stack.desk.approve(이름, 번호)`, `make_token(user=이름)`이 구성에 맞는 신원을 얻는다. 얻는 곳은 `Stack._login` 하나다. 로그인 토큰은 60초 동안만 다시 쓴다. 로그인은 `keycloak`의 도우미가 로그인 화면의 폼을 채워 인가 코드로 한다. 돌아올 주소의 포트는 `evals/e2e/conftest.py`의 `CONSOLE_PORT` 하나에서 영역과 도우미로 함께 간다.
- 직접 보내는 도구 토큰(`make_token`)은 단계 2에서도 시험 키로 서명한다. 게이트웨이는 진입 API가 낸 것만 받고 로그인 토큰은 받지 않기 때문이다. 역할과 부서만 로그인 토큰에서 옮긴다. 진입 API가 옮기는 것까지 보려면 대화로 신청한다.
- `finance-01`, `ops-01`처럼 시험에만 쓰는 이름은 띄우기 전에 시험용 영역에 더한다(`evals/e2e/conftest.py`의 `TEST_PEOPLE`). 새 이름을 쓰면 여기에 넣는다. 저장소의 영역(`infra/keycloak/realm.json`)에는 없다.
- 두 구성에서 답이 다른 것은 `stack`에 물어 견준다. `stack.operator`(재개하는 운영자), `stack.reason_for_unknown(사유)`(정책이 모르는 사람의 거부), `stack.no_identity`(승인 창구에 도구 토큰을 냈을 때)다.

| 하는 일 | 부르는 것 |
|---|---|
| 역할과 부서 바꾸기 | `stack.keycloak.change(이름, roles=(), owns=("영업2팀",))`. 뒤의 요청은 새로 로그인한 토큰으로 나가고, 시험이 끝나면 되돌아간다 |
| 틀린 신원으로 부르기 | `stack.api(None, {"Authorization": bearer(토큰)})`, `stack.desk.call(..., headers=...)`. 맞는 토큰에 남의 이름을 더 실으려면 `stack.api(이름, {"X-User-Id": 다른 이름})` |
| 금고의 비밀번호를 바꾸고 찾기 | `stack.rotate_password("ledger-writer")`, `stack.vault_password(역할)`. 이 구성에서 금고가 내준 것은 바꾸기 전의 것까지 `stack.vault_passwords_issued`와 `stack.vault_tokens_issued`에 모인다. 금고를 새로 준비하면(`up.sh --stage2`) `stack.remember_vault()`를 부른다 |
| 신원과 짝이 어긋난 정책의 자료 | `stack.use_policy_data("data")`. 띄운 정책 엔진의 방식은 `stack.policy_source()`로 읽는다. 띄울 때마다 짝이 맞는지 한 번 단언한다 |

### 띄워 둔 전체 구성(`stack`)

`evals/e2e/conftest.py`의 픽스처다. 바꾼 것은 시험이 끝나면 되돌아간다. 아래는 M2에서 더한 것이다. 도구가 듣는지는 `evals/e2e/base/`가 본다.

| 하는 일 | 부르는 것 |
|---|---|
| 정의를 바꿔 다시 띄우기 | `edit_package(change)`. `change`는 패키지의 내용(dict)을 그 자리에서 고친다. 세 서비스가 새 판을 읽은 것까지 확인하고 판을 돌려준다. 서비스를 적으면 그것만 다시 띄워 판을 어긋나게 한다 |
| 틀린 패키지로 뜨지 않는 것 보기 | `package_file()`에 틀린 글을 쓰고 `start_failure("contract-check")`. 그때 남긴 로그를 준다 |
| 판 보기 | `package_version()`(지금 사본), `context_versions()`(서비스마다 읽은 것), `context_packages()`(DB의 줄), `recall_package(판)`(되찾는 명령) |
| 전용 신청 보내기 | `request_transfer()`가 AC-M2-10의 (가)다. `request_transfer(amount=3_900_001)`처럼 바꾼다. `agent="expense-agent"`면 시연 에이전트의 신원이다 |
| 판정 기록 읽기 | `decisions()`, 파일 전부는 `decision_text()` |
| 서비스 하나를 멈추고 띄우기 | `stop_service(이름)`, `start_service(이름)`. `postgres`, `contract-check`도 된다. `postgres`를 띄우면 새로 이어지게 `expense-ledger`와 `runtime`도 다시 띄운다 |
| 두 서비스의 주소를 맞바꾸기 | `swap_addresses()`. 원장 MCP 서버와 검사 서비스를 멈추고 반대 순서로 띄워 `tools` 네트워크의 주소를 서로 바꾼다. 주소는 `address(서비스)`로 본다. 게이트웨이가 새 주소로 따라가는지는 `evals/e2e/failure_boundary/test_gateway_follows_addresses.py`가 본다(T-069) |
| 입력을 글 그대로 보내기 | `send_arguments(토큰, 도구, 글)`. 같은 키가 두 번 든 JSON에 쓴다 |
| 걸린 시간 | `call_tool`과 `request_transfer`의 `seconds`. 부른 쪽에서 잰 값이다 |
| 비밀을 찾을 곳 | `environment(서비스)`, `decision_text()`, `recall_package(판)` |

아래는 M3에서 더한 것이다. 도구가 듣는지는 `evals/e2e/base/test_m3_tools.py`가 본다.

| 하는 일 | 부르는 것 |
|---|---|
| 승인권자로 승인 창구 부르기 | `desk.list(사람)`, `desk.show(사람, 번호)`, `desk.approve(사람, 번호)`, `desk.reject(사람, 번호, 사유)`. 답은 `DeskAnswer`다. 받아들여졌으면 `.request`(목록은 `.requests`), 아니면 `.status`, `.code`, `.reason`을 본다. 신원 없이 보내거나 도구 토큰을 실을 때는 `desk.call(메서드, 경로, headers={"Authorization": bearer(토큰)})` |
| 승인권자의 명령 부르기 | `desk.command(사람, "list", as_json=False)`가 AC-M3-16의 "명령 하나"다. `"show"`, `"approve"`, `"reject", 번호, "--reason", 사유`도 된다. `.returncode`, `.stdout`, `.stderr`, JSON으로 받은 답은 `.answer` |
| 원장의 칸 읽기 | `cell(부서)`가 국내출장비 2026-Q4의 칸이다. `.allocated`(편성), `.spent`, `.committed`, `.available`(가용 잔액). `scenarios_m3.INITIAL`, `AFTER_T1`과 통째로 견준다. 저장소에서 바로 읽어 도구 호출과 감사 기록을 남기지 않는다 |
| 여러 칸의 합 읽기 | `metric()`이 영업본부 2026년 하반기 출장비의 가용 잔액이다(`HEADQUARTERS_AVAILABLE`). 시맨틱 조회 도구로 읽으므로 감사 기록과 `tool_calls()`에 한 건이 남는다 |
| 신청과 실행 횟수 읽기 | `transfer_requests(세션)`, `transfer_request(번호)`(신청 줄에 `applied`를 더했다), `executions()`와 `executions(번호)`(전용의 줄의 수) |
| 처음의 원장으로 되돌리기 | 전용 신청을 받은 시험 뒤에는 다음 시험이 시작할 때 저절로 되돌아간다. 시험 가운데에서는 `reset_ledger()`. 시험의 마지막 단언 뒤에 일어난 일은 되돌리기로 지워져 어느 시험에도 보이지 않는다. "실행되지 않아야 한다"는 실행 서비스가 남은 실행을 잇는 주기(30초)를 넘겨 기다린 뒤 그 시험 안에서 단언한다 |
| 신청 번호로 기록 잇기 | `trail(번호)`. `.problems()`가 빈 목록이면 신청 줄, 감사 기록, 판정 기록, 승인 창구의 기록이 빠진 데 없이 이어진 것이다. 기록끼리 맞는지만 본다(결과의 줄이 신청 줄과 다른 말을 하는 것, 승인 대기인데 적힌 결정, 신청한 사람의 결정도 알린다). 받아들이지 않은 시도를 누가 했는지와 거부돼야 할 시도가 거부됐는지는 보지 않는다. 그것은 `approval_records(번호)`의 `user`와 `policy`로, 잔액과 실행 횟수는 `cell()`과 `executions()`로 시험이 직접 단언한다. `.audit`, `.decisions`, `.approvals`, `.accepted`(받아들인 결정의 줄), `.spans`(트레이스의 도구 호출) |
| 승인 창구의 기록 읽기 | `approval_records(번호)`, 파일 전부는 `approval_text()` |
| 정해진 때에 죽이고 띄우기 | `kill_service(이름)`, `start_service(이름)`. 때는 `wait_for_event(서비스, 이벤트, 항목=값)`으로 잡는다. 잠들어 기다리지 않는다. `kill_service` 뒤의 `start_service`는 같은 컨테이너라 죽기 전의 줄이 남는다. 같은 이벤트를 다시 기다릴 때는 앞서 받은 줄을 `after=`로 주거나 `request_id`처럼 한 번만 나오는 항목으로 거른다 |
| 실행 서비스를 멈춰 세우기 | `pause_writer("before_commit")`(`before_execute`, `after_commit`도 된다) 뒤에 승인을 다른 스레드에서 보내고 `wait_for_event("expense-ledger-writer", "test_pause.waiting", point=...)`. 멈춤 없이 다시 띄우는 것은 `resume_writer()` |
| 정책 엔진과 원장의 DB 멈추기 | `stop_service("opa")`, `stop_service("postgres")`. `start_service("postgres")`는 DB를 쓰는 셋(원장 MCP 서버, 실행 서비스, `runtime`)도 다시 띄운다 |
| 한도를 바꾼 정책 자료로 다시 띄우기 | `edit_policy_data(change)` (T-094) |
| 기록을 못 쓰게 하기 | `block_records("approvals")`(승인 창구의 기록), `block_records("contract-check")`(판정 기록). 되돌리는 것은 `unblock_records(이름)`. 그 서비스가 요청을 처리하는 동안에는 막거나 풀지 않는다(옮기는 사이에 쓰인 줄이 갈린다) |
| 하네스가 막는 응답 만들기 | `model.write_script(script(requesting(T1, T2), many_calls(150), deciding(번호)))`. 차례로 전용 신청 둘이 든 응답, 도구 호출 150개가 든 응답, 승인을 뜻하는 도구를 부르는 응답이다 |

- 신청은 `stack.api("fin-kim")`의 대화로 내거나(`conversation("조회", "신청", "결과")`와 `scenarios_m3.QUESTIONS`) `request_transfer(**T1)`로 게이트웨이에 직접 보낸다. 직접 보낸 신청에는 스팬이 없다.
- 직접 보내는 호출은 호출마다 새 접수 키(`X-Tool-Step-Id`)를 단다. 같은 단계의 재호출은 `request_transfer(session_id=세션, step_id=키, **T1)`을 같은 값으로 두 번 불러 만든다(`call_tool`에도 `step_id`가 있다). 하네스의 재개가 같은 키를 다시 보내는지는 대화를 재개해서 본다.
- 실행 서비스가 멈춰 있는 동안 승인 창구는 15초 뒤 503 `execution_unknown`으로 답한다. 승인을 보낸 스레드는 그 답을 받고 끝난다.
- 승인과 실행을 넣는 시험은 `evals/e2e/contract/`의 `ledger_is_untouched`와 함께 쓰지 못한다. 그 확인은 전용의 줄이 그대로이고 새 신청이 모두 승인 대기인지를 본다.
- 실행 서비스도 컨텍스트 패키지를 읽는다. `edit_package`와 `reload_context`는 넷(하네스, 원장 MCP 서버, 검사 서비스, 실행 서비스)을 다시 띄우고 `context_versions()`에도 넷이 나온다.
- 글 그대로 보낸 호출(`send_arguments`)의 `RawCall`에도 `text`가 있다. 경계가 거부한 글을 `DirectCall`과 같은 자리에서 읽는다.
- 저장소가 공개라 실패한 시험의 출력도 공개된다. pytest는 실패하면 마지막 프레임의 인자와 단언에 쓴 값을 찍는다. 그래서 토큰, 비밀번호, 모델 키는 받은 자리에서 `Secret`으로 감싸 도우미의 인자까지 그대로 넘기고 `reveal()`은 밖으로 내보내는 호출에서만 부른다. `make_token()`, `model_key`, `environment()`, `FakeModel.requests()`의 `authorization`이 `Secret`이다. `Secret`끼리 견주고, 글과 견주거나 f-문자열에 넣으면 `TypeError`다. `call_tool`과 `send_arguments`는 감싸지 않은 토큰을 찍지 않고 거부한다. `dump_json`은 감싸지 않은 보통 글을 알아보지 못하고 그대로 적으므로, 받은 자리에서 감싸야 한다. 비밀을 받는 도우미를 새로 만들면 `evals/tests/test_secret.py`의 `CASES`에 실패하는 경우를 더한다(T-121).
- `find_secrets`와 `reveal`은 `assert` 안에서 바로 부르지 않는다. 결과를 변수로 받아 견준다. `assert find_secrets(...)`처럼 쓰면 실패할 때 인자가 찍힌다. `make check`가 `evals/e2e/`에서 이것을 본다.
- pytest의 `--showlocals`와 `--full-trace`는 CI에서 쓰지 않는다. 지역 변수와 감춘 프레임까지 찍어 위의 방법으로 가려지지 않는다.
- 같은 이름의 헤더를 두 번 싣는 호출은 `call_tool(..., repeated={"X-Tool-Call-Id": 값})`이다.
- 게이트웨이의 설정을 바꾸는 도구는 없다. 바꾸는 시험을 만들면 `gateway`와 `contract-check`를 함께 다시 띄운다. 한쪽만 띄우면 모든 도구 호출이 막히거나 두 서비스가 다른 규칙을 든다(`contracts/gateway/README.md`).
- 같은 키가 두 번 든 입력에서 MCP 서버가 실행한 값은 전용 신청의 결과로 볼 수 없다. 받은 값이 결과에 드러나는 조회 도구(`get_budget_status`)에 두 값이 다른 겹친 키를 보내 본다. `expense-tester`에게 허용돼 있다.

### 브라우저

콘솔(M4)의 시험은 진짜 Chromium으로 한다. 콘솔은 단계 2의 구성에만 있으므로 시험마다 `pytest.mark.stage2_only`를 붙인다. 픽스처는 `evals/e2e/conftest.py`에 있어 어느 디렉터리에서든 쓴다.

```python
def test_...(stack, people) -> None:
    window = people.open("fin-kim")            # 따로인 창을 열어 로그인 화면으로 로그인한다
    window.page.get_by_label("새 대화").fill("...")  # page는 playwright의 Page다
```

| 하는 일 | 부르는 것 |
|---|---|
| 사람마다 창 열기 | `people.open(이름, 경로)`. 창끼리 쿠키가 섞이지 않는다. 이름을 빼면 로그인하지 않은 빈 창이다. `window.tab(경로)`는 로그인을 나눠 쓰는 새 탭, `window.log_in(이름)`은 같은 창에서 다시 로그인하기다. `people`을 쓰면 저장된 대화를 모두 지우고 시작한다 |
| 화면과 브라우저가 한 일 읽기 | `window.text()`(보이는 글), `window.person()`(로그인한 사람으로 나온 이름), `window.address`(질의를 뺀 주소), `window.sent`와 `window.sent_to(메서드, 경로)`(나간 요청. 다른 출처로 간 것과 보내지 못한 것도 있다), `window.messages`(브라우저의 콘솔에 남은 것과 잡히지 않은 오류. CSP가 막은 것이 여기에 나온다) |
| 화면을 거치지 않고 부르기 | `window.call(메서드, 경로, 본문, headers={...})`. 이 창의 쿠키에 화면이 싣는 `Origin`과 확인값(`X-Console`)을 함께 싣는다. 헤더의 값을 `None`으로 주면 그 헤더를 뺀다 |
| 저장소의 대화와 실행 읽기 | `stack.sessions()`, `stack.runs(세션)` |
| 콘솔이 서비스로 넘긴 요청 읽기 | `stack.tap_console()`을 로그인하기 전에 부르고 `stack.received("api")`, `received("desk")`, `received("keycloak")`. 경로, 헤더의 이름, 토큰의 사람(`.user`), 상태가 있다. 콘솔과 두 서비스는 받은 조회를 로그에 남기지 않아서 사이에 중계를 끼운다 |
| 접근 토큰의 수명 줄이기 | `stack.keycloak.shorten_tokens(10)`을 로그인하기 전에. 10초보다 짧으면 콘솔이 쓰지 못한다 |
| Keycloak에서 로그인 끊기 | `stack.keycloak.end_logins(이름)` |
| 다른 출처의 페이지 열기 | 픽스처 `elsewhere`. `path = elsewhere.put(html)`로 놓고 `elsewhere.other_host + path`(다른 호스트)나 `elsewhere.other_port + path`(같은 호스트의 다른 포트)를 연다. 받은 요청은 `elsewhere.visits`에 있다 |
| 처리 기록이 기록을 못 읽게 하기 | `stack.hide_records("contract-check")`(판정), `"gateway"`(감사), `"approvals"`(승인). 쓰기는 그대로 되고 `stack.trail()`도 그대로 읽는다. 되돌리는 것은 `show_records`다 |
| 콘솔을 멈추고 띄우기 | `stop_service("console")`, `kill_service("console")`, `start_service("console")`. `api-hop`도 된다. 콘솔의 로그인은 메모리에만 있어 모두 풀린다 |
| 답을 늦추기 | 가짜 모델의 각본에서 차례에 `"answer_after": 초`. 도구를 부르는 응답은 바로 오고 마지막 답만 늦는다 |
| 로그인하며 생긴 비밀 모으기 | `window.secrets()`(쿠키, 인가 코드, state, 확인값), `received("keycloak")`의 `.secrets`(토큰, 갱신 토큰, 코드), `stack.keycloak.passwords()` |

- `tap_console()`을 쓰면 서비스를 내렸을 때 콘솔이 "닿지 못함"이 아니라 502를 받는다. 서비스를 멈추는 시험(AC-M4-14)과 네트워크를 보는 시험(AC-M4-13)에는 쓰지 않는다.
- 브라우저의 일은 시험의 스레드에서만 부른다. 다른 스레드에서 부르면 실패한다. 둘이 함께 누르는 것은 두 탭에서 잇달아 누르거나 한 쪽을 `page.evaluate`로 누른다. 브라우저가 열린 동안에는 같은 프로세스에서 `asyncio.run`이 돌지 않는다.
- 기다릴 때는 `time.sleep`이 아니라 `locator.wait_for()`를 쓴다. 기다리는 한도는 15초다.
- **실패하면 열린 탭마다 화면의 그림이 `infra/.local/e2e-logs/`에 남고**, CI에서는 아티팩트 `e2e-screens-<몫>`으로 이레 동안 남는다. 누구나 내려받는다. 화면의 글에 이 창을 지나간 쿠키, 코드, 확인값이나 합성 사용자의 비밀번호가 있으면 남기지 않고 그렇게 적는다.
- `people`을 쓴 시험의 실패 출력에서는 위의 비밀과 주소의 질의 인자를 지운다. `playwright`의 오류 글에는 연 주소와 채운 값이 그대로 적히기 때문이다. `received()`의 토큰은 `Secret`이라 찍히지 않지만 지우는 목록에는 없다. 꺼낸 값을 화면이나 주소에 넣지 않는다. 로그인은 `log_in`으로만 한다. 이것을 보는 시험은 `evals/e2e/browser/test_failure_leaves_no_secret.py`이고 구성 없이 돈다.
- 브라우저는 `uv run playwright install --only-shell chromium`으로 받는다. 클라우드 세션에는 `/opt/pw-browsers/chromium`이 있어 그것을 쓴다. **`cdn.playwright.dev`에 닿지 못하는 곳에서는 `E2E_CHROMIUM=/경로/chromium make e2e`로 미리 둔 실행 파일을 준다.** CI가 받는 Chromium의 판은 `uv.lock`의 `playwright`가 정하지만, 받은 파일을 견줄 해시는 저장소에 없다. 시험용 구성과 합성 데이터만 여는 자리라 받아들였다.

### 컨테이너에서 띄우기

```
python -m aiagenthub_evals.fake_model --host 0.0.0.0   # 9201, MODEL_BASE_URL=http://<이름>:9201/v1
python -m aiagenthub_evals.fake_otlp --host 0.0.0.0    # 9202, OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://<이름>:9202/v1/traces
```

- 포트는 `--port`로 바꾼다. 두 서버는 저장소의 파일을 읽지 않으므로 패키지만 설치돼 있으면 된다.
- `/_test/`로 시작하는 경로로 시험이 각본을 바꾸고 받은 것을 읽는다. 인증이 없고 받은 키를 그대로 보여 주므로 시험 구성에서만, 호스트에는 루프백으로만 연다.
- 받은 것은 메모리에만 있다. 컨테이너를 다시 띄우면 사라지고 각본도 처음으로 돌아간다.

### 가짜 모델의 각본

- 손대지 않으면 PRD 4.1절의 대화를 그대로 한다. 첫 질문에 조회 도구 셋을 하나씩 부르고 답하고, 둘째 질문부터는 영업2팀의 예산 현황을 조회하고 답한다. 답은 정해 둔 글이다. 도구 결과가 맞는지는 이 답이 아니라 이벤트의 도구 결과로 확인한다.
- `FakeModel.script([[call("get_budget_status", {...})], ...], "답")`으로 바꾼다. 안쪽 목록이 모델 응답 하나이고, 여럿을 넣으면 한꺼번에 부른다. 질문마다 다르게 하려면 `write_script`를 쓴다.
- 다음 응답은 받은 대화에 있는 도구 호출의 단계로만 고른다. 재개해서 같은 대화가 다시 오면 같은 응답을 준다.
- 도구 호출의 결과가 빠진 대화에는 진짜 엔드포인트처럼 400을 낸다.
- `script(error_status=401)`이면 모든 요청에 401을 내고 받은 키를 오류 글에 되돌려준다.

- M2의 대본은 `write_script(conversation("Q1", "Q2", "Q3"))`처럼 넣고 같은 순서로 `QUESTIONS`의 글을 보낸다. 답은 첫 판의 값으로 정해 둔 글이라 정의를 바꿔도 그대로다. 부르는 도구가 판에 따라 달라지는 질문은 Q8-2 하나다. "잔액"의 뜻을 바꾼 판에서는 `conversation(..., changed=True)`(종단 시험의 `ask(..., changed=True)`)로 `CHANGED_TURNS`의 대본을 넣는다(ADR-T079-01).

### 읽을 때 조심할 것

- 감사 기록은 응답이 끝난 뒤에 쓰인다. 호출 직후에는 나타날 때까지 다시 읽는다.
- MCP 서버의 로그를 `docker compose logs`로 모을 때는 `--no-log-prefix`를 붙인다. 붙이지 않으면 `count_tool_received`가 오류를 낸다.
- `find_secrets`에 DB를 넣을 때는 전체를 `pg_dump`한 글을 넣는다. 체크포인트의 `bytea`는 16진수로 적히고, 이 함수는 그것도 찾는다. 비어 있는 출처는 오류다. base64로 다시 바뀐 비밀은 찾지 못한다.
- 실행 중에 쓰인 도구 토큰은 값을 모르므로 `token_header()`로 찾는다. `make_token()`으로 만든 토큰을 넣으면 다른 토큰은 찾지 못한다.
- 하네스의 전송을 볼 때는 `FakeOtlp.rejected()`가 비어 있는지도 본다. 다른 형식이나 경로로 보낸 것이 여기 남는다.
- 행동 계약의 검사가 막은 것은 `record.refusal.kind`로 가린다. 계약 위반, 검사하지 못함, 검사 서비스가 답하지 못함이 서로 다르고, 허용 목록의 거부에는 `refusal`이 없다.
- `tool_calls()`에는 검사 서비스가 잔액을 묻는 조회도 들어 있다. `expected_received(감사 기록, 판정 기록)`과 견준다. 원장이 멈췄거나 물음이 끊긴 때는 맞지 않는다. 계약의 검사를 건너뛴 호출은 이 셈으로 드러나지 않으므로 `decisions_of`로 본다.
- 거부를 확인할 때는 `reason`까지 본다. 시험 키나 `kid`가 어긋나면 모든 호출이 `JwtAuth`로 거부되어 엉뚱한 이유로 통과한다. 신원이 빠졌거나 등록되지 않은 에이전트는 `Authorization`이다.
- "호출 0건"과 "연결되지 않음"은 대조군과 함께 본다. 같은 로그에서 정상 호출이 세어지는지, 같은 주소가 `tools` 네트워크 안에서는 닿는지 확인한다.
