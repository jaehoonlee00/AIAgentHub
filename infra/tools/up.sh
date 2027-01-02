#!/bin/sh
# 이미지를 만들고 모두 띄운다. 비밀은 먼저 만들어 둔다(make up). 인자는 docker compose의 공통 옵션이다(-p, -f, --env-file).
# 맨 앞에 --stage2를 주면 단계 2의 구성을 띄운다(make up-stage2). 달라지는 것은 아래의 start에 있다.
# contract-check가 준비된 뒤에 gateway가, migrate가 끝난 뒤에 runtime, expense-ledger, expense-ledger-writer가 뜬다. 실패하면 이유가 적힌 로그를 보여 주고 1로 끝난다.
#
# gateway, contract-check, opa는 부를 때마다 함께 새로 만든다. 다른 서비스는 이미지나 구성이 바뀐 것만 다시 만든다.
# 앞의 둘은 같은 설정 파일에서 allow 규칙을 읽는데, docker compose up은 붙인 파일의 내용이 바뀐 것을 변경으로 보지
# 않는다. 그대로 두면 바꿔치기된 설정 파일을 한쪽만 새로 보아 규칙이 갈린다(ADR-T045-01).
# opa도 같은 까닭이다. 정책과 자료를 시작할 때 한 번 읽으므로, 두면 한도를 낮추거나 사람을 뺀 변경이 쓰이지 않는다.
# 새로 만드는 동안에는 도구 호출이 닿지 않고, 승인 창구의 요청은 503으로 끝난다.
#
# 컨텍스트 패키지도 붙인 파일이라, 고친 뒤 부르면 새로 만든 contract-check만 새 판을 읽는다. 띄운 뒤에
# runtime, expense-ledger, expense-ledger-writer가 읽은 판을 견줘 다른 것을 다시 시작한다.
set -eu
tools=$(dirname "$0")
compose="$tools/compose.sh"
stage2=
if [ "${1:-}" = --stage2 ]; then
  stage2=1
  compose="$tools/stage2.sh"
  shift
fi
config=/etc/agentgateway/config.yaml

# 볼륨은 프로젝트 이름으로만 나뉜다. 단계 2를 단계 1의 이름으로 띄우면 확인하지 않은 이름의 세션과 신청이 든 DB를
# 이어 써서, 같은 이름으로 로그인한 사람이 그것의 주인이 된다(contracts/identity/README.md의 "방식"). 이름은 -p,
# COMPOSE_PROJECT_NAME, .env 어디서나 올 수 있어 Compose가 정한 것을 본다. 아무것도 만들거나 지우기 전에 한다.
# 구성에는 비밀이 들어 있다. 이름만 꺼내고 나머지는 버린다.
if [ -n "$stage2" ]; then
  name=$("$compose" "$@" config | sed -n 's/^name: //p')
  case "$name" in
    "")
      echo "구성을 읽지 못해 띄우지 않는다. 비밀이 없으면 make up-stage2로 부른다." >&2
      exit 1
      ;;
    aiagenthub)
      echo "단계 2를 단계 1의 프로젝트 이름(aiagenthub)으로 띄우지 않는다. 단계 1의 DB를 이어 쓰게 된다." >&2
      echo "COMPOSE_PROJECT_NAME을 셸과 .env에서 뺀다. .env는 두 단계가 함께 읽는다. 다른 이름은 -p로 준다." >&2
      exit 1
      ;;
  esac
fi

"$compose" "$@" build

# gateway를 먼저 멈춘다. 옛 규칙의 gateway가 새 규칙의 contract-check에 묻는 순간을 만들지 않으려는 것이다.
# 이미지를 만든 뒤에 하므로, 만들다 실패하면 떠 있던 셋은 그대로다. 처음 띄울 때는 지울 것이 없어 지나간다.
"$compose" "$@" stop gateway
# keycloak도 영역의 파일을 뜰 때 한 번 읽는다. openbao는 새로 만들어 빈 금고에서 준비를 시작한다. 쌓인 토큰이 남지 않는다.
# 새 keycloak은 서명 키도 새것이다. runtime과 approvals는 키를 담아 두고 모르는 키는 60초에 한 번만 다시 읽어서,
# 그대로 두면 띄운 뒤에도 맞는 로그인이 401로 거부될 수 있다(contracts/identity/README.md). 함께 새로 만든다.
# 콘솔이 메모리에 든 로그인도 옛 keycloak의 것이라 함께 비운다. 콘솔은 넘긴 승인의 답을 기다린 뒤에 멈춘다.
"$compose" "$@" rm --stop --force gateway contract-check opa ${stage2:+keycloak openbao runtime approvals console}

