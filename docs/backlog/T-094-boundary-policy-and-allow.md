---
id: T-094
title: 검사 서비스에 정책과 통제 선언을 걸고, 시연 에이전트에 전용 신청을 허용한다
role: backend-dev
status: done
phase: 4
milestone: M3
depends_on: [T-087, T-091]
owns: [services/gateway/, contracts/gateway/, contracts/pending/, infra/images/, evals/e2e/conftest.py, infra/compose.yaml, infra/compose.e2e.yaml, infra/compose.cloud.yaml, infra/tools/make_secrets.py, infra/tests/test_compose.py, infra/tests/test_make_secrets.py, infra/tests/test_cloud.py, infra/README.md, .env.example, evals/e2e/base/, evals/e2e/contract/, evals/e2e/context/, evals/e2e/failure_boundary/, evals/e2e/main_path/, evals/e2e/smoke/, evals/src/, evals/tests/]
---

## 목표

검사 서비스가 선언된 도구의 호출을 허용, 정책, 계약, 기록의 순서로 보게 하고(ADR-T083-05), 게이트웨이의 설정을 M3의 기준 설정으로 옮긴다. **정책이 걸리는 것과 시연 에이전트에 전용 신청이 허용되는 것이 이 PR 하나에서 일어난다.** 허용만 먼저 들어가면 누구나 신청할 수 있는 사이가 생긴다. `docs/architecture/m3.md` 9절의 차례 3이고 `contracts/pending/README.md`의 옮기는 순서 3번이다.

## 산출물

- 검사 서비스: 통제 선언 읽기(`CONTROLS_FILE`), 선언된 도구의 순서(신원과 접수 키, 허용, OPA, 계약의 조항, 판정 기록)와 거부의 글(`control_denied`, `policy_denied`, `policy_unchecked`), 판정 기록의 새 항목(`policy`, `observed`, 자료의 판). 선언된 도구는 넘기지 않고 스스로 거부한다.
- `contracts/pending/gateway/reference-config.yaml`을 제자리로 옮기고 두 설정을 맞춘다. `localRateLimit`, `step_id`, 허용 규칙의 두 도구. 설정 검사의 새 항목 여섯(`contracts/gateway/README.md`). `contracts/pending/`을 지운다. 병합 전에 `git grep contracts/pending`으로 남은 참조를 본다.
- 구성: `opa` 컨테이너(읽는 경로를 두 `.rego`와 `data/`로 좁힌다. 읽기 전용. 포트를 호스트에 열지 않는다), 네트워크 `policy`(`internal`. 이 PR에서는 `opa`와 `contract-check`만 붙는다), 검사 서비스에 `POLICY_URL`과 `CONTROLS_FILE`. OPA의 이미지를 공식 이미지로 할지 받은 바이너리로 지을지 정하고, 서비스의 라이선스(Apache-2.0)와 이미지의 내용을 확인해 PR에 적는다(ADR-0009, ADR-T083-05). 허용 목록 밖의 것이 서비스 자체에 있으면 멈추고 사람에게 묻는다. `infra/tests/test_compose.py`가 검사 서비스의 새 변수를 받게 한다. `opa`는 환경 변수를 받지 않으므로(`contracts/common.md`) `USERS`에 넣지 않고 "변수를 받지 않는다"를 따로 본다. 종단 시험이 바꾼 자료의 사본으로 OPA를 다시 띄울 수 있게 `opa`가 읽는 자료의 경로를 종단 시험의 구성에서 바꿀 수 있게 둔다(AC-M3-05의 한도 2,000,000원).
- 검토에서 넘어온 것.
  - 검사 서비스가 뜰 때 "패키지에 행동 계약이 있는 도구는 모두 선언에 있다"를 보고 아니면 뜨지 않는다. 선언이 비거나 낡은 채 붙으면 전용 신청이 정책 없이 지나기 때문이다.
  - `X-Tool-Step-Id`가 둘 이상 온 호출을 검사 서비스가 거부한다.
  - `localRateLimit`의 키를 실행(`jwt.run_id`)이 아니라 세션(`jwt.sid`)으로 묶는 것이 나은지 본다. 재개는 새 `run_id`라 통이 새로 찬다. 바꾸면 기준 설정의 내용이 `pending`과 달라지므로 이유를 PR에 적고 `architect` 검토에서 본다.

