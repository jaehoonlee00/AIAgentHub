#!/usr/bin/env bash
# 종단 시험을 돌린다. make e2e가 부른다. 인자는 pytest에 넘긴다(예: scripts/e2e.sh evals/e2e/smoke).
# E2E_PART=2/4이면 넷으로 나눈 것 가운데 둘째 몫만 돌린다. CI가 이렇게 나눠 함께 돌린다.
# 띄우고 내리는 일은 evals/e2e/conftest.py가 한다. 실패하면 서비스 로그가 infra/.local/e2e-logs/에 남는다.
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
[ $# -gt 0 ] || set -- evals/e2e
exec uv run --no-sync pytest -q -m e2e --durations=5 "$@"
