---
id: T-085
title: M3의 워크스페이스, 의존성, 이미지
role: platform-dev
status: todo
phase: 4
milestone: M3
depends_on: []
owns: [pyproject.toml, uv.lock, services/approvals/pyproject.toml, services/approvals/src/aiagenthub_approvals/__init__.py, services/mcp-servers/expense-ledger/pyproject.toml, services/gateway/contract-check/pyproject.toml, infra/images/, scripts/tests/test_workspace.py, services/api/tests/test_api.py, evals/e2e/failure_boundary/test_ac16_secrets.py]
---

## 목표

M3의 서비스 작업 셋(원장 MCP 서버의 접수 도구, 실행 서비스, 승인 창구)과 검사 서비스의 작업이 `uv.lock`에서 부딪히지 않게, 그것들이 쓸 의존성과 새 워크스페이스 구성원을 먼저 넣는다. 의존성을 바꾸는 작업은 한 번에 하나만 돌린다(`docs/04-module-map.md`).

## 산출물

- 워크스페이스 구성원 `services/approvals`(패키지 이름 `aiagenthub_approvals`). 빈 패키지와 `pyproject.toml`만 둔다. 코드는 T-092가 쓴다.
- 계약이 요구하는 의존성. 무엇이 필요한지는 계약에서 읽어 정한다. 원장 MCP 서버의 도구 토큰 검증(`contracts/tools/README.md`의 "신원을 쓰는 도구"), 실행 서비스의 HTTP 서버(`contracts/approvals/writer.openapi.yaml`), 승인 창구의 HTTP 서버와 OPA, 실행 서비스를 부르는 클라이언트(`contracts/approvals/`), 검사 서비스가 OPA를 부르는 클라이언트(`contracts/policy/README.md`). 이미 워크스페이스에 고정된 것(진입 API의 것, 개발 도구의 것)을 같은 판으로 쓴다. 쓰이지 않을 것은 넣지 않는다.
- 파이썬 이미지(`infra/images/python.Dockerfile`)에 새 구성원이 깔린다.
- T-086이 새 DB 역할 둘의 비밀번호(`LEDGER_INTAKE_DB_PASSWORD`, `LEDGER_WRITER_DB_PASSWORD`)를 `python -m aiagenthub_db`의 필수 값으로 만든다. T-086과 T-088이 함께 돌 때 T-086이 T-088의 경로를 깨뜨리지 않게, 깨질 곳 둘을 먼저 맞춘다.
  - `db/` 밖에서 그 명령을 직접 부르는 시험은 `services/api/tests/test_api.py` 하나다. 두 값을 미리 준다. 지금의 명령은 남는 변수를 무시하므로 먼저 넣어도 달라지는 것이 없다. 역할을 지우는 곳(`DROP ROLE IF EXISTS`)에 새 역할 둘을 더한다.
  - `evals/e2e/failure_boundary/test_ac16_secrets.py`는 `secrets.env`의 이름을 `LOCAL_SECRETS`와 글자대로 견준다. T-086이 `make_secrets.py`에 비밀번호 둘을 더하면 실패하고, 이름을 목록에 먼저 넣어도 실패한다. 찾는 목록을 파일에서 얻게 고친다(`secrets.env`의 이름에서 `NOT_SECRET`을 뺀 것. 지금의 넷은 반드시 들어 있어야 한다). 새 비밀이 생기면 저절로 찾는 목록에 든다. 기준(비밀이 어디에도 남지 않는다)을 무르게 하지 않는다.
- 새로 들어온 의존성(딸린 것까지)의 라이선스를 허용 목록(`docs/02-decision-policy.md`)과 견준 표를 PR 설명에 적는다.

## 완료 기준

- `uv sync --locked --all-packages`가 되고 `make check`, `make check-integration`, `make e2e`가 통과한다. 이미지를 지어 `python -c "import aiagenthub_approvals"`가 된다.
- 허용 목록 밖의 라이선스가 없다. 있으면 넣지 않고 멈춰 스레드에서 사람에게 묻는다.
- `security-reviewer`(비밀이 새는지 보는 시험을 고친다), `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus. 정해진 것을 넣는 일이다.
- OPA 바이너리를 받는 것은 T-087, OPA의 컨테이너와 이미지는 T-094가 한다. 여기서 하지 않는다.
- 단계 2(Keycloak의 토큰 검증, 금고에서 읽기)의 의존성은 넣지 않는다. T-104가 무엇이 필요한지 정한다.
- 서비스 작업이 여기서 빠뜨린 의존성을 발견하면 그 작업이 자기 PR에서 넣되, 그때 `uv.lock`을 고치는 다른 작업이 돌고 있지 않은지 조정자에게 확인한다.

## 결과

(끝낼 때 채운다)
