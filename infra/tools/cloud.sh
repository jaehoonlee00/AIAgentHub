#!/usr/bin/env bash
# Claude Code의 클라우드 세션에서 실제 모델로 띄우고 내린다. 보통의 컴퓨터에서는 make up을 쓴다.
#
#   infra/tools/cloud.sh up [--langfuse]   띄운다. 다시 부르면 바뀐 것만 맞춘다
#   infra/tools/cloud.sh sync              세션의 프록시 포트와 인증서가 바뀌었을 때 따라간다
#   infra/tools/cloud.sh down              넘기는 프로그램을 끝내고 구성을 내린다
#
# MODEL_BASE_URL, MODEL_NAME, MODEL_API_KEY는 make up처럼 셸이나 .env에서 읽는다. 키는 세션의 프록시가
# 요청에 붙이므로 MODEL_API_KEY에는 가짜 값을 준다. 무엇을 넘기고 무엇을 막는지는 infra/README.md의
# "클라우드 세션에서"에 있다.
set -euo pipefail
cd "$(dirname "$0")/../.."

state=infra/.local/cloud
ca=$state/ca-bundle.crt
pid_file=$state/relay.pid
relay=infra/tools/model_relay.py
network=aiagenthub_edge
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

start_relay() {
  local port container host allow pid
  port=$(proxy_port)
  container=$(infra/tools/compose.sh ps --quiet runtime)
  [ -n "$container" ] || fail "runtime이 떠 있지 않다. infra/tools/cloud.sh up을 먼저 부른다."
  # 묶을 주소와 넘길 목적지는 runtime이 실제로 쓰는 값에서 읽는다.
  host=$(docker exec "$container" python -c \
    'import socket; print(socket.gethostbyname("model-relay.host"))') ||
    fail "runtime이 멈춰 있거나 cloud.sh로 띄운 것이 아니다. infra/tools/cloud.sh up을 부른다."
  # 컨테이너가 알려 준 주소를 그대로 믿지 않는다. 기본 브리지의 게이트웨이여야 한다.
  [ "$host" = "$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')" ] ||
    fail "model-relay.host가 기본 브리지의 게이트웨이가 아니다."
  allow=$(docker exec "$container" python -c '
import os, urllib.parse
url = urllib.parse.urlsplit(os.environ["MODEL_BASE_URL"])
if url.scheme != "https" or not url.hostname:
    raise SystemExit(1)
print(f"{url.hostname}:{url.port or 443}")') ||
    fail "MODEL_BASE_URL이 https 주소가 아니다. 세션의 프록시는 https만 넘긴다."

  stop_relay
  mkdir -p "$state"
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
    if (exec 3<>"/dev/tcp/$host/$CLOUD_RELAY_PORT") 2>/dev/null; then
      # 포트를 연 것이 방금 띄운 것인지 본다. 포트를 잡지 못한 프로그램은 곧 끝난다.
      sleep 0.3
      kill -0 "$pid" 2>/dev/null || continue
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
      options=("${langfuse[@]}")
      shift
    fi
    [ $# -eq 0 ] || fail "모르는 인자: $*"
    proxy_port >/dev/null
    copy_ca
    # 이미지를 만들 때도 같은 인증서가 필요하다.
    export BUILD_CA_FILE="${BUILD_CA_FILE:-$ca}"
    uv run --locked --quiet python infra/tools/make_secrets.py
    if [ ${#options[@]} -gt 0 ]; then
      python3 infra/langfuse/make_secrets.py
      # 셸의 값이 otlp.env보다 앞서므로 지운다(Makefile의 up-langfuse와 같다).
      unset OTEL_EXPORTER_OTLP_TRACES_ENDPOINT OTEL_EXPORTER_OTLP_TRACES_HEADERS
    fi
    infra/tools/up.sh "${options[@]}" -f infra/compose.cloud.yaml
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
    make --no-print-directory down
    # 이 포트의 것만 본다. 시험이 띄운 것은 다른 포트를 쓴다.
    if left=$(pgrep -f "$relay --listen-host [^ ]* --listen-port $CLOUD_RELAY_PORT "); then
      fail "넘기는 프로그램이 남아 있다(pid $left). 직접 끝낸다."
    fi
    echo "내렸다. 넘기는 프로그램은 남아 있지 않다."
    ;;
  *)
    sed -n '2,6p' "$0" >&2
    exit 2
    ;;
esac
