---
id: T-036
title: M2의 워크스페이스, 의존성, 이미지, 패키지 붙이기
role: platform-dev
status: done
phase: 4
milestone: M2
depends_on: []
owns: [pyproject.toml, uv.lock, libs/context/, services/gateway/contract-check/, services/harness/pyproject.toml, services/mcp-servers/expense-ledger/pyproject.toml, infra/, .env.example, scripts/tests/]
---

## 목표

M2의 구현 작업이 의존성 잠금 파일과 실행 구성을 다시 건드리지 않아도 되게, 새 구성원 둘과 새 의존성, 이미지, 컨텍스트 패키지를 붙이는 구성을 한 번에 넣는다. `uv.lock`은 한 번에 한 작업만 고칠 수 있어서(`docs/prd/m1-retro.md` 4절) 이 작업이 맨 앞이다. 설계는 `docs/architecture/m2.md` 9절의 1번이다.

## 산출물

- 워크스페이스 구성원 `libs/context`(`aiagenthub_context`)와 `services/gateway/contract-check`(`aiagenthub_contract_check`)의 뼈대. `pyproject.toml`과 빈 패키지까지만 만든다. 내용은 T-041과 T-044가 채운다.
- 뒤의 작업이 쓸 의존성을 모두 선언하고 `uv.lock`에 잠근다.
  - `libs/context`: YAML과 JSON 스키마를 읽는 라이브러리. 이미 잠긴 `pyyaml`, `jsonschema`를 쓴다.
  - `services/gateway/contract-check`: `grpcio`, `protobuf`, 원장 MCP 서버에 묻는 MCP 클라이언트(저장소가 이미 쓰는 것), `aiagenthub-context`.
  - `services/harness`, `services/mcp-servers/expense-ledger`: `aiagenthub-context`(워크스페이스 의존성).
  - 루트의 개발 의존성: 게이트웨이의 통합 시험이 띄울 가짜 검사 서비스에 필요한 `grpcio`.
- agentgateway 1.8.1의 `ext_mcp.proto`에서 만든 파이썬 코드를 `services/gateway/contract-check/`에 커밋한다. `grpcio-tools`는 실행 의존성에 넣지 않는다. 코드를 다시 만드는 방법을 그 디렉터리의 README에 적는다.
- 새로 잠긴 구성품의 라이선스 표(이름, 버전, 라이선스, 근거)를 이 파일의 "결과"에 적는다. `grpcio` 휠에 든 네이티브 구성품은 휠의 라이선스 파일로 본다(T-034가 넘긴 확인).
- `infra/images/python.Dockerfile`이 두 구성원을 설치한다. 검사 서비스의 이미지를 따로 둘지 같은 이미지를 쓸지는 여기서 정한다. 컨테이너를 구성에 넣는 것은 T-045다.
- `infra/`의 구성(운영, 종단 시험, 클라우드)에서 `runtime`과 `expense-ledger`에 `packages/context`를 읽기 전용으로 붙이고 `CONTEXT_PACKAGES_DIR`을, `expense-ledger`에는 `CONTEXT_PACKAGE=finance-budget`도 넣는다(`contracts/common.md`). 서비스가 아직 읽지 않는 변수라 먼저 넣어도 깨지는 것이 없다. 종단 시험이 고친 패키지로 다시 띄울 수 있게, 붙이는 원본 디렉터리를 환경 변수로 바꿀 수 있게 한다. `.env.example`도 맞춘다.

- 빠지기 쉬운 것(T-035의 `architect` 검토가 코드를 읽어 짚은 것이다).
  - `infra/images/python.Dockerfile.dockerignore`는 허용 목록 방식이다. 두 구성원의 `pyproject.toml`과 `src`를 더하지 않으면 `uv export --frozen`이 구성원을 찾지 못한다.
  - Dockerfile의 `uv pip install --no-deps` 목록에 `./libs/context`가 없으면 `uv pip check`가 실패한다.
  - `ext_mcp.proto`에서 만든 코드는 `ruff`와 `ty`가 훑지 않게 루트의 `pyproject.toml`에서 뺀다.
  - 검사 서비스는 게이트웨이의 설정 YAML을 직접 읽는다. `pyyaml`을 직접 의존성으로 선언한다.
  - 구성에 `${...}`로 쓴 새 변수는 `.env.example`에 올라 있어야 한다(`scripts/tests/test_env_example.py`).

