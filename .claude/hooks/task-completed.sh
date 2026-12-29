#!/usr/bin/env bash
# 로컬 세션에서 작업을 완료로 표시하기 전에 검사를 돌린다.
# 실패하면 종료 코드 2로 완료를 막고 이유를 에이전트에게 돌려준다.
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
[ -x scripts/check.sh ] || exit 0

out=$(./scripts/check.sh 2>&1)
code=$?
if [ "$code" -ne 0 ]; then
  {
    echo "make check가 실패했다. 고친 뒤 다시 완료로 표시한다."
    echo "$out" | tail -n 40
  } >&2
  exit 2
fi
exit 0
