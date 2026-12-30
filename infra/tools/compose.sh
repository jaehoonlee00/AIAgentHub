#!/bin/sh
# infra/compose.yaml에 필요한 값을 붙여 docker compose를 부른다. 인자는 그대로 넘어간다.
# 뒤에 읽는 파일이 앞선다. .env보다 만들어 둔 비밀이 앞서고, 셸의 환경 변수가 가장 앞선다.
# LOCAL_DIR로 비밀과 키를 읽을 디렉터리를 바꾼다(기본 infra/.local).
# ENV_FILE로 .env 대신 읽을 파일을 준다. 빈 값이면 읽지 않는다. 시험이 개발용 모델 키를 읽지 않게 할 때 쓴다.
set -eu
cd "$(dirname "$0")/../.."
export LOCAL_DIR="${LOCAL_DIR:-infra/.local}"
# 이미지에 붙는 출처 증명에는 만든 시각이 들어가, 바뀐 것이 없어도 만들 때마다 이미지 ID가 달라진다. 밖에
# 내보내지 않는 이미지라 뺀다. compose.yaml의 provenance: false는 Compose 5.1.3이 듣지 않아 쓰지 않는다.
export BUILDX_NO_DEFAULT_ATTESTATIONS=1

set -- --env-file scripts/agentgateway.env "$@"
if [ -f "$LOCAL_DIR/secrets.env" ]; then
  set -- --env-file "$LOCAL_DIR/secrets.env" "$@"
fi
env_file=${ENV_FILE-.env}
if [ -n "${ENV_FILE:-}" ] && [ ! -f "$ENV_FILE" ]; then
  echo "compose.sh: ENV_FILE로 준 파일이 없다: $ENV_FILE" >&2
  exit 1
fi
if [ -n "$env_file" ] && [ -f "$env_file" ]; then
  set -- --env-file "$env_file" "$@"
fi
exec docker compose --project-directory . -f infra/compose.yaml "$@"
