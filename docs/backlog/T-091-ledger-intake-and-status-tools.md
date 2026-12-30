---
id: T-091
title: 원장 MCP 서버의 접수 도구와 상태 도구, 도구 토큰 검증, 게이트웨이의 토큰 넘기기
role: backend-dev
status: done
phase: 4
milestone: M3
depends_on: [T-085, T-086, T-088]
owns: [services/mcp-servers/expense-ledger/, contracts/tools/, contracts/pending/tools/, contracts/pending/README.md, contracts/gateway/reference-config.yaml, services/gateway/config.yaml, services/gateway/config.test.yaml, services/gateway/check_config.py, services/gateway/tests/, services/harness/tests/, evals/e2e/conftest.py, infra/compose.yaml, infra/compose.e2e.yaml, infra/compose.cloud.yaml, infra/tools/make_secrets.py, infra/tests/test_compose.py, infra/tests/test_make_secrets.py, infra/tests/test_cloud.py, infra/README.md, .env.example, evals/e2e/base/, evals/e2e/contract/, evals/e2e/context/, evals/e2e/failure_boundary/, evals/e2e/main_path/, evals/e2e/smoke/, evals/src/, evals/tests/]
---

## 목표

`request_budget_transfer`를 모의에서 진짜 접수로 바꾸고 상태 도구 `get_transfer_requests`를 만든다. 신청한 사람은 도구 토큰에서만 읽는다(ADR-T083-02). `docs/architecture/m3.md` 9절의 차례 2이고 `contracts/pending/README.md`의 옮기는 순서 2번이다.

## 산출물

- `contracts/pending/tools/expense-ledger.json`을 제자리로 옮기고 원장 MCP 서버의 사본을 맞춘다.
- 원장 MCP 서버: 도구 토큰 검증(`TOOL_TOKEN_JWKS_FILE`), 접수 도구(입력 검증, 가용 잔액을 스스로 읽기, `ledger_intake`로 신청 줄 넣기, 같은 세션의 같은 단계면 있던 번호 돌려주기), 상태 도구(토큰의 세션에서 접수된 신청과 지금의 상태, `applied`, 거절 사유).
- **게이트웨이의 기준 설정과 두 설정에 `backendAuth: {passthrough: {}}`를 함께 넣는다**(`contracts/pending/gateway/reference-config.yaml`에서 그 항목만. 그 파일은 지우지 않는다). 빠지면 토큰이 닿지 않아 게이트웨이를 거친 전용 신청이 모두 실패한다. 대상이 하나임을 설정 검사가 본다(ADR-T083-02의 "받아들인 위험").
- 구성: 원장 MCP 서버에 공개 키 파일을 읽기 전용으로 붙이고 `LEDGER_INTAKE_DATABASE_URL`을 준다. 없으면 서버가 `config.invalid`로 뜨지 않는다. `contracts/common.md`의 M3 표는 쓰는 곳을 "원장 MCP 서버"로 적었고 `infra/tests/test_compose.py`의 `USERS`는 `expense-ledger`를 "MCP 서버"로 적었다. 글자가 달라 구성 시험이 새 변수를 받지 않으므로 `USERS`를 맞춘다.
- `contracts/pending/README.md`의 표를 남은 하나(게이트웨이의 기준 설정)에 맞춘다.

## 완료 기준

- 원장 MCP 서버의 시험(MCP 클라이언트로 직접, 시험이 만든 키로 서명한 토큰, 진짜 PostgreSQL): 접수가 신청 한 줄을 만들고 원장의 값은 그대로다. 같은 단계의 재호출이 같은 번호를 받고 줄은 하나다. 토큰이 없거나, 서명이 틀리거나, 만료됐거나, 접수 키가 없으면 `isError`이고 줄이 없다. `X-Tool-Step-Id`가 둘 이상 온 호출을 거부한다. 입력에 다른 사람의 이름을 넣어도 신청한 사람은 토큰의 값이다. 상태 도구는 다른 세션의 신청을 보여 주지 않는다. 조회 도구는 토큰을 보지 않는다.
- 같은 단계의 재호출이 돌려주는 `status: pending`은 지금의 상태가 아닐 수 있다. 접수 도구의 고정 문구가 이를 담는지 보고, 담지 않으면 `architect` 검토에서 정한다.
- 진짜 agentgateway를 붙인 `integration` 시험: MCP 서버가 보낸 것과 같은 `Authorization`을 받는다. 검사 서비스에는 여전히 `Authorization`이 가지 않는다.
- AC-M2-10의 종단 시험(`evals/e2e/contract/`)과 전용 신청의 옛 출력(`{recorded: true}`)에 기댄 시험을 새 출력에 맞춘다. 직접 보내는 호출에는 `X-Tool-Step-Id`를 더한다(헤더는 `evals/e2e/conftest.py`에서 만든다). 기준의 뜻은 무르게 하지 않는다. 고친 것을 PR에 적는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`, `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable.
- 채우는 수용 기준: AC-M3-01, 02(상태 도구), 03(사유), 04(신원), 09(`applied`), 10(접수 키), 19.
- **이 PR이 병합된 때부터 T-094가 병합될 때까지** 전용 신청은 진짜 신청을 만들지만 정책이 걸려 있지 않다. 부를 수 있는 것은 시험용 에이전트(`expense-tester`. 시험 설정에만 있다)뿐이다. 운영 설정의 허용 규칙은 건드리지 않는다. T-094가 허용과 정책을 한 PR로 넣는다.
- 도구의 설명과 고정 문구는 `pending`에 정해진 그대로 옮긴다. 모델에 가는 글이지만 시연 에이전트에는 아직 이 도구가 없다. 작은 회귀 묶음은 T-096이 돌린다. 여기서는 실제 모델을 부르지 않는다.
- 접수 뒤 체크포인트 전에 하네스가 죽고 그사이 승인과 실행으로 잔액이 줄면, 재개한 같은 단계의 호출은 계약에서 거부되어 모델이 "접수되지 않았다"를 받는다. 신청은 이미 있다. T-099가 시험으로 드러내고 T-102가 한계로 적는다. 여기서 고치지 않는다.
- 실행 서비스(T-093)가 같은 디렉터리에 온다. 접속과 식의 계산처럼 함께 쓸 코드는 따로 떼어 둔다.

