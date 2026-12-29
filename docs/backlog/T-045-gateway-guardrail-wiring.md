---
id: T-045
title: 게이트웨이에 검사를 걸고 검사 서비스를 구성에 넣기
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-036, T-042, T-044]
owns: [services/gateway/, contracts/gateway/, contracts/pending/gateway/, contracts/pending/README.md, infra/, .env.example, evals/e2e/smoke/test_controls.py, evals/e2e/failure_boundary/test_ac08_denied_tool.py]
---

## 목표

게이트웨이의 기준 설정에 `mcpGuardrails` 처리기를 넣고 검사 서비스 컨테이너를 구성에 더한다. 이 설정은 검사 서비스 없이는 모든 도구 호출을 막으므로, 기준 설정, 두 설정, 설정 검사, `infra/`의 컨테이너를 한 PR에서 넣는다(`docs/architecture/m2.md` 9절, `docs/03-workflow.md`의 "계약 먼저"). 새 도구가 원장 MCP 서버에 생긴 뒤여야 허용 규칙이 가리키는 도구가 있어서 T-042 뒤다.

## 산출물

- `contracts/pending/gateway/reference-config.yaml`을 `contracts/gateway/`로 옮기고(내용은 바꾸지 않는다) `services/gateway/`의 두 설정을 맞춘다. 운영 설정의 `expense-agent` 규칙에 `query_budget_metric`을 더하고, 시험 설정에 `expense-baseline`의 `allow` 한 줄을 더한다(`contracts/gateway/README.md`의 "설정에서 바뀌는 것").
- 설정 검사가 더 보는 것: 처리기가 하나이고 `remote`, `failClosed`, `tools/call: request`다. `requestHeaders.allowed`가 비지 않았고 `authorization`이 없다. 운영 설정의 어떤 규칙에도 `expense-baseline`이 없다. 시험 설정은 운영 설정에 정해진 두 줄을 더한 것이다.
- `infra/`의 구성(운영, 종단 시험, 클라우드)에 `contract-check` 컨테이너. 패키지와 게이트웨이의 설정 파일을 읽기 전용으로 붙이고, `runtime`이 닿지 않는 네트워크에 두고, 포트를 호스트에 열지 않는다. 판정 기록의 볼륨. 띄우는 순서는 `m2.md` 4절이다. `.env.example`과 새 환경 변수.
- `contracts/pending/`에 남은 것이 없으면 디렉터리를 지우고, 남았으면(T-043이 아직 끝나지 않았을 때) README의 표를 남은 것에 맞춘다. 병합 전에 `git grep contracts/pending`으로 남은 참조를 본다.

## 완료 기준

- 설정 검사의 단위 시험: 위 조건을 하나씩 어긴 설정이 각각 실패한다. 기준 설정까지 함께 바꿔도 막힌다.
- 진짜 agentgateway에 통과와 거부를 고정해 답하는 가짜 검사 서비스를 붙인 `integration` 시험: 통과면 MCP 서버에 닿고, 거부면 닿지 않고 감사 기록에 `mcpGuardrails rejected`가 남으며, 가짜 서비스를 내리면 계약이 없는 도구도 `guardrail check failed`로 막힌다. 검사 서비스가 받은 헤더에 `Authorization`이 없다.
- 전체를 띄워 확인한다: `runtime` 컨테이너에서 `contract-check`의 포트에 닿지 않는다. 시연 에이전트의 `request_budget_transfer`는 M1처럼 허용 목록에서 거부된다. `make e2e`(M1의 종단 시험)가 통과한다. 고치는 시험은 아래 둘뿐이다.
- M1의 종단 시험 둘(`evals/e2e/smoke/test_controls.py`, `evals/e2e/failure_boundary/test_ac08_denied_tool.py`)은 `expense-tester`의 토큰으로 전용 신청을 직접 보내고 원장 MCP 서버가 받은 호출을 센다. 검사가 걸리면 검사 서비스가 잔액을 물어 `query_budget_metric`이 하나 더 세어진다. 두 시험의 기대값을 그 조회까지 넣어 맞추고, 무엇을 왜 고쳤는지 PR에 적는다. 기준의 뜻(전용 신청이 한 번만 닿는다)은 무르게 하지 않는다.
- `make check`, `make check-integration`이 통과한다. `architect`, `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-10의 경계, AC-M2-15의 허용 한 줄, AC-M2-19(M1의 기준이 계속 통과).
- 이끄는 역할은 `backend-dev`이고 `infra/`의 구성은 `platform-dev`의 경로다. 한 PR이어야 해서 한 작업으로 묶었다. 구성 부분은 `platform-dev` 서브에이전트에게 맡겨도 된다.
- `packages/agent-defs/`는 고치지 않는다. 설정 검사는 정의의 도구가 허용 규칙 안에 있는지만 보므로(`check_config.py`의 `check_agent_defs`), 허용 규칙에 `query_budget_metric`을 먼저 넣어도 통과한다. 정의는 T-046이 고친다.
- `expense-baseline`의 정의는 T-051이 `evals/agent-defs/`에 만든다. 그 전에는 허용 한 줄만 있다.
- 감사 기록을 읽는 시험 도구(`evals/`)는 T-047이 고친다.

## 결과

(끝낼 때 채운다)
