#!/bin/sh
# 게이트웨이를 띄우고 표준 출력(감사 기록)을 AUDIT_LOG_PATH에도 이어 쓴다.
# 약속은 contracts/gateway/README.md의 "게이트웨이 컨테이너"에 있다.
# 작업 디렉터리에 config.yaml과 jwks.json이 있어야 한다.
set -u

die() {
  echo "entrypoint.sh: $1" >&2
  exit 1
}

for command in env tee mkfifo rm; do
  command -v "$command" >/dev/null || die "$command이(가) 없다"
done
[ -n "${SESSION_KEY:-}" ] || die "SESSION_KEY가 비어 있다"
[ -n "${AUDIT_LOG_PATH:-}" ] || die "AUDIT_LOG_PATH가 비어 있다"
(: >>"$AUDIT_LOG_PATH") 2>/dev/null || die "감사 기록 파일에 이어 쓸 수 없다: $AUDIT_LOG_PATH"

gateway_pid=
code=
stopping=
interrupted=
# 게이트웨이를 띄우기 전에 온 신호는 기억해 두었다가 띄운 뒤에 넘긴다.
# shellcheck disable=SC2317
stop() {
  stopping=1
  interrupted=1
  [ -z "$gateway_pid" ] || kill -TERM "$gateway_pid" 2>/dev/null
}
trap stop TERM INT

# 파이프(|)로 이으면 게이트웨이의 pid와 종료 코드를 알 수 없어 이름 있는 파이프를 쓴다.
# 쓸 수 있는 것이 보장된 자리는 감사 기록의 디렉터리뿐이다. 양쪽을 열고 나면 바로 지운다.
# 먼저 읽기와 쓰기로 함께 열면(3) 읽는 쪽과 쓰는 쪽을 열 때 상대를 기다리지 않는다.
# 기록용이 4(읽기)와 5(쓰기), 시작을 알리는 것이 6(읽기)과 7(쓰기)이다.
pipe=$AUDIT_LOG_PATH.pipe.$$
rm -f "$pipe"
mkfifo -m 600 "$pipe" || die "파이프를 만들 수 없다: $pipe"
exec 3<>"$pipe" 4<"$pipe" 5>"$pipe"
rm -f "$pipe"
mkfifo -m 600 "$pipe" || die "파이프를 만들 수 없다: $pipe"
exec 3<>"$pipe" 6<"$pipe" 7>"$pipe"
rm -f "$pipe"
exec 3>&-

# 신호를 받아도 게이트웨이의 마지막 줄까지 쓰고 끝나게 한다.
(trap '' TERM INT; exec tee -a "$AUDIT_LOG_PATH") <&4 4<&- 5>&- 6<&- 7>&- &
tee_pid=$!

# 환경 변수는 필요한 것만 넘긴다. agentgateway에는 설정 파일보다 앞서는 변수가 있다. ADMIN_ADDR는
# 인증이 없는 관리 포트를 열고, LOCAL_XDS_PATH는 다른 설정으로 띄우고, RUST_LOG는 감사 기록을 끈다.
# 키는 프로세스 목록에 보이지 않게 인자가 아니라 표준 입력으로 건넨다.
# IPv6가 없는 커널에서는 IPV6_ENABLED가 없으면 게이트웨이가 시작하다 끝난다.
# shellcheck disable=SC2016
env -i PATH="$PATH" IPV6_ENABLED="${IPV6_ENABLED:-false}" /bin/sh -c '
  IFS= read -r SESSION_KEY
  export SESSION_KEY
  echo ready >&7
  exec 7>&-
  exec "$0" -f config.yaml </dev/null
' "${AGENTGATEWAY_BIN:-agentgateway}" >&5 4<&- 5>&- 6<&- <<EOF &
$SESSION_KEY
EOF
started_pid=$!
exec 4<&- 5>&- 7>&-

# 막 갈라져 나온 프로세스는 이 셸의 신호 처리를 물려받아 신호를 흘릴 수 있다.
# 새 프로그램으로 바뀌었다고 알려 온 뒤에(또는 그 전에 끝나 파이프가 닫히면) 신호를 넘긴다.
while :; do
  interrupted=
  read -r _ <&6 && break
  [ -n "$interrupted" ] || break
done
exec 6<&-
gateway_pid=$started_pid
[ -z "$stopping" ] || kill -TERM "$gateway_pid" 2>/dev/null

# 신호가 오면 wait가 먼저 돌아온다. 게이트웨이가 정말 끝날 때까지 다시 기다린다.
while :; do
  interrupted=
  wait "$gateway_pid"
  result=$?
  # 127은 이미 거둔 프로세스라는 뜻이다. 앞에서 얻은 코드를 쓴다.
  [ "$result" -eq 127 ] && [ -n "$code" ] || code=$result
  [ -n "$interrupted" ] || break
done
trap '' TERM INT
wait "$tee_pid"
exit "$code"
