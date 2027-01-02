---
id: T-135
title: 승인 창구의 처리 기록 조회
role: backend-dev
status: todo
phase: 4
milestone: M4
depends_on: [T-133]
owns: [services/approvals/]
---

## 목표

신청 한 건의 기록 넷을 이어 다섯 단계로 주는 조회 `GET /v1/transfer-requests/{번호}/trail`을 만든다. 약속은 `contracts/approvals/README.md`의 "처리 기록의 조회"와 `openapi.yaml`의 `Trail`, 까닭은 `docs/decisions/ADR-T128-03-trail-served-by-approval-desk.md`다.

## 산출물

- 조회. 차례(인증, 형식, 신청 읽기, 정책의 `view`, 기록 셋 읽기)와 잇는 규칙은 계약대로다.
- 의존성을 더하지 않는다. `uv.lock`은 함께 돌 수 있는 T-131의 것이다. 기록의 줄은 지금의 `ledger.py`처럼 pydantic으로 보고, 그것이 계약의 스키마와 맞는지는 시험이 견준다.
- 변수 `TRAIL_AUDIT_LOG_PATH`, `TRAIL_DECISION_LOG_PATH`. 없어도 뜨고 승인과 거절은 그대로 된다.
- **실행 서비스의 답에 선택 항목 `finished_at`이 와도 받는다.** 지금은 모르는 항목이 든 답을 거부한다. 이것이 병합된 뒤에야 T-140이 싣는다. 없는 답도 그대로 받는다.
- PR 137의 남은 제안: `services/approvals/`의 `identity.py`에서 `iat`를 견주는 식(T-134와 같다).

## 완료 기준

- 없는 번호와 볼 수 없는 번호의 답이 본문과 헤더까지 바이트로 같고, 로그로도 가려지지 않는다. 정책이 답하지 못하면 둘 다 503이다.
- 기록 하나를 읽지 못하거나, 맞는 줄이 없거나 둘 이상이면 그 단계만 `not_found`다. 조회가 도는 동안과 조회가 실패한 동안에도 승인과 거절이 된다.
- 기록에서 온 값 가운데 계약에 적힌 항목만 답에 있다.
- 기록의 파일을 64MiB로 만들어 걸리는 시간을 재고 "결과"에 적는다. 5초를 넘으면 넘긴 단계만 `not_found`이고 스레드가 스스로 멈춘다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `security-reviewer`와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-08, 09, 11.
- 시험은 가짜 OPA, 가짜 실행 서비스, 임시 디렉터리의 기록으로 한다. 볼륨과 읽는 그룹은 T-141이 붙인다.

## 결과

(끝낼 때 적는다)