## 완료 기준

- `uv lock --check`, `make check`, `make check-integration`, `make e2e`가 통과한다.
- 띄운 `runtime`과 `expense-ledger` 컨테이너에서 `python -c "import aiagenthub_context"`가 되고 붙인 패키지 파일이 읽히며 쓰기는 거부된다.
- 새로 잠긴 구성품이 모두 허용 목록(`docs/02-decision-policy.md`, ADR-0007~0011) 안이다. 밖의 것이 하나라도 있으면 병합하지 않고 `status: blocked`로 두고, 모아서 한 번에 사람에게 묻는다(`m1-retro.md` 4절: 라이선스 질문이 여러 번에 나뉘어 갔다).
- `security-reviewer` 검토를 받았다(구성의 붙이기와 새 의존성).

## 참고

- 뒤의 작업이 여기 없는 의존성을 필요로 하면 그 작업은 `uv.lock`을 고치지 않고 `docs/backlog/inbox/`에 제안한다. 그래서 선언을 넉넉히 본다. T-041~T-045의 작업 파일을 읽고 빠진 것이 없는지 확인한다.
- 사람이 준비할 것은 없다. 라이선스가 허용 목록 밖일 때만 사람 결정이 생긴다.
- 이 작업이 `infra/`를 쥐고 있는 동안 `infra/`에 닿는 다른 작업은 시작하지 않는다(T-045, T-047, T-052가 이 작업 뒤다).

## 결과

**한 일.** 워크스페이스 구성원 둘(`libs/context`, `services/gateway/contract-check`)의 뼈대를 넣고 M2의 의존성을 잠갔다. agentgateway 1.8.1의 `ext_mcp.proto`에서 만든 코드를 커밋했다. 이미지가 두 구성원을 설치하고, `runtime`과 `expense-ledger`에 컨텍스트 패키지가 읽기 전용으로 붙는다.

### 잠긴 것

`uv.lock`에 새로 들어온 바깥 구성품은 **`grpcio` 1.86.1 하나**다. 나머지는 이미 잠겨 있던 것을 새 구성원이 선언만 했다. 이미 잠긴 구성품의 버전은 하나도 바뀌지 않았다(`uv.lock`의 diff에 지워진 줄이 없다).

| 구성원 | 선언한 의존성 |
|---|---|
| `libs/context` | `jsonschema`, `pyyaml` |
| `services/gateway/contract-check` | `aiagenthub-context`, `grpcio`, `protobuf`, `mcp`, `httpx`, `pyyaml`, `jsonschema` |
| `services/harness`, `services/mcp-servers/expense-ledger` | `aiagenthub-context` 추가 |
| 루트의 개발 의존성 | `grpcio`, `protobuf` 추가 |

- 원장에 묻는 MCP 클라이언트는 `mcp` 2.4.1로 했다. 게이트웨이와 원장 MCP 서버의 시험이 이미 이것의 `Client`와 `streamable_http_client`로 부른다. 하네스가 쓰는 `fastmcp`는 불러올 때 자기 로그 처리기를 달고 환경 변수의 프록시를 따라가는 것이 앞의 작업에서 확인돼 있어 검사 서비스에는 넣지 않았다. `httpx`는 `mcp`의 클라이언트에 시간 제한을 주는 데 쓴다.
- `pyyaml`(게이트웨이의 설정 읽기)과 `jsonschema`(판정 기록의 스키마)는 `aiagenthub-context`를 거쳐서도 들어오지만 직접 쓸 것이라 직접 선언했다.
- `grpcio-tools`는 어디에도 선언하지 않았다. `services/gateway/contract-check/generate.sh`가 `uvx`로 그때만 받는다.

### 라이선스

