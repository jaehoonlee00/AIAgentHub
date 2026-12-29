# 모듈 지도

경로별로 무엇을 두고 어느 역할이 맡는지 정한다. 병렬 작업의 충돌을 막는 기준이다.

T-004에서 확정했다. 이 뒤로는 ADR과 함께만 바꾼다. 디렉터리는 해당 작업이 시작될 때 만든다. M1에서 모듈들이 만나는 방식은 `docs/architecture/m1.md`에 있다.

| 경로 | 내용 | 기준 구조의 자리 | 기본 담당 역할 |
|---|---|---|---|
| `apps/console/` | 운영 콘솔, 채팅 화면 | L6 업무 앱 | `frontend-dev` |
| `services/api/` | 진입 API. 세션, 스트리밍, 재개, 도구 토큰 서명. 하네스와 한 프로세스로 돈다(ADR-T004-01) | L3 진입 API | `backend-dev` |
| `services/harness/` | 하네스 설정, 모델별 프로필, 트레이스 전송, 컨텍스트 컴파일러(M1에는 없음) | L4 하네스 | `backend-dev` |
| `services/gateway/` | agentgateway의 설정(운영, 시험)과 설정 검사, 감사 기록. 승인과 자격증명 주입은 M1에 없음 | L2 도구 경계 | `backend-dev` |
| `services/mcp-servers/` | 사내 MCP 서버 (서버마다 하위 디렉터리) | L2 MCP 서버 | `backend-dev` |
| `packages/agent-defs/` | 플랫폼 위에서 도는 에이전트의 정의 (지침, 스킬, 도구 목록) | L5 | `product-planner` |
| `packages/context/` | 컨텍스트 패키지 (의미 모델 YAML). M1에는 없음 | 데이터·지식, 지점 A | `architect` |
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
