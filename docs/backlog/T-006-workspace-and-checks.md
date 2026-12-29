---
id: T-006
title: 패키지 뼈대와 검사 명령
role: platform-dev
status: done
phase: 4
milestone: M1
depends_on: [T-005]
owns: [pyproject.toml, uv.lock, scripts/, Makefile, .github/, .gitignore, services/, db/, evals/, .claude/agents/platform-dev.md, docs/architecture/m1.md, contracts/gateway/README.md, README.md]
---

## 목표

뒤의 모듈 작업들이 서로 기다리거나 같은 파일을 고치지 않게, 패키지와 의존성과 검사 명령을 한 번에 만든다. `docs/architecture/m1.md` 8절의 준비 작업 가운데 파이썬과 검사 쪽이다. Compose와 키 생성은 T-009가 한다.

## 산출물

- uv 워크스페이스. `uv.lock`은 하나다.

| 경로 | 패키지 | 실행 명령 |
|---|---|---|
| `services/api/` | `aiagenthub_api` | `python -m aiagenthub_api` |
| `services/harness/` | `aiagenthub_harness` | 없음 (진입 API가 부른다) |
| `services/mcp-servers/expense-ledger/` | `expense_ledger` | `python -m expense_ledger` |
| `db/` | `aiagenthub_db` | `python -m aiagenthub_db` |
| `evals/` | `aiagenthub_evals` | T-015가 정한다 |

- 뒤의 작업이 쓸 의존성을 여기서 모두 넣는다. 버전은 `docs/spikes/stack-check.md`의 것으로 고정한다. 거기에 없는 것(JWT 서명, YAML 읽기, HTTP 클라이언트, OTLP 메시지 해석 등)은 간접 의존성까지 라이선스가 허용 목록 안인지 확인하고 넣는다. `langfuse` 패키지는 넣지 않는다(ADR-T004-04).
- `aiagenthub_harness`에 `contracts/harness/README.md`의 파이썬 정의를 그대로 넣는다. `open_harness`는 `NotImplementedError`를 낸다.
- 다른 실행 명령은 아직 구현되지 않았다고 밝히고 0이 아닌 코드로 끝난다.
- 계약 검사(`make check`에 포함). `contracts/`의 JSON Schema와 OpenAPI의 문법, 스키마 안의 예시, 도구 파일이 유효한지 본다. `packages/agent-defs/*/agent.yaml`이 있으면 스키마, `id`와 디렉터리 이름, 도구 이름이 `contracts/tools/`에 있는지도 본다.
- `contracts/gateway/README.md`에 게이트웨이 컨테이너의 약속을 더한다. T-009와 T-011이 이것을 보고 동시에 만든다.
  - 시작 명령은 `services/gateway/entrypoint.sh`이고 표준 출력과 `AUDIT_LOG_PATH`에 함께 쓴다. 이미지에 셸이 있어야 한다.
  - `entrypoint.sh`와 `config.yaml`은 이미지에 넣지 않고 하나씩 읽기 전용으로 붙인다.
  - 컨테이너의 작업 디렉터리는 `/etc/agentgateway`다. `config.yaml`, `jwks.json`, `entrypoint.sh`가 모두 그 자리에 놓인다. 시험 설정도 `config.yaml`이라는 이름으로 붙인다.
  - `entrypoint.sh`는 `AGENTGATEWAY_BIN`이 있으면 그 실행 파일을, 없으면 `PATH`의 `agentgateway`를 쓴다.
- pytest 표시 둘. `integration`은 DB, 게이트웨이 실행 파일, Docker가 필요한 시험에 붙인다. `e2e`는 전체를 띄우는 시험에 붙인다(T-017부터 쓴다). `make check`는 둘 다 빼고 돈다.
- `make check-integration`: `integration` 시험만 돌린다. 시험용 PostgreSQL 컨테이너를 빈 상태로 띄우고 끝나면 지운다. 비밀번호와 포트는 매번 새로 정한다. agentgateway 1.8.1 실행 파일은 공식 배포에서 받아 SHA-256을 맞추고 커밋하지 않는 캐시에 둔다. 시험에는 아래 변수로 알려 준다.