| 이름 | 버전 | 라이선스 | 근거 |
|---|---|---|---|
| `grpcio` | 1.86.1 | Apache-2.0 | 휠의 `METADATA`(`License-Expression: Apache-2.0`)와 `licenses/LICENSE` |
| ↳ gRPC 본체 | | Apache-2.0 | 휠의 `licenses/LICENSE` |
| ↳ gRPC 안의 BSD-3-Clause 파일(Google) | | BSD-3-Clause | 휠의 `licenses/LICENSE` |
| ↳ `roots.pem`(Mozilla의 인증 기관 목록. 휠의 `grpc/_cython/_credentials/roots.pem`) | | MPL-2.0 | 휠의 `licenses/LICENSE` |
| ↳ BoringSSL | `427ec40` | Apache-2.0 | 그 커밋의 `LICENSE`. 시험 코드에 걸린 Go 라이선스는 컴파일된 것에 들지 않는다고 그 파일이 밝힌다 |
| ↳ Abseil | `5650e9c` | Apache-2.0 | 그 커밋의 `LICENSE` |
| ↳ c-ares | `bc91829` | MIT | 그 커밋의 `LICENSE.md` |
| ↳ RE2 | `0c5616d` | BSD-3-Clause | 그 커밋의 `LICENSE` |
| ↳ zlib | 1.3.2 (`da607da`) | Zlib | 그 커밋의 `LICENSE` |
| ↳ upb | protobuf `35cd01f`의 것 | BSD-3-Clause | 그 커밋의 `LICENSE` |
| ↳ utf8_range | | MIT | grpc v1.86.1의 `third_party/utf8_range/LICENSE` |
| ↳ address_sorting | | BSD-3-Clause | grpc v1.86.1의 `third_party/address_sorting/LICENSE` |
| ↳ fiat-crypto(BoringSSL에 든 것) | | Apache-2.0 | BoringSSL `427ec40`의 `third_party/fiat/LICENSE` |
| `ext_mcp.proto`의 사본 | agentgateway 1.8.1 | Apache-2.0 | 그 저장소의 `LICENSE`. 사본 옆에 `proto/LICENSE`로 뒀다 |

- 모두 허용 목록(`docs/02-decision-policy.md`) 안이다. **사람에게 물을 것이 없다.**
- 휠의 라이선스 파일은 gRPC 본체, BSD-3-Clause 파일, `roots.pem`만 적는다. 함께 컴파일된 네이티브 구성품은 그 파일에 없어서 grpc v1.86.1의 `src/python/grpcio/grpc_core_dependencies.py`(컴파일에 드는 소스 목록)와 `tools/run_tests/sanity/check_submodules.sh`(고정한 커밋)로 목록을 뽑고 각 저장소의 라이선스 파일을 읽었다. x86_64 휠의 바이너리에서 `third_party/boringssl-with-bazel`, `abseil-cpp`, `re2`, c-ares, zlib의 글자를 확인했다.
- 본 휠은 `manylinux2014_x86_64`(SHA-256 `7467fa45…`)와 `manylinux2014_aarch64`다. 두 휠의 `licenses/LICENSE`는 같다. `uv.lock`에는 macOS, Windows, musl 휠도 잠겨 있고 같은 소스에서 만든 것이라 따로 열어 보지 않았다.
- `grpcio`가 요구하는 것은 `typing-extensions`(PSF-2.0, 이미 잠김)뿐이다.

### 만든 gRPC 코드

- 사본은 `services/gateway/contract-check/proto/aiagenthub_contract_check/ext_mcp.proto`다. 고치지 않았다(SHA-256은 README에 있고 시험이 견준다).
- 사본을 패키지 이름의 디렉터리에 둔 것은 `grpc_tools`가 만든 `ext_mcp_pb2_grpc.py`가 `import ext_mcp_pb2`처럼 패키지 밖의 이름으로 불러오기 때문이다. 이렇게 두면 `from aiagenthub_contract_check import ext_mcp_pb2`로 만들어진다. proto의 `package`는 그대로라 게이트웨이와 주고받는 이름은 같다.
- `.pyi`도 함께 만들어 커밋했다. 없으면 `ty`가 `ext_mcp_pb2.McpRequest`를 찾지 못한다. `google.protobuf` 자체에는 타입 정보가 없어서 `struct_pb2.Struct`를 직접 쓰면 `ty`가 막는다. `metadata_context`는 dict로 넣는다(`tests/test_ext_mcp.py`).
- 만든 코드는 `grpcio-tools` 1.86.1, protobuf 생성 판 7.35.1이다. 설치된 `protobuf` 7.37.1에서 불러와진다.

### 정한 것

