# 모듈 지도

경로별로 무엇을 두고 어느 역할이 맡는지 정한다. 병렬 작업의 충돌을 막는 기준이다.

T-004에서 확정했다. 이 뒤로는 ADR과 함께만 바꾼다. 디렉터리는 해당 작업이 시작될 때 만든다. 모듈들이 만나는 방식은 `docs/architecture/m1.md`, `docs/architecture/m2.md`, `docs/architecture/m3.md`, `docs/architecture/m4.md`에 있다. M2에서 더한 줄의 이유는 `docs/decisions/ADR-T034-06-module-map-m2.md`에, M3에서 더하고 고친 줄의 이유는 `docs/decisions/ADR-T083-04-approval-desk-and-writer.md`에, M4에서 나눈 `apps/console/`의 이유는 `docs/decisions/ADR-T128-01-console-server-holds-tokens.md`에 있다.

| 경로 | 내용 | 기준 구조의 자리 | 기본 담당 역할 |
|---|---|---|---|
| `apps/console/web/` | 콘솔의 화면(M4부터). 로그인, 대화, 승인함, 처리 기록. 브라우저에서 돈다 | L6 업무 앱 | `frontend-dev` |
| `apps/console/server/` | 콘솔의 서버(M4부터). 사람을 로그인시키고, 토큰을 쥐고, 정해진 요청만 두 서비스로 넘긴다. 권한을 판정하지 않는다. 네트워크를 가르는 TCP 중계(`api-hop`)도 같은 묶음의 다른 실행 파일이다. 고치는 PR은 `security-reviewer` 검토를 받는다 | L6 업무 앱 | `backend-dev` |
| `services/api/` | 진입 API. 세션, 스트리밍, 재개, 도구 토큰 서명. 하네스와 한 프로세스로 돈다(ADR-T004-01) | L3 진입 API | `backend-dev` |
| `services/harness/` | 하네스 설정, 모델별 프로필, 트레이스 전송, 컨텍스트 컴파일러(M2부터. 정의를 모델 호출에 붙이는 미들웨어) | L4 하네스 | `backend-dev` |
| `services/gateway/` | agentgateway의 설정(운영, 시험)과 설정 검사, 감사 기록. 승인은 여기가 아니라 `services/approvals/`가 맡는다(M3부터). 자격증명 주입은 아직 없음 | L2 도구 경계 | `backend-dev` |
| `services/gateway/contract-check/` | 행동 계약의 검사 서비스(M2부터). 게이트웨이가 도구 호출마다 묻는다. M3부터 정책(OPA)에도 묻고 통제 선언을 지킨다 | L2 도구 경계, 지점 C | `backend-dev` |
| `services/approvals/` | 승인 창구(M3부터). 사람이 기다리는 전용 신청을 보고 승인하거나 거절한다. 정책에 묻고, 기록을 남기고, 원장 쪽의 실행 서비스를 부른다. DB에 닿지 않는다. 에이전트가 닿지 못하는 네트워크에 둔다 | 횡단 통제의 승인 | `backend-dev` |
| `services/mcp-servers/` | 사내 MCP 서버 (서버마다 하위 디렉터리). 원장의 전용을 실행하는 서비스(`expense-ledger-writer`. M3부터)도 원장 서버의 디렉터리에 둔다. 같은 코드 묶음의 다른 실행 파일이고 MCP 서버는 아니다 | L2 MCP 서버 | `backend-dev` |
| `packages/agent-defs/` | 플랫폼 위에서 도는 에이전트의 정의 (지침, 스킬, 도구 목록) | L5 | `product-planner` |
| `packages/context/` | 컨텍스트 패키지 (의미 모델 YAML. 패키지마다 하위 디렉터리). M2부터 | 데이터·지식, 지점 A | `architect` |
| `packages/policy/` | 정책(OPA의 Rego), 정책의 자료(합성 사용자, 역할, 책임지는 부서, 한도), 통제 선언(통제를 거쳐야 하는 도구). M3부터. 고치는 PR은 `security-reviewer` 검토를 받는다 | 횡단 통제의 정책 | `architect` |
| `libs/context/` | 컨텍스트 패키지를 읽고, 검사하고, 고르고, 식을 계산하는 파이썬 라이브러리와 검사 명령(M2부터). 하네스, MCP 서버, 검사 서비스가 함께 쓴다. 서비스가 아니다 | 데이터·지식 | `backend-dev` |
| `contracts/` | API 명세, 스키마, 이벤트 형식 | 모듈 사이의 약속 | `architect` |
| `db/` | 마이그레이션, 시드, 합성 데이터 | L3 세션·상태 | `db-dev` |
| `infra/` | 로컬 실행 구성, 배포 구성, 샌드박스, 관측 스택, 신원·정책·금고 | L3 샌드박스, 횡단 통제 | `platform-dev` |
| `evals/` | 시나리오 종단 테스트, 평가셋, 시험용 가짜 서버와 시험용 에이전트 정의 | 횡단 통제의 평가 | `qa-engineer` |
| 루트의 `pyproject.toml`, `uv.lock` | 파이썬 워크스페이스와 고정된 의존성. 의존성을 바꾸는 작업은 한 번에 하나만 돌린다 | | `platform-dev` |
| `docs/prd/` | PRD, 시나리오 | | `product-planner` |
| `docs/architecture/` | 아키텍처 문서 | | `architect` |
| `docs/decisions/` | ADR | | 결정한 역할 |
| `docs/backlog/` | 작업 파일 | | `product-planner` |
| `.github/`, `scripts/`, `Makefile` | CI와 검사 스크립트 | | `platform-dev` |
| `.claude/`, `CLAUDE.md`, `docs/00`~`04` | 에이전트 규칙 | | `architect` (L0에 닿으면 사람) |

`packages/agent-defs/`는 이 플랫폼이 실행할 에이전트의 정의다. 이 저장소를 개발하는 에이전트의 정의인 `.claude/agents/`와 다르다.