## 완료 기준

- 검사 서비스의 시험(가짜 OPA와 M2의 가짜 원장): `docs/architecture/m3.md` 2절의 "거부되고 실패하는 곳" 표에서 검사 서비스의 줄이 모두 있다. 정책이 거부하면 원장에 값을 묻지 않는다. OPA의 빈 답, 시간 초과, 연결 실패가 모두 거부다. 판정 기록을 쓰지 못하면 `contract_unchecked record_failed`다(AC-M3-15의 (가)). 통제 선언이 틀리면 뜨지 않는다.
- 받은 OPA 바이너리와 진짜 정책을 붙인 `integration` 시험: `staff-jung`, 정책에 없는 이름, 3,000,001원이 `policy_denied`이고 `fin-kim`의 3,000,000원이 지난다.
- 진짜 agentgateway에 `contracts/gateway/reference-config.yaml` **그대로**를 띄운 시험(T-083은 바꾼 곳을 하나씩만 보았다). 시연 에이전트의 `approve_transfer_request`가 `reason: Authorization`으로 거부되고 MCP 서버에 닿지 않는다(AC-08의 새 대상). 같은 실행의 전용 신청이 상한을 넘으면 막힌다. `localRateLimit`과 검사 서비스 가운데 어느 것이 먼저 도는지, 거부된 신청이 통에서 빠지는지를 보고 계약("거부된 신청도 센다")과 다르면 `architect` 검토를 받는다. 게이트웨이에 `retry` 정책이 없다.
- 전체를 띄워: `runtime`과 게이트웨이, 원장 MCP 서버에서 `opa`에 닿지 않는다. `fin-kim`의 전용 신청이 접수되고 `staff-jung`의 것은 접수되지 않는다.
- "시연 에이전트는 전용 신청을 부르지 못한다"에 기댄 M1, M2의 시험(가짜 모델의 대본 포함)을 AC-M3-04와 AC-08의 새 대상으로 옮긴다(`m3.md` 7절의 "M1과 M2의 기준"). 감사 기록과 판정 기록을 읽는 `evals/src/`의 도우미가 새 사유와 새 항목을 안다. 고친 것을 PR에 적는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`, `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable. M3에서 가장 큰 PR이다. 구성 부분은 `platform-dev` 서브에이전트에게 맡겨도 된다.
- 채우는 수용 기준: AC-M3-04, 05, 07, 11(게이트웨이의 상한), 14(판정 기록), 15(가), AC-08, AC-15.
- `packages/agent-defs/`는 고치지 않는다. 허용 규칙에 두 도구를 먼저 넣어도 설정 검사는 통과한다. 정의는 T-096이 고친다. 그래서 이 PR 뒤에도 시연 에이전트의 모델은 전용 신청 도구를 보지 못한다.
- 승인 창구와 실행 서비스의 컨테이너, 네트워크 `approval`과 `ledger-write`, 변수 표의 머리는 T-095다. 네트워크 `policy`를 둘로 나눌지도 T-095가 정한다.
- T-093과 함께 돈다. 경로가 겹치지 않는다.
- T-087이 알린 것: `opa` 컨테이너의 명령에 `--skip-version-check`를 넣는다. OPA 1.23.3의 `opa run`은 뜰 때 GitHub에 새 판을 묻는다. PR 98이 `contracts/policy/README.md`의 명령에도 이 옵션을 넣었으므로 계약의 명령대로 띄우면 된다(`docs/backlog/inbox/T-087-opa-skip-version-check.md`).
- T-087이 알린 것: OPA에는 `packages/policy/` 전체가 아니라 `transfer.rego`, `authz.rego`, `data` 셋만 넘긴다. 전체를 넘기면 `controls.yaml`이 자료로 읽히고 모든 판정이 `data_version` 없는 기본값이 되어 `policy_invalid`가 된다(`packages/policy/README.md`). 묻는 주소에 질의 인자를 붙이면 401이다. 명령은 `contracts/policy/README.md`의 "OPA를 띄우는 방법"에 있다.
- T-087의 보안 검토가 알린 것: OPA는 같은 키가 두 번 든 JSON에서 뒤의 값을 읽는다(`"arguments": {"amount": 5000000, "amount": 5}`는 허용). 검사 서비스는 한 번 읽은 `arguments`로 정책에 묻고 같은 값으로 계약을 본다. 받은 바이트를 그대로 넘기지 않는다. 정책은 `3e6`과 `3000000.0`도 정수로 받으므로(ADR-T087-01) 도구의 입력이 받는 수의 형식과 맞는지도 본다.
- T-087이 알린 것: `contracts/gateway/README.md`의 판정 기록 예에 든 `data_version`(`303d21cf…`)이 진짜 자료의 판(`b17ab522…`. `contracts/policy/result.schema.json`의 예)과 다르다. 이 디렉터리를 고칠 때 맞춘다.
- T-091이 알린 것: `backendAuth: {passthrough: {}}`는 기준 설정과 두 설정에 이미 들어 있다. `check_config.py`는 `contracts/gateway/README.md` "설정 검사가 더 보는 것 (M3부터)"의 1번과 2번(토큰을 넘기는 대상이 `expense-ledger` 하나이고 값이 기준과 같다)만 본다(`check_token_passthrough`). 3번부터 6번은 여기서 넣는다. `contracts/pending/`에는 게이트웨이의 기준 설정 하나가 남아 있다.
- T-091이 알린 것: 접수 도구는 신원을 입력 검증보다 먼저 본다. 토큰이 없거나 틀리면 입력이 맞든 틀리든 같은 고정 문구로 답하고 원장의 기록에는 `tool.received`와, `tool.identity_rejected`에 사유의 이름만 남는다.

