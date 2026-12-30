---
id: T-094
title: 검사 서비스에 정책과 통제 선언을 걸고, 시연 에이전트에 전용 신청을 허용한다
role: backend-dev
status: todo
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

(끝낼 때 채운다)
