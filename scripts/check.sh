#!/usr/bin/env bash
# 외부 구성요소 없이 도는 검사. 로컬과 CI가 같은 것을 돌린다.
set -uo pipefail
cd "$(dirname "$0")/.."

fail=0

echo "== 키트 구조 검사"
python3 scripts/validate_kit.py || fail=1

echo "== 코드 검사"
./scripts/code-checks.sh || fail=1

if [ "$fail" -ne 0 ]; then
  echo "== 결과: 실패"
else
  echo "== 결과: 통과"
fi
exit "$fail"
