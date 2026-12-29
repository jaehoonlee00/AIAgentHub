#!/bin/sh
# 이미지를 만들고 모두 띄운다. 비밀은 먼저 만들어 둔다(make up). 인자는 docker compose의 공통 옵션이다(-p, -f, --env-file).
# contract-check가 준비된 뒤에 gateway가, migrate가 끝난 뒤에 runtime과 expense-ledger가 뜬다. 실패하면 이유가 적힌 로그를 보여 주고 1로 끝난다.
#
# gateway와 contract-check는 부를 때마다 함께 새로 만든다. 다른 서비스는 이미지나 구성이 바뀐 것만 다시 만든다.
# 둘은 같은 설정 파일에서 allow 규칙을 읽는데, docker compose up은 붙인 파일의 내용이 바뀐 것을 변경으로 보지
# 않는다. 그대로 두면 바꿔치기된 설정 파일을 한쪽만 새로 보아 규칙이 갈린다(ADR-T045-01).
# 새로 만드는 동안에는 도구 호출이 닿지 않는다.
set -eu
compose="$(dirname "$0")/compose.sh"
config=/etc/agentgateway/config.yaml

"$compose" "$@" build

# gateway를 먼저 멈춘다. 옛 규칙의 gateway가 새 규칙의 contract-check에 묻는 순간을 만들지 않으려는 것이다.
# 이미지를 만든 뒤에 하므로, 만들다 실패하면 떠 있던 둘은 그대로다. 처음 띄울 때는 지울 것이 없어 지나간다.
"$compose" "$@" stop gateway
"$compose" "$@" rm --stop --force gateway contract-check

started=1
if ! "$compose" "$@" up --detach --wait; then
  started=
  echo "띄우지 못했다. 아래는 로그의 끝부분이다. config.invalid가 있으면 그 variable이 없거나 틀린 변수다." >&2
  "$compose" "$@" logs --tail 20 migrate expense-ledger contract-check gateway runtime >&2 || true
fi

# 둘을 만드는 사이에 파일이 바꿔치기되면 서로 다른 파일을 붙들고 뜬다. 두 컨테이너가 보는 파일의 내용을 견준다.
# 띄우지 못한 때에도 견준다. 다른 서비스 때문에 실패했어도 둘은 떠 있을 수 있다. 읽지 못하면 다르다고 본다.
seen_by_check=$("$compose" "$@" exec -T contract-check sha256sum "$config") || seen_by_check=
seen_by_gateway=$("$compose" "$@" exec -T gateway sha256sum "$config") || seen_by_gateway=
if [ -z "$seen_by_check" ] || [ "$seen_by_check" != "$seen_by_gateway" ]; then
  "$compose" "$@" stop gateway || true
  echo "gateway와 contract-check가 같은 내용의 설정 파일을 보고 있는지 확인하지 못했다. gateway를 멈췄다." >&2
  echo "띄우는 동안 설정 파일이 바뀌었으면 같은 명령을 다시 부른다. gateway만 손으로 띄우지 않는다." >&2
  exit 1
fi
[ -n "$started" ] || exit 1
