# 구현과 함께 옮길 계약

여기의 파일은 M2에서 **정한 내용**이다. 아직 제자리에 있지 않을 뿐이다. 그 계약을 구현하는 서비스는 제자리의 파일을 읽고, 구현 PR이 이 파일을 제자리로 옮긴다. 상대편을 흉내 내는 시험(하네스와 검사 서비스가 쓰는, `query_budget_metric`을 흉내 내는 MCP 서버)은 옮겨지기 전에도 여기의 파일을 따른다. 설계는 `docs/architecture/m2.md`, 이렇게 두는 이유는 `docs/decisions/ADR-T034-05-pending-contracts.md`에 있다.

계약은 구현보다 먼저 병합하는 것이 규칙이다(`contracts/README.md`). 그런데 아래 넷은 구현 쪽의 사본이나 결과를 시험이 글자까지 견주므로, 계약만 먼저 고치면 `make check`가 실패한다. 그래서 정한 내용을 여기에 두고, 구현하는 PR이 계약과 구현을 한 번에 바꾼다.

| 여기의 파일 | 옮길 자리 | 함께 바꿀 것 | 견주는 시험 |
|---|---|---|---|
| `tools/expense-ledger.json` (T-042가 옮겼다. 여기에 없다) | `contracts/tools/expense-ledger.json` | 원장 MCP 서버의 사본 `tools.json`과 도구의 구현 | `services/mcp-servers/expense-ledger/tests/test_units.py` |
| `agent-def/agent.schema.json` | `contracts/agent-def/agent.schema.json` | 하네스의 사본 `agent.schema.json`과 `context`를 읽는 코드 | `services/harness/tests/test_settings.py` |
| `gateway/reference-config.yaml` | `contracts/gateway/reference-config.yaml` | `services/gateway/`의 두 설정, 설정 검사, 검사 서비스 | `services/gateway/check_config.py` |
| `db/app-context-packages.sql` | `contracts/db/app.sql`의 끝 | `db/`의 마이그레이션과 `runtime` 역할의 권한 | `db/`의 시험 |

## 옮기는 방법

- 파일을 통째로 옮긴다. 옮기면서 내용을 바꾸지 않는다. 바꿔야 하면 그 PR에서 `architect` 검토를 받고 이유를 PR 설명에 적는다.
- 옮긴 파일은 여기서 지운다. 넷을 다 옮기면 이 디렉터리를 지운다.
- `tools/expense-ledger.json`과 `gateway/reference-config.yaml`은 서로 기다린다. 새 도구 `query_budget_metric`이 원장 MCP 서버에 생긴 뒤에 게이트웨이의 허용 규칙에 넣는다. 순서는 `docs/architecture/m2.md` 9절에 있다.
- `gateway/reference-config.yaml`을 옮기는 PR은 `architect`와 `security-reviewer` 검토를 받는다(`docs/03-workflow.md`의 "계약 먼저").

## 확인한 것

- `tools/expense-ledger.json`을 제자리에 놓은 사본으로 `scripts/check_contracts.py`를 돌려 통과했다. 지금의 파일과 다른 곳은 새 도구 `query_budget_metric`과 `get_budget_status`의 출력(설명, `definitions`, `context`)뿐이다.
- `gateway/reference-config.yaml`은 주소만 바꿔 agentgateway 1.8.1에 띄워 보았다(`docs/architecture/m2.md` 10절).
- `agent-def/agent.schema.json`의 문법과 예시는 `make check`가 본다. 이 디렉터리의 `*.schema.json`도 계약 검사가 훑는다.
- `db/app-context-packages.sql`은 돌려 보지 않았다.
