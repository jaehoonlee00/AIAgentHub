---
id: T-119
title: CI의 통합 시험을 나눠 함께 돌리기
role: platform-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-117]
owns: [scripts/check-integration.sh, scripts/ci.py, scripts/tests/test_ci.py, .github/workflows/check.yml]
---

## 목표

CI의 `check-integration`은 PR 112에서 17분 1초 걸렸고 제한은 30분이다. 종단 시험을 셋으로 나눈 뒤로 CI에서 가장 오래 걸리는 작업이라 병합 하나의 시간이 여기서 정해진다. 단계 2의 구현 작업(T-105~T-108)이 통합 시험을 더 넣기 전에 나눈다. 제한을 넘으면 모든 병합이 막힌다.

## 산출물

- `check-integration`을 몇 몫으로 나눠 다른 실행기에서 함께 돌린다. 방법은 T-117의 `E2E_PART`를 따른다. 새 시험을 따로 등록하지 않아도 어느 한 몫에 들어야 한다.
- `infra/tests/test_compose.py`는 모듈에서 함께 쓰는 구성을 한 번 띄운다. 시험 하나씩 나누면 몫마다 구성을 다시 띄우므로 파일로 나누는 쪽을 먼저 본다.
- `scripts/ci.py`의 `HEAVY`와 그 시험을 새 이름에 맞춘다.
- 로컬의 `make check-integration`은 지금처럼 전부 돈다.

## 완료 기준

- 몫을 모두 합치면 나누기 전과 같은 시험이고 겹치지 않는다는 것을 시험이나 센 수로 보인다.
- 한 몫이 실패하거나 건너뛰거나 기록이 없으면 `python3 scripts/ci.py verify`가 통과로 읽지 않는다. 시험이 있다.
- 진짜 CI에서 가장 긴 몫의 시간을 결과에 적는다. 나누기 전보다 짧아야 한다. 목표는 10분 안이다. 넘으면 무엇이 오래 걸리는지 적는다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 단계 1의 검증(T-102, T-103)과 함께 돌아도 된다. 검증의 대상(`services/`, `contracts/`, `packages/`, `infra/`)과 시험의 내용을 고치지 않는다.
- T-085가 통합 시험을 묶음마다 PostgreSQL을 따로 띄워 셋으로 나누면 로컬에서 3분 반에 끝나는 것을 보았다.
- 작업 파일의 `status`가 `doing`이면 `owns`의 겹침 검사로 `check-basic`이 실패해 뒤의 작업이 돌지 않을 수 있다(T-117). CI를 돌리기 전에 `done`으로 바꾼다.

## 결과

(끝낼 때 채운다)
