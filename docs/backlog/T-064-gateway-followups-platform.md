---
id: T-064
title: 쓰는 HTTP 라이브러리를 의존성에 적고 M2 환경 변수의 빠짐을 시험이 잡게 하기
role: platform-dev
status: todo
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

(끝낼 때 채운다)
