#!/usr/bin/env bash
# 병합 전에 돌리는 검사. 로컬과 CI가 같은 것을 돌린다.
set -uo pipefail
cd "$(dirname "$0")/.."

fail=0

echo "== 키트 구조 검사"
python3 scripts/validate_kit.py || fail=1

echo "== 코드 검사"
if [ -x scripts/code-checks.sh ]; then
  ./scripts/code-checks.sh || fail=1
else
  echo "경고: 코드 검사가 아직 없다(scripts/code-checks.sh). T-001에서 만든다."
fi

if [ "$fail" -ne 0 ]; then
  echo "== 결과: 실패"
else
  echo "== 결과: 통과"
fi
exit "$fail"
