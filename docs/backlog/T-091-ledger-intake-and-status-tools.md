---
id: T-091
title: 원장 MCP 서버의 접수 도구와 상태 도구, 도구 토큰 검증, 게이트웨이의 토큰 넘기기
role: backend-dev
status: todo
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

(끝낼 때 채운다)
