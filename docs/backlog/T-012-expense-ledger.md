---
id: T-012
title: 지출 원장 MCP 서버
role: backend-dev
status: todo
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

(끝낼 때 채운다)
