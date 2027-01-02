#!/usr/bin/env bash
# 콘솔의 화면(apps/console/web)의 검사: 꾸러미의 라이선스, 형 검사, 린트, 단위 시험, 만들기. code-checks.sh가 부른다.
# 꾸러미는 잠금 파일대로만 받고(npm ci) 설치 스크립트는 돌리지 않는다.
# 바깥에 닿지 못하는 곳에서는 NPM_REGISTRY_URL에 내부 저장소의 주소를 준다.
set -uo pipefail
cd "$(dirname "$0")/../apps/console/web"

wanted=$(cut -d. -f1 .node-version)
for command in node npm; do
  if ! command -v "$command" >/dev/null; then
    echo "$command이(가) 없다. 콘솔의 화면을 검사하려면 Node $wanted가 필요하다(apps/console/web/.node-version)" >&2
    exit 1
  fi
done
found=$(node --version)
if [ "${found%%.*}" != "v$wanted" ]; then
  echo "Node의 판이 다르다. 필요한 것은 $wanted, 있는 것은 $found(apps/console/web/.node-version)" >&2
  exit 1
fi

# 허용하지 않은 것을 내려받기 전에 본다.
python3 ../../../scripts/check_console_web.py packages || exit 1
npm ci --ignore-scripts --no-audit --no-fund --prefer-offline --loglevel=error \
  --registry="${NPM_REGISTRY_URL:-https://registry.npmjs.org/}" >/dev/null || exit 1

fail=0
for script in types lint test; do
  echo "-- npm run $script"
  npm run --silent "$script" || fail=1
done
echo "-- npm run build"
if npm run --silent build -- --logLevel warn; then
  python3 ../../../scripts/check_console_web.py build || fail=1
else
  fail=1
fi
exit "$fail"
