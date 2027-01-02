#!/usr/bin/env bash
# 종단 시험을 돌린다. make e2e가 부른다. 인자는 pytest에 넘긴다(예: scripts/e2e.sh evals/e2e/smoke).
# 단계 1의 구성에서 모두 돌린 뒤, 단계 2의 구성(Keycloak의 로그인과 금고)에서 그 구성을 보는 것을 돌린다.
# E2E_STAGE로 하나만 고른다. 1은 앞의 것, 2-own은 뒤의 것이고 2는 거의 모든 시험을 단계 2의 구성에서 돌린다.
# E2E_PART=2/5이면 다섯으로 나눈 것 가운데 둘째 몫만 돌린다. CI가 이렇게 나눠 함께 돌린다.
# 띄우고 내리는 일은 evals/e2e/conftest.py가 한다. 실패하면 서비스 로그와 화면의 그림이 infra/.local/e2e-logs/에 남는다.
set -euo pipefail
cd "$(dirname "$0")/.."

for command in uv docker; do
  if ! command -v "$command" >/dev/null; then
    echo "$command이(가) 없다" >&2
    exit 1
  fi
done
if ! docker info >/dev/null 2>&1; then
  echo "Docker 데몬에 접속할 수 없다. 클라우드 세션에서는 root로 dockerd를 백그라운드에서 띄운다." >&2
  exit 1
fi

uv sync --locked --all-packages --quiet
chosen=$#
[ $# -gt 0 ] || set -- evals/e2e
rm -rf infra/.local/e2e-logs

result=5
for stage in ${E2E_STAGE:-1 2-own}; do
  echo "종단 시험: E2E_STAGE=$stage"
  code=0
  E2E_STAGE=$stage uv run --no-sync pytest -q -m e2e --durations=5 "$@" || code=$?
  # 5는 고른 시험이 없다는 뜻이다. 한 구성에만 시험이 있는 경로를 줄 수 있다. 둘 다 없으면 실패다.
  # 경로를 주지 않았으면(CI) 한 구성만 비어도 실패다. 그 구성의 시험이 통째로 빠진 것이다.
  if [ "$code" -eq 5 ] && [ "$chosen" -eq 0 ]; then exit 5; fi
  if [ "$code" -ne 5 ] && { [ "$result" -eq 5 ] || [ "$result" -eq 0 ]; }; then result=$code; fi
done
exit "$result"
