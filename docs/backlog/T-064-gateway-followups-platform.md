---
id: T-064
title: 쓰는 HTTP 라이브러리를 의존성에 적고 M2 환경 변수의 빠짐을 시험이 잡게 하기
role: platform-dev
status: done
phase: 4
milestone: M2
depends_on: [T-061]
owns: [services/gateway/contract-check/pyproject.toml, services/gateway/contract-check/src/aiagenthub_contract_check/lookup.py, services/harness/pyproject.toml, services/harness/src/aiagenthub_harness/gateway.py, uv.lock, scripts/tests/test_env_example.py, .env.example]
---

## 목표

T-044와 T-045가 남긴 `platform-dev`의 일 둘이다. 둘 다 지금 동작에는 지장이 없다.

## 산출물

- 검사 서비스(`lookup.py`)와 하네스(`gateway.py`)는 `httpx2`를 불러 쓰는데 `pyproject.toml`에는 `httpx`가 적혀 있다. `httpx2`는 `mcp`나 `fastmcp`가 끌어와서 있을 뿐이다. 부르는 것을 적고, 부르지 않는 `httpx`는 뺀다. 버전은 지금 `uv.lock`에 있는 것을 유지한다. 새 패키지가 들어오지 않게 한다. 두 파일의 `import httpx2` 옆 주석("버전도 mcp를 따른다", "버전도 fastmcp를 따른다")을 맞춘다. 코드는 바꾸지 않는다.
- `scripts/tests/test_env_example.py`의 `test_every_variable_in_the_contract_is_listed`는 `contracts/common.md`의 첫 표만 읽는다. M2의 표(`CONTRACT_*` 등)도 읽게 한다. 빠진 변수가 드러나면 `.env.example`에 넣는다.

## 완료 기준

- `uv.lock`에서 패키지의 추가나 버전의 변경이 없다. 두 `pyproject.toml`에 따른 줄만 바뀐다.
- `.env.example`에서 M2의 변수 하나를 지우면 시험이 실패한다. 확인하고 "결과"에 적는다.
- `make check`와 `make check-integration`이 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- `depends_on`의 T-061은 두 서비스의 디렉터리를 `owns`로 가져 겹친다. 의존성을 바꾸는 작업은 한 번에 하나만 돈다(`docs/04-module-map.md`).

## 결과

- 두 `pyproject.toml`의 `httpx==0.29.0`을 `httpx2==2.18.4`로 바꿨다. 2.18.4는 바꾸기 전 `uv.lock`에 있던 버전이다. `uv.lock`은 두 패키지의 `dependencies`와 `requires-dist`에서 이름 네 줄만 바뀌었고, 패키지의 추가나 버전의 변경은 없다(140개 그대로). `httpx`는 `evals`와 루트의 개발 의존성이 여전히 적고 있어 잠금 파일에 남는다.
- 두 파일의 `import httpx2` 옆 주석을 "버전은 pyproject.toml에 고정한다"로 맞췄다. 코드는 바꾸지 않았다.
- `test_every_variable_in_the_contract_is_listed`가 `contracts/common.md`의 변수 표를 모두(지금은 둘) 읽는다. 표가 둘보다 적게 읽히거나 M2의 변수가 이름 목록에 없으면 실패한다.
- 빠진 변수는 없었다. `.env.example`은 바꾸지 않았다.
- 확인: `.env.example`에서 `# CONTRACT_LOOKUP_URL=` 줄을 지우면 이 시험이 실패한다. `CONTEXT_PACKAGES_DIR=`를 지우면 이 시험과 `test_every_variable_compose_reads_is_listed`가 실패한다. 되돌리면 통과한다.
- `make check` 통과(1131 passed, 1 skipped). `make check-integration` 통과(231 passed). 클라우드 세션에서 `BUILD_CA_FILE=/root/.ccr/ca-bundle.crt`를 주고 돌렸다.
