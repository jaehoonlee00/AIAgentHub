#!/bin/sh
# 게이트웨이를 띄우고 표준 출력(감사 기록)을 AUDIT_LOG_PATH에도 이어 쓴다.
# 약속은 contracts/gateway/README.md의 "게이트웨이 컨테이너"에 있다.
# 작업 디렉터리에 config.yaml과 jwks.json이 있어야 한다.
set -u

die() {
  echo "entrypoint.sh: $1" >&2
  exit 1
}

[ -n "${SESSION_KEY:-}" ] || die "SESSION_KEY가 비어 있다"
[ -n "${AUDIT_LOG_PATH:-}" ] || die "AUDIT_LOG_PATH가 비어 있다"
(: >>"$AUDIT_LOG_PATH") 2>/dev/null || die "감사 기록 파일에 이어 쓸 수 없다: $AUDIT_LOG_PATH"

# IPv6가 없는 커널에서는 이 값이 없으면 게이트웨이가 시작하다 끝난다.
IPV6_ENABLED=${IPV6_ENABLED:-false}
export IPV6_ENABLED

# 앞의 셋은 설정 파일의 "off"보다 앞서 인증이 없는 관리 포트를 연다. RUST_LOG는 감사 기록까지 끌 수 있다.
unset ADMIN_ADDR STATS_ADDR READINESS_ADDR RUST_LOG

# 파이프(|)로 이으면 게이트웨이의 pid와 종료 코드를 알 수 없다. 이름 있는 파이프를 쓰고,
# 양쪽이 연 뒤에 바로 지운다. 쓸 수 있는 것이 보장된 자리는 감사 기록의 디렉터리뿐이다.
pipe=$AUDIT_LOG_PATH.pipe.$$
rm -f "$pipe"
mkfifo -m 600 "$pipe" || die "파이프를 만들 수 없다: $pipe"

# 신호를 받아도 게이트웨이의 마지막 줄까지 쓰고 끝나게 한다.
(trap '' TERM INT; exec tee -a "$AUDIT_LOG_PATH") <"$pipe" &
tee_pid=$!
exec 3>"$pipe"
rm -f "$pipe"

gateway_pid=
stopping=
interrupted=
# 게이트웨이를 띄우는 도중에 온 신호는 기억해 두었다가 띄운 뒤에 넘긴다.
# shellcheck disable=SC2317
stop() {
  stopping=1
  interrupted=1
  [ -z "$gateway_pid" ] || kill -TERM "$gateway_pid" 2>/dev/null
}
trap stop TERM INT

"${AGENTGATEWAY_BIN:-agentgateway}" -f config.yaml >&3 3>&- &
gateway_pid=$!
exec 3>&-
[ -z "$stopping" ] || kill -TERM "$gateway_pid" 2>/dev/null

# 신호가 오면 wait가 먼저 돌아온다. 게이트웨이가 정말 끝날 때까지 다시 기다린다.
while :; do
  interrupted=
  wait "$gateway_pid"
  result=$?
  # 127은 이미 거둔 프로세스라는 뜻이다. 앞에서 얻은 코드를 쓴다.
  [ "$result" -eq 127 ] && [ -n "${code:-}" ] || code=$result
  [ -n "$interrupted" ] || break
done
trap '' TERM INT
wait "$tee_pid"
exit "$code"
