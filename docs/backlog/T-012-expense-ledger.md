---
id: T-012
title: 지출 원장 MCP 서버
role: backend-dev
status: done
phase: 4
milestone: M1
depends_on: [T-006]
owns: [services/mcp-servers/expense-ledger/]
---

## 목표

예산과 지출을 조회하고 규정을 대조하는 MCP 서버를 만든다. 금액 계산은 모두 여기서 끝낸다.

## 산출물

- `contracts/tools/expense-ledger.json`의 도구 넷. `request_budget_transfer`는 불렸다는 기록만 남기는 모의 도구다.
- Streamable HTTP, 경로 `/mcp`, 포트 9101. 실행 명령은 `python -m expense_ledger`.
- 입력을 검증하기 전에 남기는 `tool.received` 로그와 `contracts/common.md`의 로깅.
- 시험용 지연 `TEST_DELAY_TOOL`, `TEST_DELAY_SECONDS`.

## 완료 기준

- 서버가 알리는 도구의 이름과 입력 항목이 계약과 같고, 결과의 `structuredContent`가 `outputSchema`에 맞는 시험이 있다.
- `integration` 시험에서 `contracts/db/ledger.sql`에 PRD 4.4절의 자료를 넣고 확인한다. 영업1팀의 네 금액, TR-103의 2,700,000원, TR-102의 초과액 150,000원, 영업2팀의 잔액 3,900,000원이 나온다. 다른 분기나 비목의 자료가 섞이지 않는다.
- 없는 부서는 `found: false`이고 금액이 없다. 예산만 있고 지출이 없으면 `found: true`에 합계 0이다.
- 정의에 없는 입력 항목은 `isError`로 거부되고, 그때도 `tool.received`가 한 줄 남는다.
- `TEST_DELAY_TOOL`의 도구만 `tool.received`를 남긴 뒤에 미루고, 변수가 없으면 미루지 않는다.
- DB에 닿지 못할 때의 오류 글에 접속 정보와 SQL이 없다.
- `security-reviewer` 검토를 받았다. `make check`와 `make check-integration`이 통과한다.

## 참고

- 채우는 수용 기준: AC-05, AC-06, AC-14. 지연 기능은 AC-09에 쓴다.
- `db/`(T-010)를 기다리지 않는다. 시험 자료는 이 모듈의 시험 안에 둔다.

## 결과

- `services/mcp-servers/expense-ledger/`에 도구 넷과 시험을 만들었다. 금액 계산은 `ledger.py`의 순수 함수이고, 자료는 읽기 전용 트랜잭션 하나에서 읽는다.
- 패키지의 `tools.json`은 `contracts/tools/expense-ledger.json`의 사본이다. 컨테이너에 `contracts/`가 없어도 돌게 하려는 것이다. 계약을 고치면 함께 고친다. 다르면 `make check`가 실패한다.
- 실행 주소의 약속이 계약에 없어 PR 17로 먼저 정했다. 기본은 `127.0.0.1:9101`이고 컨테이너에서는 `--host 0.0.0.0`을 붙인다. 루프백으로 뜨면 MCP SDK가 `Host: expense-ledger:9101`을 421로 거부한다. T-009와 T-017의 Compose 명령에 이 인자가 있어야 한다.
- DB에 닿지 못해도 서버는 뜬다. 조회는 최대 15초 뒤에 `isError`로 끝나고 `tool.failed` 로그가 남는다. 정의에 없는 도구 이름은 `tool.received`에 `unknown`으로 남는다.
- 검증: 완료 기준을 `integration` 시험으로 확인했다. 새 방식과 옛 방식의 MCP 연결을 모두 본다. 손으로는 실제 agentgateway(운영 설정)를 거친 호출의 감사 기록 수와 `tool.received` 수가 같은 것, 표가 잠겨 있을 때 15초에 `isError`로 끝나고 이어서 회복하는 것을 확인했다.
- 확인하지 못한 것: T-010의 마이그레이션과 시드로 만든 DB, Compose로 띄운 것(T-017), 실제 모델(T-020, T-022).
