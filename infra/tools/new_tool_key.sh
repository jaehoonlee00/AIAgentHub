#!/bin/sh
# 도구 토큰의 서명 키를 새 이름(kid)으로 다시 만들고, 키를 읽는 셋을 함께 새로 띄운다.
#
#   infra/tools/new_tool_key.sh make up                       띄울 때 쓴 명령을 그대로 뒤에 적는다
#   infra/tools/new_tool_key.sh --stage2 make up-stage2       단계 2의 구성
#
# runtime(개인 키), gateway와 expense-ledger(공개 키)는 키를 시작할 때 한 번 읽는다. 먼저 셋을 지우고 키를 바꾼 뒤
# 띄운다. 그래서 옛 키를 쥔 것과 새 키를 쥔 것이 함께 도는 때가 없다. 돌던 실행은 중단되고, 재개하면 새 키의
# 토큰으로 이어진다. 약속은 contracts/gateway/README.md의 "도구 토큰의 키를 다시 만들 때"에 있다.
set -eu
cd "$(dirname "$0")/../.."
compose=infra/tools/compose.sh
option=
if [ "${1:-}" = --stage2 ]; then
  compose=infra/tools/stage2.sh
  option=--stage2
  shift
fi
if [ $# -eq 0 ]; then
  sed -n '4,5p' "$0" >&2
  exit 2
fi
"$compose" rm --stop --force runtime gateway expense-ledger
# shellcheck disable=SC2086
uv run --locked --quiet python infra/tools/make_secrets.py $option --new-tool-key ${LOCAL_DIR:-}
exec "$@"
