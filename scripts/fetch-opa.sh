#!/usr/bin/env bash
# OPA 실행 파일을 .cache/에 받아 SHA-256을 확인하고 경로를 출력한다.
# 이미 받아 둔 파일도 매번 확인한다. 받지 못하거나 값이 다르면 실패한다. 건너뛰지 않는다.
# 바깥에 닿지 못하는 곳에서는 OPA_DOWNLOAD_BASE에 v<버전>/<파일 이름>을 제공하는 내부 주소를 준다.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/opa.env

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) platform=linux_amd64 expected=$OPA_SHA256_LINUX_AMD64 ;;
  Linux-aarch64 | Linux-arm64) platform=linux_arm64 expected=$OPA_SHA256_LINUX_ARM64 ;;
  Darwin-arm64) platform=darwin_arm64 expected=$OPA_SHA256_DARWIN_ARM64 ;;
  *)
    echo "OPA의 SHA-256을 적어 둔 환경이 아니다: $(uname -s) $(uname -m)" >&2
    exit 1
    ;;
esac

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

base=${OPA_DOWNLOAD_BASE:-https://github.com/open-policy-agent/opa/releases/download}
dir=$PWD/.cache/opa/v$OPA_VERSION-$platform
binary=$dir/opa

if [ ! -f "$binary" ] || [ "$(sha256 "$binary")" != "$expected" ]; then
  mkdir -p "$dir"
  partial=$(mktemp "$dir/download.XXXXXX")
  trap 'rm -f "$partial"' EXIT
  curl --fail --silent --show-error --location --retry 3 --output "$partial" \
    "$base/v$OPA_VERSION/opa_${platform}_static"
  actual=$(sha256 "$partial")
  if [ "$actual" != "$expected" ]; then
    echo "OPA의 SHA-256이 다르다. 기대한 값 $expected, 받은 값 $actual" >&2
    exit 1
  fi
  chmod 755 "$partial"
  mv "$partial" "$binary"
fi
echo "$binary"
