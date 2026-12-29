---
id: T-066
title: 주소가 바뀐 원장과 검사 서비스를 게이트웨이가 바로 따라가게 하기
role: backend-dev
status: doing
phase: 5
milestone: M2
depends_on: [T-045, T-047]
owns: [services/gateway/config.yaml, services/gateway/config.test.yaml, services/gateway/check_config.py, services/gateway/tests/test_check_config.py, contracts/gateway/reference-config.yaml, contracts/gateway/README.md, evals/e2e/conftest.py, evals/e2e/failure_boundary/test_gateway_follows_addresses.py, evals/README.md, docs/decisions/ADR-T066-01-gateway-resolves-names-every-time.md]
---

## 목표

PR 70의 CI에서 종단 시험이 패키지를 읽는 세 서비스를 다시 띄운 뒤 게이트웨이가 5분 30초 동안 원장에 연결하지 못했고(`Connect: Connection refused`) 시험 열일곱 개가 함께 실패했다. 원인을 재현하거나 기록으로 확인하고, 기다리거나 다시 시도하는 것으로 덮지 않고 원인이 있는 곳을 고친다. 조정자가 시작한 작업이고 번호도 이 작업이 붙였다(작업 파일이 없던 일).

## 산출물

- 원인의 확인과 그 기록
- 원인이 있는 곳의 수정, 그리고 다시 생기면 잡는 시험

## 완료 기준

- 같은 고장을 일부러 만들 수 있고, 고치기 전에는 실패하고 고친 뒤에는 통과하는 시험이 있다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `code-reviewer`, `security-reviewer`(도구 경계), `architect`(`contracts/`) 검토를 받았다.

## 결과

(끝낼 때 채운다)
