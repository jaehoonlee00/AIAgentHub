#!/usr/bin/env bash
# Claude Code의 클라우드 세션에서 실제 모델로 띄우고 내린다. 보통의 컴퓨터에서는 make up을 쓴다.
#
#   infra/tools/cloud.sh up [--langfuse]   띄운다. 다시 부르면 바뀐 것만 맞춘다
#   infra/tools/cloud.sh sync              세션의 프록시 포트와 인증서가 바뀌었을 때 따라간다
#   infra/tools/cloud.sh down              넘기는 프로그램을 끝내고 구성을 내린다
#   infra/tools/cloud.sh --stage2 <명령>   단계 2의 구성에 같은 일을 한다(make up-stage2, make down-stage2 자리)
#
# MODEL_BASE_URL, MODEL_NAME, MODEL_API_KEY는 make up처럼 셸이나 .env에서 읽는다. 키는 세션의 프록시가
# 요청에 붙이므로 MODEL_API_KEY에는 가짜 값을 준다. 무엇을 넘기고 무엇을 막는지는 infra/README.md의
# "클라우드 세션에서"에 있다.
set -euo pipefail
cd "$(dirname "$0")/../.."

# CLOUD_STATE_DIR은 시험이 띄워 둔 것의 기록을 건드리지 않으려고 쓴다.
state=${CLOUD_STATE_DIR:-infra/.local/cloud}
ca=$state/ca-bundle.crt
pid_file=$state/relay.pid
relay=infra/tools/model_relay.py
compose=infra/tools/compose.sh
network=aiagenthub_edge
stage2=
if [ "${1:-}" = --stage2 ]; then
  stage2=1
  compose=infra/tools/stage2.sh
  network=aiagenthub-stage2_edge
  shift
fi
export CLOUD_RELAY_PORT="${CLOUD_RELAY_PORT:-18443}"
export CLOUD_CA_FILE="$ca"
langfuse=(--env-file infra/langfuse/.local/otlp.env -f infra/langfuse/compose.yaml)

fail() {
  echo "cloud.sh: $*" >&2
  exit 1
}

# 세션의 프록시 포트를 지금의 셸에서 읽는다. 세션 중에도 바뀐다.
proxy_port() {
  local port
  port=$(printf '%s' "${HTTPS_PROXY:-}" | sed -n 's#^http://127\.0\.0\.1:\([0-9][0-9]*\)/\{0,1\}$#\1#p')
  [ -n "$port" ] || fail "HTTPS_PROXY가 루프백의 프록시가 아니다. 클라우드 세션이 아니면 make up을 쓴다."
  echo "$port"
}

# 인증서 묶음을 복사한다. 붙여 둔 컨테이너가 새 내용을 보게 같은 파일에 덮어쓴다.
copy_ca() {
  local source=${CLOUD_CA_SOURCE:-$HOME/.ccr/ca-bundle.crt}
  [ -s "$source" ] || fail "세션의 인증서 묶음이 없다: $source"
  mkdir -p "$state"
  cat "$source" >"$ca"
}

relay_pid() {
  local pid
  [ -f "$pid_file" ] || return 1
  pid=$(cat "$pid_file")
  # 번호가 다른 프로그램에 다시 쓰였을 수 있다.
  grep -qa "$relay" "/proc/$pid/cmdline" 2>/dev/null || return 1
  echo "$pid"
}

stop_relay() {
  local pid
  if pid=$(relay_pid); then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 50); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
}

# 이 runtime 컨테이너로 띄운 프로그램의 번호들. 듣는 포트가 무엇이든 찾는다.
relays_for() {
  pgrep -f "$relay .*--container $1 "
}