| 변수 | 내용 |
|---|---|
| `TEST_DATABASE_ADMIN_URL` | 관리 역할의 접속 주소. 시험은 자기 데이터베이스를 새로 만들어 쓴다 |
| `AGENTGATEWAY_BIN` | 실행 파일 경로 |

- agentgateway의 버전과 SHA-256은 `scripts/` 아래 파일 하나에 적는다. T-009의 이미지도 그 파일을 읽는다.
- CI에 `make check-integration`을 도는 job을 더한다. `Makefile`의 주석과 `.claude/agents/platform-dev.md`의 "CI는 `make check`만 부른다"를 실제에 맞게 고친다.
- `docs/architecture/m1.md`의 3절(시험을 어디서 돌릴지)과 8절(준비 작업의 순서)을 아래 참고의 결정에 맞게 고친다. `README.md`에 검사 명령을 적는다.

## 완료 기준

- `make check`가 통과한다. Docker 없이도 돈다.
- `make check-integration`이 통과한다. DB에 접속하는 시험과 게이트웨이 실행 파일의 버전을 확인하는 시험이 하나씩 있다.
- CI의 두 job이 초록이다.
- 계약 파일의 예시를 일부러 틀리게 고치면 `make check`가 실패한다(확인한 뒤 되돌린다).
- 네 패키지와 `evals/`를 불러올 수 있다. 새 의존성의 라이선스를 PR 설명에 표로 적었다.
- `.claude/agents/`, `docs/architecture/`, `contracts/`를 고쳤으므로 `architect` 검토를 받았다.

## 참고

- 어디서 무엇을 도는지는 이렇게 정했다. `make check`는 외부 구성요소 없이, `make check-integration`은 모듈 하나와 진짜 DB나 게이트웨이로, `make e2e`(T-017)는 Compose로 전체를 띄워 돈다. 셋 다 CI에서 돈다.
- `m1.md` 8절의 준비 작업 가운데 여기의 것만 다른 모듈보다 먼저 끝낸다. Compose의 틀(T-009)은 모듈들과 함께 진행한다. 모듈의 시험은 Compose를 쓰지 않는다.
- 의존성을 바꾸는 작업은 한 번에 하나만 돌린다(`docs/04-module-map.md`). 그래서 뒤의 작업에 필요한 것을 여기서 빠짐없이 넣는다.
- 클라우드 세션은 Docker 데몬이 꺼진 채 시작한다. root로 `dockerd`를 백그라운드에서 띄운다. IPv6가 없으면 agentgateway는 `IPV6_ENABLED=false`로 띄운다.

## 결과

- uv 워크스페이스와 패키지 다섯, 뒤의 작업이 쓸 의존성, 계약 검사(`scripts/check_contracts.py`), `make check-integration`, CI의 둘째 job을 만들었다. 게이트웨이 컨테이너의 약속은 `contracts/gateway/README.md`에, 시험을 돌리는 곳은 `docs/architecture/m1.md` 3절에 적었다.
- agentgateway의 버전과 SHA-256은 `scripts/agentgateway.env`에 있다. T-009의 이미지도 이 파일을 읽는다.
- 의존성은 137개이고(우리 패키지 포함) 모두 허용 목록 안이다. psycopg만 LGPL-3.0이다(ADR-0007). 표는 PR 설명에 있다.
- 검증: `make check`와 `make check-integration`이 통과했다. 계약을 어긋나게 고치는 경우 17가지가 실패로 잡히는 시험이 있고, 실제 계약 파일을 고쳐서도 확인한 뒤 되돌렸다. `docs/spikes/`의 두 확인 스크립트를 이 잠금 파일의 버전으로 돌려도 모두 통과한다.
- 정한 것: 비동기 시험은 `pytest-asyncio`의 자동 방식이다(표시 없이 `async def`로 쓴다). DB 마이그레이션 도구는 따로 넣지 않았다(psycopg로 SQL을 실행한다). `docs/spikes/`는 의존성을 따로 잠그는 버릴 코드라 타입 검사에서 뺐다.
- 확인하지 못한 것: macOS와 arm64에서는 돌려 보지 않았다. 배포 파일의 SHA-256만 맞춰 두었다.