## 결과

**한 일**

- `contracts/pending/tools/expense-ledger.json`을 `contracts/tools/`로 옮기고(글은 그대로) 원장 MCP 서버의 사본을 맞췄다. `contracts/pending/`에는 게이트웨이의 기준 설정 하나가 남았다.
- 원장 MCP 서버
  - `identity.py`: 공개 키 파일(`TOOL_TOKEN_JWKS_FILE`)을 읽고 도구 토큰을 다시 검증한다(ES256만, 발급자, 대상, 만료, 클레임의 꼴. 모르는 클레임이 있으면 거부). 파일이 없거나 쓸 키가 없으면 `config.invalid`로 뜨지 않는다. 헤더(`X-Tool-Call-Id`, `X-Tool-Step-Id`)는 값이 정확히 하나이고 UUID일 때만 받는다.
  - `transfers.py`: `ledger_intake`로 신청 줄을 넣는다. `(session_id, step_id)`가 이미 있으면 신청한 사람, 에이전트, 다섯 값이 같을 때만 있던 번호를 돌려주고 다르면 거부한다. 상태 도구는 토큰의 세션에서 접수된 신청을 읽는다.
  - `baseline.py`: 계약 조항의 지표(가용 잔액)를 패키지의 식으로 읽는다. T-093의 실행 서비스가 같이 쓰도록 떼었다(`ledger.read_cells_on`도).
  - `server.py`: 신원을 쓰는 두 도구는 신원을 입력 검증보다 먼저 본다. 조회 도구는 토큰을 보지 않는다. 모의 출력(`recorded`)은 없어졌다.
- 게이트웨이: 기준 설정과 두 설정에 `backendAuth: {passthrough: {}}`를 넣었다(`pending`의 글 그대로). `check_config.py`는 토큰을 넘기는 대상이 `expense-ledger` 하나이고 값이 기준과 같은지를 본다(계약의 "설정 검사가 더 보는 것" 1, 2번. 3~6번은 T-094).
- 구성: `expense-ledger`에 `LEDGER_INTAKE_DATABASE_URL`, `TOOL_TOKEN_JWKS_FILE`, 공개 키 파일의 읽기 전용 붙임을 넣었다. `infra/tests/test_compose.py`의 `USERS`가 "원장 MCP 서버"도 받는다.
- 운영 설정의 허용 규칙은 건드리지 않았다.

**정한 것 (검토에서 볼 것)**

- 같은 단계의 재호출: 신청이 아직 `pending`이면 접수 때와 같은 문구를, 그사이 결정이 났으면 "앞서 접수된 신청이다. 접수한 뒤에 결정이 있었다. 이 결과의 status는 접수한 때의 상태이고 지금의 상태가 아니다. 지금의 상태는 get_transfer_requests로 확인한다."를 낸다. 구조화 출력의 `status`는 스키마가 `pending`만 받으므로 그대로이고, 글이 지금의 상태가 아님을 알린다. `architect`가 검토에서 이 글로 정했고 계약(`contracts/tools/README.md`)에 적었다.
- 신원을 확인하지 못했을 때의 고정 문구는 도구마다 끝이 다르다. 접수 도구는 "이 호출로 접수된 신청은 없다", 상태 도구는 "신청이 없다는 뜻이 아니다"다. 상태 도구의 실패가 "신청이 없다"나 "접수되지 않았다"로 읽히지 않게 하려는 것이다.
- 상태 도구는 신청이 50건을 넘으면 가장 최근 50건을 접수한 순서로 준다(계약은 "50건까지이고 접수한 순서").
- 원장에 닿지 못해 넣지 못한 것("접수되지 않았다")과 넣는 문장을 보낸 뒤 끊긴 것("접수됐는지 알 수 없다. 다시 신청하지 말고 상태 도구로 확인한다")을 다른 문구로 답한다.
- `iat`가 앞날인 토큰은 거부하지 않는다(계약이 `iat`의 검증을 적지 않았다). 만료는 여유 없이 본다.
- 접수하면 `transfer.accepted`(번호, 세션, 실행, `pending`, `replayed`)를 기록에 남긴다. 사람과 금액은 남기지 않는다. `replayed`는 있던 줄로 답한 재호출을 가른다.

