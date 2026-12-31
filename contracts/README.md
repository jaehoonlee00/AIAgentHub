# 계약

모듈 사이의 약속을 두는 곳이다. API 명세, 스키마, 이벤트와 기록의 형식이 여기에 있다. 개발 에이전트는 다른 모듈의 코드가 아니라 이 디렉터리를 보고 구현한다.

## 규칙

- 계약은 구현보다 먼저 `main`에 병합한다. DB의 표 정의(`contracts/db/*.sql`)는 예외로, 마이그레이션과 한 PR에 담는다. 이유와 방법은 `docs/03-workflow.md`의 "병렬로 일하는 방식"에 있다.
- 구현 쪽의 사본이나 설정과 시험·검사가 견주는 파일도 구현과 한 PR에서 바꾼다. 도구 파일(`tools/expense-ledger.json`), 에이전트 정의의 스키마(`agent-def/agent.schema.json`), 컨텍스트 패키지의 스키마(`context/package.schema.json`)와 코드와 만나는 이름(`context/bindings.json`), 게이트웨이의 기준 설정(`gateway/reference-config.yaml`)이 그렇다. 파일마다의 사본과 견주는 시험은 `docs/03-workflow.md`의 같은 절에 있다. 구현보다 먼저 정해 둘 내용이 있으면 `pending/`을 만들어 두고 구현 PR이 제자리로 옮긴다. 비면 지운다(ADR-T034-05). M3 단계 1의 것은 T-094가 마지막 파일을 옮기면서 지웠다. 단계 2의 것은 셋이다. 게이트웨이의 기준 설정과 정책의 판정(`policy/result.schema.json`. 둘 다 T-106이 옮긴다), 실행 서비스의 명세(`approvals/writer.openapi.yaml`. 서비스의 시험이 코드의 목록을 구현과 견준다. T-107이 옮긴다)다. 옮겨진 파일은 `pending/`에 없다. 셋 다 옮겨진 뒤 T-108이 남은 `pending/README.md`와 이 문장을 정리한다.
- 이 디렉터리를 바꾸는 PR은 `architect` 검토를 받는다.
- 계약을 바꿀 때는 영향을 받는 모듈을 PR 설명에 적고, 그쪽에 필요한 작업을 `docs/backlog/inbox/`에 제안한다.
- 호환성을 깨는 변경은 ADR을 남긴다.
- 기계가 읽을 수 있는 형식으로 쓴다(API는 OpenAPI, 데이터는 JSON Schema). 테스트에서 계약과 구현의 일치를 검사할 수 있어야 한다.

## 구성

| 경로 | 약속 | 만드는 쪽 → 쓰는 쪽 |
|---|---|---|
| `common.md` | 오류 형식, 설정, 로깅, 식별자 | 모두 |
| `api/openapi.yaml` | 진입 API | `services/api/` → 업무 앱, `evals/` |
| `harness/` | 하네스의 파이썬 인터페이스와 이벤트 형식 | `services/harness/` → `services/api/` |
| `agent-def/` | 에이전트 정의의 형식 | `packages/agent-defs/` → `services/harness/` |
| `tools/` | MCP 도구의 입력과 출력 | `services/mcp-servers/` → `services/harness/` |
| `gateway/` | 토큰, 허용 규칙, 행동 계약의 검사와 판정 기록, 감사 기록 | `services/api/`, `services/harness/` → `services/gateway/` → `evals/` |
| `db/` | 표와 접속 역할 | `db/` → `services/api/`, `services/mcp-servers/` |
| `telemetry/` | 트레이스의 스팬과 속성 | `services/harness/` → Langfuse, `evals/` |
| `context/` | 컨텍스트 패키지의 형식, 판, 고르는 규칙, 코드와 만나는 이름 | `packages/context/` → `services/harness/`, `services/mcp-servers/`, `services/gateway/` |
| `policy/` | 정책의 물음과 판정, 자료, 통제 선언 (M3부터) | `packages/policy/` → OPA → `services/gateway/contract-check/`, `services/approvals/` |
| `approvals/` | 승인 창구의 API와 기록, 전용의 실행 서비스 (M3부터) | `services/approvals/`, `services/mcp-servers/expense-ledger/` → 승인권자, `evals/` |
| `identity/` | 사람의 신원. 로그인 토큰을 확인하는 방법, 역할과 부서, 세션의 소유자 (M3 단계 2부터) | Keycloak(`infra/`) → `services/api/`, `services/approvals/` |
| `vault/` | 금고에서 읽는 원장의 자격증명 (M3 단계 2부터) | OpenBao(`infra/`) → `services/mcp-servers/expense-ledger/` |

전체 그림과 수용 기준 대응표는 `docs/architecture/m1.md`, `docs/architecture/m2.md`, `docs/architecture/m3.md`에 있다.
