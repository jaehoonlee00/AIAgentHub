#!/usr/bin/env bash
# agentgateway 실행 파일을 .cache/에 받아 SHA-256을 확인하고 경로를 출력한다.
# 이미 받아 둔 파일도 매번 확인한다. 바깥에 닿지 못하는 곳에서는 AGENTGATEWAY_DOWNLOAD_BASE에
# <버전>/<파일 이름>을 제공하는 내부 주소를 준다.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/agentgateway.env

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) platform=linux-amd64 expected=$AGENTGATEWAY_SHA256_LINUX_AMD64 ;;
  Linux-aarch64 | Linux-arm64) platform=linux-arm64 expected=$AGENTGATEWAY_SHA256_LINUX_ARM64 ;;
  Darwin-arm64) platform=darwin-arm64 expected=$AGENTGATEWAY_SHA256_DARWIN_ARM64 ;;
  *)
    echo "agentgateway의 공식 배포 파일이 없는 환경이다: $(uname -s) $(uname -m)" >&2
    exit 1
    ;;
esac

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

base=${AGENTGATEWAY_DOWNLOAD_BASE:-https://github.com/agentgateway/agentgateway/releases/download}
dir=$PWD/.cache/agentgateway/v$AGENTGATEWAY_VERSION-$platform
binary=$dir/agentgateway

if [ ! -f "$binary" ] || [ "$(sha256 "$binary")" != "$expected" ]; then
  mkdir -p "$dir"
  partial=$(mktemp "$dir/download.XXXXXX")
  trap 'rm -f "$partial"' EXIT
  curl --fail --silent --show-error --location --retry 3 --output "$partial" \
    "$base/v$AGENTGATEWAY_VERSION/agentgateway-$platform"
  actual=$(sha256 "$partial")
  if [ "$actual" != "$expected" ]; then
    echo "agentgateway의 SHA-256이 다르다. 기대한 값 $expected, 받은 값 $actual" >&2
    exit 1
  fi
  chmod 755 "$partial"
  mv "$partial" "$binary"
fi
echo "$binary"
