# 콘솔의 서버와 api-hop의 이미지. 단계 2의 구성에만 있다. 무엇을 띄울지는 infra/compose.stage2.yaml의 command가 정한다.
# 화면의 파일은 Node로 만들고 도는 이미지에는 결과만 넣는다. 도는 이미지에 Node와 npm 꾸러미가 없다(ADR-T128-07).
# 실려 나가는 npm 꾸러미의 고지문은 만들 때 화면의 파일(assets/licenses-*.txt)에 함께 나온다(apps/console/web/licenses.ts).
# 다른 서비스의 이미지(python.Dockerfile)와 나눈다. 모델과 같은 프로세스가 도는 이미지에 화면과 콘솔의 코드를 넣지 않는다.
# 빌드 맥락은 저장소 루트다. 들어가는 파일은 console.Dockerfile.dockerignore가 정한다.
ARG PYTHON_IMAGE=python:3.13.18-slim-trixie
# apps/console/web/.node-version과 같은 판
ARG NODE_IMAGE=node:22.24.0-trixie-slim

FROM $NODE_IMAGE AS web
ARG NPM_REGISTRY_URL=https://registry.npmjs.org/
WORKDIR /src
COPY apps/console/web .
# 잠금 파일에 적힌 판과 해시로만 받고 설치 스크립트를 돌리지 않는다. 내려받을 주소의 앞부분은 npm이 준 저장소의 것으로 바꾼다.
RUN --mount=type=secret,id=build_ca set -eu; \
    if [ -s /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci --ignore-scripts --no-audit --no-fund --no-update-notifier --loglevel=error \
      --registry="$NPM_REGISTRY_URL"; \
    npm run --silent build -- --logLevel warn

FROM $PYTHON_IMAGE AS build
ARG PACKAGE_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=$PACKAGE_INDEX_URL UV_DEFAULT_INDEX=$PACKAGE_INDEX_URL \
    PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 VIRTUAL_ENV=/app/.venv
WORKDIR /src
COPY . .
# 버전과 해시만 뽑아 설치하는 까닭은 python.Dockerfile에 있다.
RUN --mount=type=secret,id=build_ca set -eu; \
    if [ -s /run/secrets/build_ca ]; then \
      export PIP_CERT=/run/secrets/build_ca SSL_CERT_FILE=/run/secrets/build_ca; \
    fi; \
    pip install --quiet --no-cache-dir uv==0.11.32; \
    uv export --quiet --frozen --no-dev --no-emit-workspace \
      --package aiagenthub-console --output-file /tmp/requirements.txt; \
    uv venv --quiet "$VIRTUAL_ENV"; \
    uv pip install --quiet --require-hashes --only-binary :all: -r /tmp/requirements.txt; \
    uv pip install --quiet --offline --no-deps ./apps/console/server; \
    uv pip check --quiet

FROM $PYTHON_IMAGE
COPY --from=build /app/.venv /app/.venv
# CONSOLE_WEB_DIR의 기본값이다. 콘솔의 서버가 뜰 때 한 번 읽는다.
COPY --from=web /src/dist /app/console-web
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001:10001
