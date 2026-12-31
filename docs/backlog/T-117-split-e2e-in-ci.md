---
id: T-117
title: CI의 종단 시험을 셋으로 나눠 함께 돌리기
role: platform-dev
status: doing
phase: 5
milestone: M3
depends_on: [T-097]
owns: [.github/workflows/check.yml, scripts/ci.py, scripts/tests/test_ci.py, scripts/e2e.sh, evals/e2e/conftest.py, evals/src/aiagenthub_evals/parts.py, evals/tests/test_parts.py, infra/README.md]
---

## 목표

CI의 종단 시험이 T-097(PR 112)에서 23분 36초 걸렸고 제한은 30분이다. T-098, T-099, T-100이 시험을 더 넣으면 제한을 넘어 병합이 모두 막힐 수 있다. 셋보다 먼저, 셋이 들어온 뒤에도 여유가 있게 줄인다.

## 산출물

- 종단 시험을 셋으로 나눠 함께 돌리는 CI. 새 시험을 등록하지 않아도 어느 한 몫에 든다.
- 나눈 작업을 하나씩 확인하는 `scripts/ci.py verify`.

## 완료 기준

- 모든 시험이 정확히 한 몫에 든다. CI에서 몫마다 통과한 수의 합이 전체의 수와 같다.
- 규칙 세트와 저장소 설정을 바꾸지 않는다. 필수 검사 `check`의 이름이 그대로 채워진다.
- 나눈 작업 하나가 실패하면 `check`가 실패하고 `verify`가 1로 끝나는 것을 진짜 CI에서 본다.
- CI는 여전히 병합 직전에 한 번만 돈다(ADR-T070-01).
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 결과

(끝낼 때 채운다)
