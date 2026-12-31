# runtime, expense-ledger, migrate, contract-check, approvals, expense-ledger-writer가 함께 쓰는 이미지. 무엇을 띄울지는 infra/compose.yaml의 command가 정한다.
# 검사 서비스(contract-check)의 이미지를 따로 두지 않는다. 서비스를 가르는 것은 이미지가 아니라 컨테이너마다 주는 변수와 네트워크다.
# 마지막 단계가 그 이미지다. 종단 시험은 가짜 서버를 더한 단계 test를 따로 만들어 쓴다.
# 빌드 맥락은 저장소 루트다. 들어가는 파일은 python.Dockerfile.dockerignore가 정한다.
ARG PYTHON_IMAGE=python:3.13.18-slim-trixie

FROM $PYTHON_IMAGE AS build
ARG PACKAGE_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=$PACKAGE_INDEX_URL UV_DEFAULT_INDEX=$PACKAGE_INDEX_URL \
    PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 VIRTUAL_ENV=/app/.venv
WORKDIR /src
COPY . .
# uv.lock에는 pypi.org의 파일 주소가 적혀 있어 그대로 설치하면 내부 저장소를 쓸 수 없다.
# 버전과 해시만 뽑아 설치한다. 우리 패키지는 해시가 없어 따로 설치하고, 그때는 아무것도 받지 않는다.
RUN --mount=type=secret,id=build_ca set -eu; \
    if [ -s /run/secrets/build_ca ]; then \
      export PIP_CERT=/run/secrets/build_ca SSL_CERT_FILE=/run/secrets/build_ca; \
    fi; \
    pip install --quiet --no-cache-dir uv==0.11.32; \
    uv export --quiet --frozen --no-dev --no-emit-workspace \
      --package aiagenthub-api --package expense-ledger --package aiagenthub-db \
      --package aiagenthub-contract-check --package aiagenthub-approvals \
      --output-file /tmp/requirements.txt; \
    uv venv --quiet "$VIRTUAL_ENV"; \
    uv pip install --quiet --require-hashes --only-binary :all: -r /tmp/requirements.txt; \
    uv pip install --quiet --offline --no-deps \
      ./libs/context ./services/api ./services/harness ./services/mcp-servers/expense-ledger \
      ./services/gateway/contract-check ./services/approvals ./db; \
    uv pip check --quiet

# 종단 시험의 가짜 서버(evals/). 시험 도구를 실제로 띄우는 이미지에 넣지 않으려고 나눈다.
FROM build AS build-test
RUN --mount=type=secret,id=build_ca set -eu; \
    if [ -s /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    uv export --quiet --frozen --no-dev --no-emit-workspace \
      --package aiagenthub-evals --output-file /tmp/requirements-test.txt; \
    uv pip install --quiet --require-hashes --only-binary :all: -r /tmp/requirements-test.txt; \
    uv pip install --quiet --offline --no-deps ./evals; \
    uv pip check --quiet

FROM $PYTHON_IMAGE AS test
COPY --from=build-test /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001:10001

FROM $PYTHON_IMAGE
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# 검사 서비스의 판정 기록과 승인 창구의 기록이 놓이는 자리. 빈 볼륨을 붙이면 Docker가 이 디렉터리의 소유자를 볼륨에 옮긴다.
# 그래서 root가 아닌 두 서비스가 기록을 쓸 수 있다. 다른 컨테이너에는 볼륨을 붙이지 않는다.
RUN install -d -m 700 -o 10001 -g 10001 /var/log/contract-check /var/log/approvals
WORKDIR /app
USER 10001:10001
