# CI의 통합 시험도 나눠 돌리기

- 제안한 작업: T-117
- 필요한 역할: platform-dev
- 고칠 경로: scripts/check-integration.sh, .github/workflows/check.yml, scripts/ci.py, scripts/tests/test_ci.py

## 무엇이 왜 필요한가

CI의 `check-integration`이 T-097(PR 112)에서 17분 1초 걸렸고 제한은 20분이었다. T-117이 제한만 30분으로 늘렸다. 종단 시험을 셋으로 나눈 뒤로는 이것이 CI에서 가장 오래 걸리는 작업이라, CI 전체의 시간도 여기서 정해진다. 단계 2의 작업(T-105~T-108)이 통합 시험을 더 넣는다.

T-085가 통합 시험을 묶음마다 PostgreSQL을 따로 띄워 셋으로 나누면 로컬에서 3분 반에 끝나는 것을 보았다. CI에서는 묶음마다 다른 컴퓨터를 쓰므로 T-117의 `E2E_PART`와 같은 방법을 쓸 수 있다. 다만 `infra/tests/test_compose.py`는 모듈에서 함께 쓰는 구성을 한 번 띄우므로, 시험 하나씩이 아니라 파일로 나눠야 할 수 있다.

## 이것이 없으면

당장 막히는 작업은 없다. 지금보다 13분쯤 늘면 새 제한에 걸려 모든 병합이 막힌다.