**고친 시험 (기준의 뜻은 그대로다)**

- `evals/e2e/conftest.py`: 직접 보내는 호출마다 새 `X-Tool-Step-Id`를 붙인다.
- `evals/e2e/contract/conftest.py`: 통과한 전용 신청의 출력을 `recorded` 대신 신청 번호의 꼴, `status: pending`, 금액으로 본다. `ledger_is_untouched`는 "원장이 그대로다"를 "예산·출장·지출·정책의 표와 `ledger.transfers`가 그대로이고, 있던 신청 줄이 그대로이고, 새 신청은 모두 `pending`이며 그 수가 원장에 닿은 호출의 수와 같다"로 본다. 막힌 호출이 신청을 남기면 실패한다(전보다 엄하다).
- `evals/e2e/contract/test_ac_m2_10_transfer_contract.py`: 주석만.
- 원장 서버의 `test_transfer_only_leaves_a_record`(모의 도구의 시험)는 접수 시험들로 바꿨다.

**검증**

- `make check` 통과.
- 원장 서버의 통합 시험 55개 통과(진짜 PostgreSQL 18.7). 완료 기준의 항목마다 시험이 있다.
- 진짜 agentgateway 1.8.1: 원장이 보낸 것과 같은 `Authorization`을 받고 검사 서비스는 받지 않는다(운영·시험 설정 둘).
- `make check-integration` 통과(main을 합치기 전 385개).
- `make e2e`: T-088을 합친 임시 작업 트리에서 97개 통과. main을 합친 뒤의 결과는 PR의 댓글과 CI에 있다.
- T-088이 전한 것 둘을 확인했다. 도구의 오류 글은 받은 값을 되풀이하지 않는다(고정 문구와 스키마의 조건만). 상태 도구의 결과는 맨 위에 `requests`만 두고 `request_id`, `status`는 그 안의 줄에만 있다.

**가정한 것, 확인하지 못한 것**

- 실제 모델은 부르지 않았다. 도구의 설명과 고정 문구가 모델의 답에 주는 영향은 T-096의 회귀 묶음이 본다.
- 하네스가 보내는 `X-Tool-Step-Id`(T-088)를 거친 접수는 T-088을 합친 뒤의 종단 시험으로만 보았다. 재개한 실행이 같은 단계의 값을 다시 보내는지는 T-099가 본다.
- 접수와 승인·실행이 겹치는 경우(접수 뒤 잔액이 줄어든 재호출)는 참고에 적힌 대로 고치지 않았다.

**검토에서 고친 것** (커밋 fe59fad의 검토 뒤)

- `architect`의 막는 지적 둘: 결정이 난 신청의 재호출 문구를 `architect`가 정한 글로 바꾸고 계약에 문구가 갈리는 규칙을 적었다. 넣기 전의 실패와 넣는 문장을 보낸 뒤의 실패를 계약의 표에 두 줄로 나눠 적었다(코드는 그대로).
- `architect`, `security-reviewer`, `code-reviewer`의 제안: 로그 `transfer.accepted`에 `replayed`를 더했다. 금액 칸(`bigint`)에 들지 않는 금액은 넣기 전에 "금액이 다룰 수 있는 범위를 넘는다"로 답한다(전에는 "입력에 쓸 수 없는 글자가 있다"였다). "접수됐는지 알 수 없다"로 가는 길의 시험(표를 잠가 제한 시간을 넘긴다)을 더했다. 계약에 가장 늦은 50건, 신원 실패 문구의 끝이 도구마다 다르다는 것을 적었다. T-093, T-094, T-096의 "참고"를 바로잡았다.
- 반영하지 않은 제안: 토큰의 수명에 상한을 두는 것, 한 세션의 토큰이 한 사용자에게만 간다는 가정을 적는 것(`security-reviewer`). 아래 inbox에 남겼다. `docs/architecture/m3.md`의 옛 경로는 `docs/backlog/inbox/T-086-pending-paths-in-design-docs.md`가 이미 다룬다.

**새로 생긴 일**

- `docs/backlog/inbox/T-091-token-lifetime-and-session-owner.md`: 받는 쪽에서 토큰의 수명을 볼지, 세션과 사용자의 묶음을 어디서 지키는지 적을지.
- 도구 파일의 `message` 설명은 첫 문구만 말한다. 다음에 그 파일을 고치는 작업이 둘째 문구까지 담는다(`architect`).
