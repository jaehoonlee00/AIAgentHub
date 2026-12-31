#!/usr/bin/env bash
# integration 표시가 붙은 시험을 돌린다. make check-integration이 부른다.
# 빈 PostgreSQL 컨테이너를 새로 띄우고 끝나면 지운다. 비밀번호와 포트는 매번 새로 정한다.
# INTEGRATION_PART=2/3이면 셋으로 나눈 것 가운데 둘째 몫만 돌린다. CI가 이렇게 나눠 함께 돌린다.
# 파일로 나눈다. 나누는 법은 scripts/ci.py의 part_of에 있다.
set -euo pipefail
cd "$(dirname "$0")/.."

for command in uv docker curl; do
  if ! command -v "$command" >/dev/null; then
    echo "$command이(가) 없다" >&2
    exit 1
  fi
done
if ! docker info >/dev/null 2>&1; then
  echo "Docker 데몬에 접속할 수 없다. 클라우드 세션에서는 root로 dockerd를 백그라운드에서 띄운다." >&2
  exit 1
fi

uv sync --locked --all-packages --quiet

files=()
if [ -n "${INTEGRATION_PART+x}" ]; then
  # 모으다 실패하면 여기서 끝난다. 시험의 이름은 "파일::시험"이다.
  collected=$(uv run --no-sync pytest -q -m integration --collect-only)
  chosen=$(sed -n 's/::.*//p' <<<"$collected" | python3 scripts/ci.py part "$INTEGRATION_PART")
  mapfile -t files <<<"$chosen"
  printf '이 몫의 파일: %s\n' "${files[@]}"
fi

AGENTGATEWAY_BIN=$(./scripts/fetch-agentgateway.sh)
OPA_BIN=$(./scripts/fetch-opa.sh)

# 버전은 infra/compose.yaml의 postgres와 같게 둔다.
image=${POSTGRES_IMAGE:-postgres:18.7}
POSTGRES_PASSWORD=$(uv run --no-sync python -c 'import secrets; print(secrets.token_hex(16))')
export POSTGRES_PASSWORD

container=
cleanup() {
  if [ -n "$container" ]; then
    docker rm --force --volumes "$container" >/dev/null
  fi
}
trap cleanup EXIT

# 비밀번호는 명령줄에 드러나지 않게 환경 변수로 넘긴다. 포트는 빈 것을 Docker가 고른다.
container=$(docker run --detach --quiet --env POSTGRES_PASSWORD --publish 127.0.0.1::5432 \
  --tmpfs /var/lib/postgresql "$image")

# 초기화 중의 임시 서버는 소켓만 연다. TCP로 확인해야 준비 완료를 잘못 알리지 않는다.
ready=
for _ in $(seq 60); do
  if docker exec "$container" pg_isready --quiet --host 127.0.0.1 --username postgres; then
    ready=1
    break
  fi
  sleep 1
done
if [ -z "$ready" ]; then
  echo "PostgreSQL이 60초 안에 뜨지 않았다" >&2
  docker logs --tail 50 "$container" >&2
  exit 1
fi

address=$(docker port "$container" 5432/tcp | head -n 1)
export TEST_DATABASE_ADMIN_URL="postgresql://postgres:$POSTGRES_PASSWORD@$address/postgres"
export AGENTGATEWAY_BIN OPA_BIN
unset POSTGRES_PASSWORD

uv run --no-sync pytest -q -m integration --durations=10 ${files[@]+"${files[@]}"}
