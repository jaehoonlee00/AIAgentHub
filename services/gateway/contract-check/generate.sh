#!/usr/bin/env bash
# proto/의 ext_mcp.proto에서 파이썬 코드를 다시 만든다. 언제 돌리는지는 README.md에 있다.
# grpcio-tools는 저장소의 의존성이 아니라서 여기서만 내려받아 쓴다. 버전은 uv.lock의 grpcio와 맞춘다.
set -euo pipefail
cd "$(dirname "$0")"

GRPCIO_TOOLS_VERSION=1.86.1

# proto 파일을 패키지 이름의 디렉터리에 둬서, 만든 코드가 서로를 패키지 경로로 불러오게 한다.
uvx --from "grpcio-tools==$GRPCIO_TOOLS_VERSION" python -m grpc_tools.protoc \
  --proto_path=proto \
  --python_out=src --pyi_out=src --grpc_python_out=src \
  proto/aiagenthub_contract_check/ext_mcp.proto
