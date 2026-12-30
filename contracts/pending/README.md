# 구현과 함께 옮길 계약

여기의 파일은 M3에서 **정한 내용**이다. 아직 제자리에 있지 않을 뿐이다. 그 계약을 구현하는 서비스는 구현 PR에서 이 파일을 제자리로 옮긴다. 상대편을 흉내 내는 시험은 옮겨지기 전에도 여기의 파일을 따른다. 설계는 `docs/architecture/m3.md`, 이렇게 두는 이유는 `docs/decisions/ADR-T034-05-pending-contracts.md`에 있다.

계약은 구현보다 먼저 병합하는 것이 규칙이다(`contracts/README.md`). 그런데 아래 넷은 구현 쪽의 사본이나 결과를 시험이 글자까지 견주거나 시험이 그대로 실행하므로, 계약만 먼저 고치면 `make check`가 실패한다. 그래서 정한 내용을 여기에 두고, 구현하는 PR이 계약과 구현을 한 번에 바꾼다.

| 여기의 파일 | 옮길 자리 | 함께 바꿀 것 | 견주는 시험 |
|---|---|---|---|
| `db/ledger.sql` | `contracts/db/ledger.sql` | `db/`의 마이그레이션, 접속 역할 `ledger_intake`와 `ledger_writer`와 그 권한(`contracts/db/README.md`의 "전용"), 원장을 처음으로 되돌리는 명령 | `db/`의 시험, 원장 MCP 서버와 하네스의 시험(이 파일을 그대로 실행한다) |
| `context/bindings.json` | `contracts/context/bindings.json` | `libs/context/`의 사본, 원장 MCP 서버가 `budget_allocated`를 읽는 문장 | `libs/context/tests/test_copies.py` |
| `tools/expense-ledger.json` | `contracts/tools/expense-ledger.json` | 원장 MCP 서버의 사본 `tools.json`과 두 도구의 구현, 하네스의 시험 | `services/mcp-servers/expense-ledger/tests/test_units.py` |
| `gateway/reference-config.yaml` | `contracts/gateway/reference-config.yaml` | `services/gateway/`의 두 설정, 설정 검사, 검사 서비스(정책과 통제 선언) | `services/gateway/check_config.py` |

## 옮기는 순서

위에서 아래로 옮긴다. 앞의 것이 `main`에 있어야 뒤의 것이 돈다. 작업으로 나눈 순서는 `docs/architecture/m3.md` 9절에 있다.

1. `db/ledger.sql`과 `context/bindings.json`은 한 PR이 함께 옮긴다. 표가 생기고, 편성을 읽는 문장이 전용을 더하고 뺀다. 전용이 한 건도 없으면 값은 M2와 같다. 그래서 이 PR 뒤에도 M1과 M2의 기준은 그대로 통과한다.
2. `tools/expense-ledger.json`은 접수 도구와 상태 도구를 구현하는 PR이 옮긴다. **이 PR은 게이트웨이의 기준 설정과 두 설정에 `backendAuth: {passthrough: {}}`도 함께 넣는다**(`gateway/reference-config.yaml`에서 그 항목만. 이 파일은 지우지 않고 3번이 나머지를 옮기며 지운다). 접수 도구는 도구 토큰이 없으면 `isError`이고 게이트웨이는 이 설정이 있어야 토큰을 넘기므로, 빠지면 게이트웨이를 거친 전용 신청이 모두 실패하고 AC-M2-10의 종단 시험(`evals/e2e/contract/`)이 깨진다. 조회 도구는 토큰을 보지 않아 먼저 들어가도 달라지는 것이 없다. `X-Tool-Step-Id`는 하네스가 보내기 전이므로 그 종단 시험이 헤더로 더한다. 이 PR이 병합된 때부터 다음 PR이 병합될 때까지 `request_budget_transfer`는 진짜 신청을 만들지만 시연 에이전트에는 허용되지 않고, 정책도 걸려 있지 않다. 이 사이에 부를 수 있는 것은 시험용 에이전트(`expense-tester`. 시험 설정에만 있다)뿐이다. 운영 설정의 허용 규칙은 3번이 바꾼다. 이 PR은 `services/gateway/`의 설정을 고치므로 그 경로를 `owns`에 넣고 `security-reviewer` 검토를 받는다.
3. `gateway/reference-config.yaml`은 검사 서비스에 정책과 통제 선언을 넣는 PR이 옮긴다. 정책이 걸리는 것과 시연 에이전트에 전용 신청이 허용되는 것이 **같은 PR에서** 일어나야 한다. 허용만 먼저 들어가면 누구나 신청할 수 있는 사이가 생긴다.

## 옮기는 방법

- 파일을 통째로 옮긴다(예외는 위 2번의 `passthrough` 한 항목이다). 옮기면서 내용을 바꾸지 않는다. 바꿔야 하면 그 PR에서 `architect` 검토를 받고 이유를 PR 설명에 적는다.
- 옮긴 파일은 여기서 지운다. 넷을 다 옮기면 이 디렉터리를 지운다.
- 넷 모두 인증, 권한, 도구 경계에 닿는다. 옮기는 PR은 `architect`와 `security-reviewer` 검토를 받는다(`docs/03-workflow.md`의 "계약 먼저").
- 제자리의 글(`contracts/gateway/README.md`, `contracts/tools/README.md`, `contracts/db/README.md` 등)에는 M3의 약속이 이미 적혀 있고 "M3부터"라고 표시했다. 옮기는 PR은 그 글을 고치지 않아도 된다. 구현하다 글과 다르게 해야 하면 `architect` 검토를 받는다.

## 확인한 것

- `tools/expense-ledger.json`을 제자리에 놓은 사본으로 `scripts/check_contracts.py`를 돌려 통과했다. 지금의 파일과 다른 곳은 `request_budget_transfer`의 설명과 출력, 새 도구 `get_transfer_requests`뿐이다.
- `gateway/reference-config.yaml`에서 지금의 파일과 다른 곳은 다섯이다. `backendAuth`의 `passthrough`, `localRateLimit`, 감사 기록과 검사 서비스에 넘기는 `step_id`, 허용 규칙의 두 도구, 주석. 앞의 넷은 같은 글을 임시 설정에 넣어 agentgateway 1.8.1에 띄워 보았다(`docs/architecture/m3.md` 10절). 이 파일 그대로를 띄워 보지는 않았다.
- `db/ledger.sql`은 PostgreSQL 16.16에서 돌려 보았다(18이 아니다). 표와 방아쇠가 만들어지고, `contracts/db/README.md`의 "전용"에 적은 권한을 준 세 역할로 넣기와 바꾸기를 해 보아 막아야 할 것이 막혔다(`docs/architecture/m3.md` 10절).
- `context/bindings.json`은 설명의 글 한 줄만 다르다. 형식은 `bindings.schema.json`에 맞는다.