# 단계 2에서는 원장의 두 서비스를 맨 뒤에 띄운다. migrate가 돌 때마다 원장의 DB 비밀번호를 처음 값으로 되돌리므로,
# 그 뒤에 금고가 바꾸고 토큰을 써 둔 다음이라야 두 서비스가 붙는다. --no-deps가 없으면 migrate가 또 돈다.
# 두 서비스는 떠 있었어도 새로 만든다. 준비하는 동안 DB에 닿지 못한 실행 서비스는 unhealthy가 되어 있고,
# up --wait는 다음 상태 확인을 기다리지 않고 그것을 실패로 본다. 옛 비밀번호로 맺은 접속도 이때 끊긴다.
# if 안에서 부르면 set -e가 듣지 않는다. 그래서 &&로 잇는다.
start() {
  if [ -z "$stage2" ]; then
    "$compose" "$@" up --detach --wait
    return
  fi
  services=$("$compose" "$@" config --services) &&
    others=$(printf '%s\n' "$services" | grep -vx -e expense-ledger -e expense-ledger-writer -e migrate) &&
    # shellcheck disable=SC2086
    "$compose" "$@" up --detach --wait $others &&
    { "$tools/vault.sh" prepare "$@" || {
      # migrate는 돌았고 금고가 비밀번호를 다 바꾸지 못했다.
      echo "금고를 준비하지 못했다. 원장의 DB가 secrets.env의 처음 비밀번호를 아직 받을 수 있다. 다시 부르거나 내린다." >&2
      false
    }; } &&
    "$compose" "$@" up --detach --wait --no-deps --force-recreate expense-ledger expense-ledger-writer
}

started=1
if ! start "$@"; then
  started=
  echo "띄우지 못했다. 아래는 로그의 끝부분이다. config.invalid가 있으면 그 variable이 없거나 틀린 변수다." >&2
  "$compose" "$@" logs --tail 20 migrate expense-ledger expense-ledger-writer opa contract-check gateway approvals runtime \
    ${stage2:+keycloak openbao console api-hop} >&2 || true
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

# 서비스가 마지막으로 시작할 때 읽은 패키지와 판. 서비스는 읽은 것마다 context.loaded를 적고
# 그 뒤에 service.started를 적는다(contracts/context/README.md).
loaded() {
  "$compose" "$@" | awk '
    /"event": *"context.loaded"/ {
      match($0, /"package": *"[^"]*"/); name = substr($0, RSTART, RLENGTH)
      match($0, /"version": *"[^"]*"/); seen = seen name " " substr($0, RSTART, RLENGTH) ";"
    }
    /"event": *"service.started"/ { last = seen; seen = "" }
    END { print last }'
}

# contract-check는 방금 만들었으므로 지금의 파일을 읽었다. 그것과 다른 서비스의 이름을 적는다.
outdated() {
  current=$(loaded "$@" logs --no-log-prefix --no-color contract-check)
  for service in expense-ledger expense-ledger-writer runtime; do
    seen=$(loaded "$@" logs --no-log-prefix --no-color "$service")
    if [ -z "$current" ] || [ "$seen" != "$current" ]; then echo "$service"; fi
  done
}

old=$(outdated "$@")
if [ -n "$old" ]; then
  echo "읽은 컨텍스트 패키지의 판이 contract-check와 다르거나 확인하지 못한 서비스를 다시 시작한다:" $old
  # shellcheck disable=SC2086
  if ! { "$compose" "$@" restart $old && "$compose" "$@" up --detach --wait --no-deps $old; } ||
    [ -n "$(outdated "$@")" ]; then
    # shellcheck disable=SC2086
    "$compose" "$@" logs --tail 20 $old >&2 || true
    echo "서비스들이 읽은 컨텍스트 패키지의 판이 같은지 확인하지 못했다. 같은 명령을 다시 부른다." >&2
    exit 1
  fi
fi