## 결과

**한 일.**

- 검사 서비스(`services/gateway/contract-check/`)가 통제 선언(`CONTROLS_FILE`)에 든 도구를 신원과 접수 키, 허용, 정책(OPA), 계약의 조항, 판정 기록의 차례로 본다(ADR-T083-05). 거부의 글은 `control_denied`, `policy_denied`, `policy_unchecked`이고 판정 기록에 `step_id`, `policy`(판정, 사유, 자료의 판), 조항의 `observed`가 남는다. 선언된 도구는 게이트웨이에 넘기지 않고 스스로 거부한다. 패키지에 계약이 있는 도구가 선언에 없거나 선언된 도구의 계약이 패키지에 없으면 뜨지 않는다. `X-Tool-Step-Id`가 둘 이상이면 거부한다(`control_denied identity`).
- `contracts/pending/gateway/reference-config.yaml`을 글을 바꾸지 않고 `contracts/gateway/`로 옮기고 `services/gateway/config.yaml`, `config.test.yaml`을 맞췄다. 시연 에이전트의 허용 규칙에 `request_budget_transfer`와 `get_transfer_requests`가 들어갔다. `check_config.py`에 설정 검사의 3번부터 6번을 넣었다. `contracts/pending/`을 지웠다.
- 구성에 `opa` 컨테이너와 `internal` 네트워크 `policy`를 넣고 검사 서비스에 `POLICY_URL`, `CONTROLS_FILE`을 줬다. `opa`는 두 `.rego`와 `data/`만 읽기 전용으로 붙이고, 환경 변수를 받지 않고, 포트를 호스트에 열지 않는다. 종단 시험의 구성에서는 `E2E_POLICY_DATA_DIR`로 자료의 자리를 바꾼다.
- 평가 도우미(`evals/src/`)가 새 거부와 판정 기록의 새 항목, `RateLimit` 줄을 읽는다. 종단 시험을 M3의 전제로 옮겼다(아래).

**정한 것.**