- **검사 서비스의 이미지는 따로 두지 않는다.** `runtime`, `expense-ledger`, `migrate`가 이미 한 이미지를 쓰고, 서비스를 가르는 것은 컨테이너마다 주는 변수와 네트워크다. 이미지가 하나면 폐쇄망으로 옮길 것도, 의존성 검사(`uv pip check`)도 하나다. 치르는 값은 `runtime`의 이미지에 `grpcio`가, 검사 서비스의 컨테이너에 DB 드라이버가 들어 있다는 것이다. 자격증명은 이미지에 없다.
- **붙이는 원본은 `CONTEXT_PACKAGES_DIR`로 바꾼다.** 구성 밖(`.env`, 셸)에서는 이 값이 붙일 디렉터리이고(비우면 `packages/context`), 컨테이너 안에서는 언제나 `/app/packages/context`다. 계약의 뜻("컨텍스트 패키지의 디렉터리", 기본값 `packages/context`)과 같아서 이름을 하나 더 만들지 않았다. 종단 시험의 `stack`은 `.env.example`에 있는 이름을 셸에서 지우고 띄우므로 셸의 값이 새지 않고, 시험이 설정으로 줄 수 있다.
- `CONTEXT_PACKAGE`는 구성에 `finance-budget`으로 박았다. 패키지가 하나뿐이다.
- `compose.e2e.yaml`과 `compose.cloud.yaml`은 고치지 않았다. 붙이기가 바탕 구성에 있어 둘 다 그대로 물려받는다.

### 검증

- `uv lock --check` 통과.
- `make check`: `== 결과: 통과` (pytest 368 passed).
- `make check-integration`: 158개 가운데 새로 쓴 시험 둘이 처음에 실패했다(쓰기가 `EROFS`가 아니라 `EACCES`로 거부됐다. 파일의 주인이 달라서다). 시험이 거부와 읽기 전용으로 붙었는지를 따로 보게 고친 뒤 그 둘을 다시 돌려 통과했다. 나머지 156개는 처음에 통과했다.
- `make e2e`: 26 passed.
- 띄운 `runtime`과 `expense-ledger`에서 `import aiagenthub_context`가 되고, `CONTEXT_PACKAGES_DIR` 아래의 `finance-budget/package.yaml`이 저장소의 것과 같게 읽히고, 고치기, 새 파일 만들기, 지우기가 거부되고, `/proc/self/mounts`에 `ro`로 붙어 있다(`infra/tests/test_compose.py`).
- 이미지 안에서 `grpc`, `yaml`, `mcp`, `aiagenthub_contract_check`와 만든 코드가 불러와진다(같은 파일).
- 만든 코드로 gRPC 서버와 클라이언트를 루프백에서 띄워 통과와 거부를 한 번씩 주고받는다(`services/gateway/contract-check/tests/test_ext_mcp.py`. `make check`에 든다).

### 가정한 것, 확인하지 못한 것

- T-041~T-045의 작업 파일을 읽고 의존성을 골랐다. 그 구현이 실제로 무엇을 불러올지는 알 수 없다. 표준 라이브러리와 위에 선언한 것으로 된다고 봤다.
- 검사 서비스의 건강 확인은 다른 서비스처럼 소켓으로 볼 수 있다고 보고 `grpcio-health-checking`을 넣지 않았다.
- arm64 이미지는 만들어 보지 않았다. `grpcio`의 aarch64 휠이 잠겨 있는 것만 봤다.
- GitHub CI의 결과는 PR에서 본다.

### 뒤의 작업에 전하는 것

- T-041, T-044: 뼈대의 `__init__.py`는 한 줄짜리 docstring이다. 채우면 된다. `services/gateway/contract-check/README.md`와 `tests/test_ext_mcp.py`는 이 작업이 만들었고 T-044가 이어 쓴다.
- T-042, T-043: `CONTEXT_PACKAGES_DIR`(둘 다)과 `CONTEXT_PACKAGE`(`expense-ledger`)가 이미 컨테이너에 들어간다. `infra/`를 고칠 일이 없다.
- T-045: `contract-check` 컨테이너는 `aiagenthub-python:local` 이미지에 `command: [python, -m, aiagenthub_contract_check, --host, 0.0.0.0]`으로 띄운다. 패키지 붙이기는 `runtime`의 것과 같은 모양으로 쓴다. `infra/tests/test_compose.py`의 `USERS`에 검사 서비스를 넣으면 계약의 변수 검사가 그 컨테이너도 본다(M2의 표까지 읽게 고쳐 뒀다).
- T-047: 고친 패키지로 다시 띄우려면 `stack`의 설정에 `CONTEXT_PACKAGES_DIR`을 준다. `compose.e2e.yaml`은 고치지 않아도 된다.
