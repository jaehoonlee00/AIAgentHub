#!/bin/sh
# infra/compose.yaml에 필요한 값을 붙여 docker compose를 부른다. 인자는 그대로 넘어간다.
# 뒤에 읽는 파일이 앞선다. .env보다 만들어 둔 비밀이 앞서고, 셸의 환경 변수가 가장 앞선다.
# LOCAL_DIR로 비밀과 키를 읽을 디렉터리를 바꾼다(기본 infra/.local).
set -eu
cd "$(dirname "$0")/../.."
export LOCAL_DIR="${LOCAL_DIR:-infra/.local}"

set -- --env-file scripts/agentgateway.env "$@"
if [ -f "$LOCAL_DIR/secrets.env" ]; then
  set -- --env-file "$LOCAL_DIR/secrets.env" "$@"
fi
if [ -f .env ]; then
  set -- --env-file .env "$@"
fi
exec docker compose --project-directory . -f infra/compose.yaml "$@"
