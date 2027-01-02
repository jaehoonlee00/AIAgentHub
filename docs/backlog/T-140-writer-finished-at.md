---
id: T-140
title: 실행 서비스의 답에 실행한 시각
role: backend-dev
status: done
phase: 4
milestone: M4
depends_on: [T-135]
owns: [services/mcp-servers/expense-ledger/]
---

## 목표

처리 기록의 실행 단계에 시각이 나오게, 실행 서비스가 신청 줄의 `finished_at`을 답에 싣는다. 계약에는 선택 항목으로 이미 있다(`contracts/approvals/openapi.yaml`의 신청).

## 산출물

- 신청을 주는 답에 `finished_at`. 끝나지 않은 신청에는 계약이 정한 대로다.
- `tests/test_writer_units.py`가 이 열을 "답에 싣지 않는 열"로 보던 것을 고친다.
- PR 137의 남은 제안: `src/expense_ledger/identity.py`에서 `iat`를 견주는 식(T-134와 같다).

## 완료 기준

- **T-135가 `main`에 있다.** 그 앞의 승인 창구는 모르는 항목이 든 답을 거부해 승인과 목록이 모두 멈춘다.
- DB의 표와 권한을 바꾸지 않았다. 상태 도구가 모델에게 주는 결과가 바뀌지 않았다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `security-reviewer`(`identity.py`)와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-08. 작은 작업이다. T-144 전에만 병합되면 된다.

## 결과

실행 서비스가 신청을 주는 답마다 `finished_at`을 싣는다. 실행됨과 실행 실패에는 신청 줄의 값이, 그 밖의 상태에는 null이 간다. 계약, DB의 표와 권한은 고치지 않았다.

- 답은 한 벌의 열 목록(`writer/store.py`)에서 나와서 하나 읽기, 목록, 승인, 거절이 모두 같이 바뀐다. 상태 도구(`get_transfer_requests`)는 다른 문장(`transfers.py`)으로 읽어 모델에게 가는 결과가 그대로다.
- 시험이 진짜 PostgreSQL에서 본다: 실행된 신청의 값이 신청 줄의 `finished_at`, 전용 줄의 `executed_at`과 같다. 실행 실패에도 값이 있다. 대기, 승인됨(실행하다 끊긴 사이), 거절에는 null이다. 그 답을 승인 창구의 검사(`TransferRequest`)가 받는다.
- `identity.py`의 `iat`를 `iat > time.time() + 60`의 꼴로 바꿨다. 10의 400제곱인 `iat`가 `OverflowError`가 아니라 `token_lifetime` 거부다. 받는 토큰의 범위는 그대로다.
