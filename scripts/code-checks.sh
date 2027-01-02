#!/usr/bin/env bash
# 코드 검사: 린트, 형식, 타입, 계약, 테스트. make check가 부른다.
# integration과 e2e 표시가 붙은 시험은 빼고 돈다(pyproject.toml).
# 저장소 전체를 훑으므로 새 파이썬 모듈은 따로 등록하지 않아도 검사된다.
# 콘솔의 화면(apps/console/web)만 파이썬이 아니라 Node로 검사한다. Node가 없으면 실패한다.
# 처음 돌릴 때만 uv.lock과 package-lock.json에 고정된 것과 OPA 실행 파일(scripts/opa.env)을 내려받는다. 검사 자체는 외부 서비스를 부르지 않는다.
set -uo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null; then
  echo "uv가 없다. 설치한 뒤 다시 돌린다: https://docs.astral.sh/uv/" >&2
  exit 1
fi

uv sync --locked --all-packages --quiet || exit 1

# 정책의 시험(opa test)에 쓰는 OPA 실행 파일. 받지 못하면 건너뛰지 않고 실패한다.
OPA_BIN=$(./scripts/fetch-opa.sh) || exit 1
export OPA_BIN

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
# 정책 패키지(packages/policy)의 검사. 규칙은 contracts/policy/README.md의 "검사"에 있다. opa test도 여기서 돈다.
run python scripts/check_policy.py
run pytest -q
# 콘솔의 화면: 꾸러미의 라이선스, 형 검사, 린트, 단위 시험, 만들기
echo "-- scripts/check-console-web.sh"
./scripts/check-console-web.sh || fail=1

exit "$fail"
