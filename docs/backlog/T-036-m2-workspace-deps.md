---
id: T-036
title: M2의 워크스페이스, 의존성, 이미지, 패키지 붙이기
role: platform-dev
status: todo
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

(끝낼 때 채운다)
