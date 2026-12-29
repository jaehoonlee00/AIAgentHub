#!/usr/bin/env bash
# 코드 검사: 린트, 형식, 타입, 계약, 테스트. make check가 부른다.
# integration과 e2e 표시가 붙은 시험은 빼고 돈다(pyproject.toml).
# 저장소 전체를 훑으므로 새 파이썬 모듈은 따로 등록하지 않아도 검사된다.
# 처음 돌릴 때만 uv.lock에 고정된 개발 도구를 내려받는다. 검사 자체는 외부 서비스를 부르지 않는다.
set -uo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null; then
  echo "uv가 없다. 설치한 뒤 다시 돌린다: https://docs.astral.sh/uv/" >&2
  exit 1
fi

uv sync --locked --all-packages --quiet || exit 1

fail=0
run() {
  echo "-- $*"
  uv run --no-sync "$@" || fail=1
}

run ruff check .
run ruff format --check .
run ty check
run python scripts/check_contracts.py
# 컨텍스트 패키지(packages/context)의 검사. 규칙은 contracts/context/README.md의 "검사"에 있다.
run python -m aiagenthub_context check
run pytest -q

exit "$fail"