start_relay() {
  local port container host allow pid offset
  port=$(proxy_port)
  # 프로그램의 f-string이 3.12부터 되는 문법을 쓴다. 옛 python3이면 SyntaxError 대신 이유를 알린다.
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' ||
    fail "이 컴퓨터의 python3이 3.12보다 낮다. 넘기는 프로그램은 3.12 이상에서 돈다."
  container=$("$compose" ps --quiet runtime)
  [ -n "$container" ] || fail "runtime이 떠 있지 않다. infra/tools/cloud.sh ${stage2:+--stage2 }up을 먼저 부른다."
  # 묶을 주소는 runtime이 실제로 보는 값에서 읽는다.
  host=$(docker exec "$container" python -c \
    'import socket; print(socket.gethostbyname("model-relay.host"))') ||
    fail "runtime이 멈춰 있거나 cloud.sh로 띄운 것이 아니다. infra/tools/cloud.sh ${stage2:+--stage2 }up을 부른다."
  # 컨테이너가 알려 준 주소를 그대로 믿지 않는다. IPv4 주소 한 줄이고 기본 브리지의 게이트웨이여야 한다.
  [[ $host =~ ^[0-9]+(\.[0-9]+){3}$ ]] || fail "model-relay.host가 IPv4 주소 하나가 아니다."
  # 브리지에 주소 범위가 여럿이면(IPv6가 먼저 오는 환경) 그 가운데 하나면 된다.
  docker network inspect bridge --format '{{range .IPAM.Config}}{{println .Gateway}}{{end}}' |
    grep -Fxq -- "$host" || fail "model-relay.host가 기본 브리지의 게이트웨이가 아니다."
  # 넘길 목적지는 컨테이너 안에서 묻지 않고, Docker가 적어 둔 runtime의 설정에서 이 컴퓨터가 읽는다.
  allow=$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$container" |
    python3 -c '
import re, sys, urllib.parse
values = [line[15:] for line in sys.stdin.read().split("\n") if line.startswith("MODEL_BASE_URL=")]
if len(values) != 1:
    raise SystemExit(1)
url = urllib.parse.urlsplit(values[0])
if url.scheme != "https" or not url.hostname:
    raise SystemExit(1)
target = f"{url.hostname}:{443 if url.port is None else url.port}"
if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?:[0-9]{1,5}", target):
    raise SystemExit(1)
print(target)') ||
    fail "runtime의 MODEL_BASE_URL이 https://호스트[:포트] 꼴이 아니다. 세션의 프록시는 https만 넘긴다."

  stop_relay
  mkdir -p "$state"
  touch "$state/relay.log"
  offset=$(wc -c <"$state/relay.log")
  setsid nohup python3 "$relay" --listen-host "$host" --listen-port "$CLOUD_RELAY_PORT" \
    --upstream-port "$port" --allow "$allow" --container "$container" --network "$network" \
    >>"$state/relay.log" 2>&1 </dev/null &
  pid=$!
  echo "$pid" >"$pid_file"
  for _ in $(seq 50); do
    if ! kill -0 "$pid" 2>/dev/null; then
      tail -n 5 "$state/relay.log" >&2
      fail "넘기는 프로그램이 시작하지 못했다."
    fi
    # 방금 띄운 프로그램이 포트를 잡은 뒤에 적는 줄을 기다린다. 다른 것이 그 포트를 쥐고 있으면
    # 이 줄은 나오지 않는다. 기록은 이어 쓰므로 띄우기 전의 끝에서부터 본다.
    if tail -c "+$((offset + 1))" "$state/relay.log" |
      grep -Fxq "듣는 중: $host:$CLOUD_RELAY_PORT (pid $pid)"; then
      echo "넘기는 프로그램을 띄웠다(pid $pid). runtime에서 모델의 호스트로 여는 터널만 넘긴다."
      return
    fi
    sleep 0.1
  done
  fail "넘기는 프로그램이 5초 안에 듣지 않았다."
}

command=${1:-}
[ $# -gt 0 ] && shift
case "$command" in
  up)
    options=()
    if [ "${1:-}" = "--langfuse" ]; then
      [ -z "$stage2" ] || fail "단계 2의 구성에는 Langfuse를 합치지 않는다."
      options=("${langfuse[@]}")
      shift
    fi
    [ $# -eq 0 ] || fail "모르는 인자: $*"
    proxy_port >/dev/null
    copy_ca
    # 이미지를 만들 때도 같은 인증서가 필요하다.
    export BUILD_CA_FILE="${BUILD_CA_FILE:-$ca}"
    uv run --locked --quiet python infra/tools/make_secrets.py ${stage2:+--stage2}
    if [ ${#options[@]} -gt 0 ]; then
      python3 infra/langfuse/make_secrets.py
      # 셸의 값이 otlp.env보다 앞서므로 지운다(Makefile의 up-langfuse와 같다).
      unset OTEL_EXPORTER_OTLP_TRACES_ENDPOINT OTEL_EXPORTER_OTLP_TRACES_HEADERS
    fi
    infra/tools/up.sh ${stage2:+--stage2} "${options[@]}" -f infra/compose.cloud.yaml
    start_relay
    ;;
  sync)
    [ $# -eq 0 ] || fail "모르는 인자: $*"
    proxy_port >/dev/null
    copy_ca
    start_relay
    ;;
  down)
    [ $# -eq 0 ] || fail "모르는 인자: $*"
    stop_relay
    # 번호 파일을 잃었어도, up 뒤에 CLOUD_RELAY_PORT가 바뀌었어도 찾도록 포트가 아니라 컨테이너로 찾는다.
    # 시험이나 다른 복제본이 띄운 것은 컨테이너가 달라 잡히지 않는다.
    container=$("$compose" ps --all --quiet runtime 2>/dev/null || true)
    if [[ $container =~ ^[0-9a-f]{12,64}$ ]] && left=$(relays_for "$container"); then
      # shellcheck disable=SC2086
      kill $left 2>/dev/null || true
    fi
    make --no-print-directory "down${stage2:+-stage2}"
    if [[ $container =~ ^[0-9a-f]{12,64}$ ]]; then
      for _ in $(seq 50); do
        left=$(relays_for "$container") || break
        sleep 0.1
      done
      [ -z "$left" ] || fail "넘기는 프로그램이 남아 있다(pid $left). 직접 끝낸다."
    else
      echo "내렸다. runtime 컨테이너가 이미 없어서 넘기는 프로그램이 남았는지는 확인하지 않았다. 컨테이너가 없으면 스스로 끝난다."
      exit 0
    fi
    echo "내렸다. 넘기는 프로그램은 남아 있지 않다."
    ;;
  *)
    sed -n '2,7p' "$0" >&2
    exit 2
    ;;
esac
