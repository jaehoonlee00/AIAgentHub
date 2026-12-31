#!/bin/sh
# 단계 2의 구성으로 docker compose를 부른다. infra/tools/compose.sh와 쓰는 법이 같다.
# 비밀은 단계 1과 다른 디렉터리에 둔다. LOCAL_DIR로 바꾼다.
#
# expense-ledger와 expense-ledger-writer를 띄울 때는 --no-deps를 준다. 주지 않으면 migrate가 다시 돌아 원장의
# DB 비밀번호가 처음 값으로 돌아가고, 금고의 값으로는 붙지 못한다. 그렇게 됐으면 make up-stage2를 다시 부른다.
set -eu
export LOCAL_DIR="${LOCAL_DIR:-infra/.local/stage2}"
exec "$(dirname "$0")/compose.sh" -f infra/compose.stage2.yaml "$@"
