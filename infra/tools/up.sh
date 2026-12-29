#!/bin/sh
# 이미지를 만들고 모두 띄운다. 비밀은 먼저 만들어 둔다(make up). 인자는 docker compose의 공통 옵션이다(-p, -f, --env-file).
# contract-check가 준비된 뒤에 gateway가, migrate가 끝난 뒤에 runtime과 expense-ledger가 뜬다. 실패하면 이유가 적힌 로그를 보여 주고 1로 끝난다.
set -eu
compose="$(dirname "$0")/compose.sh"

"$compose" "$@" build
if ! "$compose" "$@" up --detach --wait; then
  echo "띄우지 못했다. 아래는 로그의 끝부분이다. config.invalid가 있으면 그 variable이 없거나 틀린 변수다." >&2
  "$compose" "$@" logs --tail 20 migrate expense-ledger contract-check gateway runtime >&2 || true
  exit 1
fi
