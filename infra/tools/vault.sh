#!/bin/sh
# 단계 2의 금고를 다룬다. 모두 openbao 컨테이너 안에서 한다. 금고의 포트는 호스트에 열려 있지 않다.
#
#   infra/tools/vault.sh prepare          새로 뜬 금고를 채운다. infra/tools/up.sh가 부른다. 손으로 부르지 않는다
#   infra/tools/vault.sh rotate <역할>    ledger-reader, ledger-intake, ledger-writer 가운데 하나의 비밀번호를 바꾼다
#   infra/tools/vault.sh cut <서비스>     expense-ledger나 expense-ledger-writer를 끊는다. 토큰을 거두고 역할을 교체한다
#
# 뒤에 docker compose의 공통 옵션(-p, -f)을 줄 수 있다. 다른 프로젝트 이름으로 띄웠을 때 쓴다.
# 토큰과 비밀번호를 화면에 내지 않고 명령의 인자로 넘기지 않는다.
set -eu
cd "$(dirname "$0")/../.."
export LOCAL_DIR="${LOCAL_DIR:-infra/.local/stage2}"
stage2=infra/tools/stage2.sh

usage() {
  sed -n '4,6p' "$0" >&2
  exit 2
}

# openbao 컨테이너 안에서 루트 토큰으로 돌린다. 첫 인자는 sh의 글, 나머지는 compose의 옵션이다.
inside() {
  script=$1
  shift
  "$stage2" "$@" exec -T openbao sh -euc "
    export BAO_ADDR=http://127.0.0.1:8200
    BAO_TOKEN=\$(cat /run/secrets/vault-root-token)
    export BAO_TOKEN
    $script"
}

rotate() {
  role=$1
  shift
  inside "bao write -force database/rotate-role/$role >/dev/null" "$@" </dev/null
  echo "금고가 $role의 비밀번호를 바꿨다. 서비스는 다음 접속에서 새 값을 읽는다."
}

command=${1:-}
[ $# -gt 0 ] && shift
case "$command" in
  prepare)
    database=$("$stage2" "$@" exec -T postgres printenv POSTGRES_DB </dev/null)
    # 연결 설정의 글에 끼워 넣는 값이다. 다른 뜻이 되는 글자를 받지 않는다.
    case "$database" in '' | *[!A-Za-z0-9_-]*) echo "vault.sh: DB의 이름을 쓸 수 없다" >&2; exit 1 ;; esac
    tokens=$(sed -n 's/^LEDGER_ROTATOR_DB_PASSWORD=//p' "$LOCAL_DIR/secrets.env" |
      "$stage2" "$@" exec -T openbao sh -c "$(cat infra/openbao/prepare.sh)" prepare.sh "$database")
    for service in expense-ledger expense-ledger-writer; do
      token=$(printf '%s\n' "$tokens" | sed -n "s/^$service //p")
      [ -n "$token" ] || { echo "vault.sh: $service의 토큰을 받지 못했다" >&2; exit 1; }
      # 같은 파일에 덮어쓴다. 바꿔치기하면 붙여 둔 컨테이너가 옛 파일을 본다.
      printf '%s\n' "$token" >"$LOCAL_DIR/vault/$service.token"
    done
    ;;
  rotate)
    role=${1:-}
    case "$role" in ledger-reader | ledger-intake | ledger-writer) shift ;; *) usage ;; esac
    rotate "$role" "$@"
    ;;
  cut)
    service=${1:-}
    case "$service" in
      expense-ledger) roles="ledger-reader ledger-intake" ;;
      expense-ledger-writer) roles=ledger-writer ;;
      *) usage ;;
    esac
    shift
    token_file=$LOCAL_DIR/vault/$service.token
    if [ -s "$token_file" ]; then
      printf '{"token": "%s"}' "$(cat "$token_file")" |
        inside "bao write auth/token/revoke - >/dev/null" "$@"
      : >"$token_file"
    fi
    # 토큰을 거두기만 하면 이미 읽은 비밀번호로 계속 접속한다. 교체해야 DB에서 끊긴다.
    for role in $roles; do rotate "$role" "$@"; done
    echo "$service를 끊었다. 다시 이으려면 make up-stage2를 부른다."
    ;;
  *) usage ;;
esac