- **OPA의 이미지.** 공식 이미지를 쓰지 않고 공식 배포 파일(정적 링크판 1.23.3)을 받아 SHA-256을 확인한 뒤 게이트웨이와 같은 바탕(`debian:13.8-slim`)에 얹는다(`infra/images/opa.Dockerfile`). 이미지에 든 것은 바탕과 실행 파일 하나이고, 사용자는 10003이다. OPA는 Apache-2.0이다(저장소의 `LICENSE`로 확인했다). 버전과 해시는 `scripts/opa.env`의 값과 같아야 하고 `infra/tests/test_compose.py`가 견준다. 게이트웨이의 이미지와 같은 방식이라 새 ADR을 쓰지 않았다.
- **`localRateLimit`의 키는 `jwt.run_id` 그대로 둔다.** 세션(`jwt.sid`)으로 묶으면 긴 세션에서 정당한 신청이 막히고, 통은 게이트웨이를 다시 띄우면 어차피 새로 찬다. 이 상한은 한 실행이 도는 동안의 폭주를 막는 것이고 재개로 통이 새로 차는 것은 받아들인다. 기준 설정의 글이 `pending`과 같다. 까닭은 `contracts/gateway/README.md`의 "게이트웨이를 붙여 확인한 것 (M3)"에 적었다.

**진짜 게이트웨이로 확인한 것**(agentgateway 1.8.1, 기준 설정 그대로. `services/gateway/tests/test_gateway.py`).

- 시연 에이전트의 `approve_transfer_request`는 `reason: Authorization`으로 거부되고 MCP 서버에 닿지 않는다.
- 도는 차례는 `jwtAuth`, `localRateLimit`, 검사 서비스(`mcpGuardrails`), `mcpAuthorization`이다. 신청 수 제한이 검사 서비스보다 먼저 돌아서 검사 서비스나 허용 목록이 거부한 신청도 통에서 빠진다. 계약의 "거부된 신청도 센다"와 같다. 같은 실행의 여섯 번째 신청은 검사 서비스에 닿지 않고 막힌다. 다시 띄우면 통이 새로 찬다. 실패한 신청을 다시 보내지 않는다.
- **계약에 더한 것(architect가 볼 것).** 신청 수 제한에 걸린 줄은 `reason: RateLimit`이고 `audit.method`, `audit.tool`, `audit.arguments`가 없다(신원, `call_id`, `step_id`, `trace.id`는 있다). 그래서 감사 기록을 "고르기"가 이 줄을 놓친다. `contracts/gateway/README.md`의 "고르기"와 `audit-record.schema.json`에 `reason == RateLimit`인 줄을 더했다.

**옮긴 종단 시험.** 전용 신청을 직접 보내는 시험은 정책이 받아 주는 `fin-kim`의 이름으로 보낸다(`Stack.request_transfer`의 기본값).

| 시험 | 바꾼 것 |
|---|---|
| `contract/test_ac_m2_10_transfer_contract.py`의 (나), (다) | 3,900,000과 3,900,001이 건당 한도를 넘어 정책에서 먼저 거부되므로 2026-Q3의 칸(가용 잔액 700,000)에서 700,000과 700,001로 본다(AC-M3-07) |
| 같은 파일의 "멈춘 DB" | 함께 보던 "허용 목록의 거부"를 `staff-jung`의 정책 거부로 바꿨다 |
| 같은 파일의 `…demo_agent_is_denied_by_the_allow_list` | 지웠다. M3에서 성립하지 않는다(prd-m3.md 5.1절). 대신 `contract/test_m3_policy.py`가 정책의 거부를 본다 |
| `contract/test_contract_check_edges.py` | 겹친 금액과 시간을 재는 신청을 한도 아래의 칸으로 옮겼다. "계약을 지운 패키지로도 뜬다"는 "통제 선언에 든 도구의 계약이 없으면 뜨지 않는다"로 바뀌었다 |
| `failure_boundary/test_ac08_denied_tool.py` | 대상을 `approve_transfer_request`로 바꿨다(모델이 부르는 쪽과 직접 보내는 쪽 모두). 대조군은 같은 신원의 전용 신청이다 |
| `failure_boundary/test_ac15_boundary.py` | 검사 서비스의 주소가 둘(`tools`, `policy`)이 됐다. 정책 엔진에 검사 서비스만 닿는 것을 보는 시험을 더했다 |
| `failure_boundary/test_ac16_secrets.py` | (나), (다)의 칸, 허용 목록의 거부를 정책의 거부로. `opa`의 로그와 환경을 뒤지는 곳에 더했다 |
| `smoke/test_controls.py`, `base/test_m2_tools.py` | 허용 목록의 거부는 승인 도구로, 허용되지 않은 에이전트의 전용 신청은 `control_denied not_allowed`로 본다. 진입 API로 보내는 시험용 에이전트의 신청은 `fin-kim`이 보낸다 |

새 시험 `contract/test_m3_policy.py`: `staff-jung`과 정책에 없는 이름의 신청이 어느 에이전트의 신원으로도 접수되지 않고 조회는 된다(AC-M3-04의 경계 쪽). 정책, 계약, 허용 목록, 통제의 거부가 감사 기록에서 갈린다. 3,000,000원은 접수되고 3,000,001원은 `over_limit`이며 자료의 한도를 2,000,000원으로 바꾸면 3,000,000원이 거부된다(AC-M3-05). 정책 엔진을 멈추면 `policy_unchecked`로 남고 조회는 된다(AC-M3-07의 마지막 경우). 모델과 하네스를 거치는 AC-M3-04(질문에 이름을 넣는 것, 모델이 받는 도구 결과)는 시연 에이전트의 정의가 바뀐 뒤의 작업(T-096 뒤)이 본다.

**owns 밖에서 고친 것.**

- `scripts/tests/test_check_policy.py`: 운영 설정의 허용 규칙이 바뀌어 시험이 기대던 글이 달라졌다. 고치지 않으면 `make check`가 실패한다.
- `contracts/README.md`, `docs/03-workflow.md`, `docs/architecture/m3.md`, ADR-T083-03, ADR-T083-06: `contracts/pending/`을 지웠으므로 그 경로를 가리키던 글을 제자리의 경로로 고쳤다(뜻은 그대로다). `docs/backlog/inbox/T-086-pending-paths-in-design-docs.md`가 청한 것이라 그 파일을 지웠다.
- `contracts/tools/README.md`: PR 103의 지적 가운데 `m3.md`의 절 번호(6절을 4절로) 하나만 고쳤다. 나머지 지적은 원장 MCP 서버의 계약 글이라 건드리지 않았다.

**`git grep contracts/pending`.** 남은 것은 지난 일을 적은 글뿐이다(`docs/architecture/m2.md`, ADR-T034-05, ADR-T079-01, 끝난 작업 파일, `m3.md`와 `03-workflow.md`의 "설계할 때는 …에 있었다"). 코드와 시험이 읽는 곳은 없다.

**검증.**

- `make check`: `2349 passed, 2 skipped, 602 deselected`, 결과 통과.
- `make check-integration`: `501 passed, 2452 deselected in 639.32s`.
- `make e2e`: `101 passed in 911.15s`.

**가정한 것과 확인하지 못한 것.**

- 정책에 없는 이름의 신청은 사유가 `not_requester`가 아니라 `not_permitted`다(정책의 기본값). AC-M3-04의 "정책의 거부로 남는다"를 채우는 것으로 보았다.
- 신청 수 제한에 걸린 줄에 도구 이름이 없어, 그 줄이 전용 신청이었다는 것은 설정(제한이 그 도구에만 걸린다)으로만 안다.
- 단계 2의 구성(Keycloak의 토큰에서 역할을 읽는 길)은 보지 않았다. T-106의 일이다.

**새로 생긴 일.**

- `docs/backlog/inbox/T-094-up-recreates-policy-engine.md`: 정책이나 자료를 고친 뒤 `make up`이 `opa`를 다시 만들지 않는다. `infra/tools/up.sh`는 owns 밖이다. 지금은 손으로 다시 만드는 명령을 `infra/README.md`에 적어 두었다.
