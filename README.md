# AIAgentHub

엔터프라이즈 Agentic AI 플랫폼을 오픈소스 기준으로 직접 세워 보는 사내 PoC·레퍼런스 구현이다. 개발은 여러 Claude 에이전트가 병렬로 하고, 사람은 최상위 결정만 내린다.

M1을 구현하는 중이다. 패키지의 뼈대와 검사 명령이 있고, 각 모듈의 구현은 `docs/backlog/`의 작업으로 진행한다.

## 구성

```
CLAUDE.md                     모든 에이전트 세션이 읽는 규칙
.claude/agents/               역할 정의 9개 (기획자, 설계자, 개발자 4종, QA, 리뷰어 2종)
.claude/settings.json         로컬 세션용 권한 규칙과 완료 전 검사 훅
docs/00-charter.md            목적, 성공 기준, 원칙
docs/01-architecture-baseline.md   기준 구조 (계층, 오픈소스 기준 스택)
docs/02-decision-policy.md    누가 무엇을 정하는지, 사람에게 묻는 기준과 방법
docs/03-workflow.md           단계, 병렬 작업 방식, 에이전트 사이의 소통
docs/04-module-map.md         경로별 내용과 담당 역할
docs/decisions/               결정 기록 (ADR). 최상위 결정이 들어 있다
docs/backlog/                 작업 파일. 첫 작업 5건이 들어 있다
contracts/                    모듈 사이의 약속
apps/console/                 운영 콘솔. 화면(Node로 만든다)과 서버(파이썬)
services/, db/, evals/        파이썬 패키지 (uv 워크스페이스, uv.lock은 하나)
prompts/                      프로젝트 지침과 시작 메시지
scripts/, Makefile            검사와 로컬 실행 명령
```

## 검사 명령

| 명령 | 도는 것 | 필요한 것 |
|---|---|---|
| `make check` | 키트 구조, 린트, 형식, 타입, 계약, 외부 구성요소가 필요 없는 시험 | uv, Node 22 |
| `make check-integration` | 진짜 PostgreSQL이나 agentgateway가 필요한 시험. 컨테이너를 새로 띄우고 끝나면 지운다 | uv, Docker |

시험 하나만 돌릴 때는 `uv run --all-packages pytest 경로`를 쓴다. `integration` 시험은 이 명령에서 빠진다. 폐쇄망에서는 `make check-integration`을 부르는 셸의 환경 변수 `POSTGRES_IMAGE`와 `AGENTGATEWAY_DOWNLOAD_BASE`로 내려받는 곳을 바꾼다(`.env`는 읽지 않는다).

## 에이전트가 일하는 두 가지 방식

| | Claude 프로젝트 | Claude Code 에이전트 팀 |
|---|---|---|
| 어디서 | claude.ai/code 또는 데스크톱 앱의 Code 탭 | 내 PC의 터미널 |
| 구조 | 조정자 대화 하나가 스레드를 병렬로 띄운다 | 리드 세션 하나가 팀원 세션을 띄운다 |
| 에이전트 사이의 소통 | 스레드는 조정자에게 보고한다. 서로 직접 대화하지 않는다 | 팀원끼리 직접 메시지를 주고받는다 |
| 작업 격리 | 스레드마다 저장소를 따로 복제하고 브랜치와 PR을 따로 낸다 | 같은 작업 폴더를 함께 쓴다 |
| PC를 꺼도 | 계속 돈다 | 멈춘다 |
| 맞는 일 | 병렬 개발, 며칠에 걸친 진행 | 기획·설계 토론, 여러 계층에 걸친 기능 하나 |

주 경로는 Claude 프로젝트다. 에이전트 팀은 서로 반박하며 다듬어야 하는 기획·설계 단계에 쓴다.

## 시작하기 A: Claude 프로젝트

**준비**

1. [claude.ai/code/projects/browse](https://claude.ai/code/projects/browse)에서 New project 버튼이 보이는지 확인한다. 보이지 않으면 계정이나 조직에서 Projects가 켜져 있지 않은 것이다.
2. Claude에 GitHub 계정이 연결돼 있고, Claude GitHub App이 이 저장소에 설치돼 있어야 한다. 프로젝트를 만드는 창에서 저장소가 보이지 않으면 GitHub의 앱 설치 설정에서 이 저장소를 추가한다.

**프로젝트 만들기**

3. New project를 누르고 채운다.
   - Name: `AIAgentHub`
   - What do you want to work on?: `오픈소스 기준 엔터프라이즈 Agentic AI 플랫폼의 PoC를 M1(수직 슬라이스)부터 만든다`
   - Context: 이 저장소를 추가한다
   - Project coordinator: 켜 둔다
4. Project settings > General > Project instructions에 `prompts/project-instructions.md`의 내용 전체를 붙여 넣는다.
5. Project settings > General에서 스레드와 조정자의 모델을 확인한다.

**돌리기**

6. `prompts/kickoff-project.md`의 1번 메시지를 보낸다. 스레드 하나가 끝나면 열어서 규칙대로 일했는지 본다.
7. 2번 메시지를 보낸다. 이후에는 Overview의 "Waiting on you"에 올라오는 것만 답하면 된다.

**나중에 필요한 것**

- 모델 API 키: 구현 작업이 모델을 실제로 부르기 시작하면 Project settings > Environment의 클라우드 환경에 넣는다. 변수 이름은 T-001이 `.env.example`에 정한다. 키가 없으면 스레드가 무엇이 없는지 말하고 멈춘다.
- 저장소 보호: `main`에 규칙 세트 `main-protection`이 걸려 있다. `check`가 통과하고 최신 `main`을 담은 PR만 병합된다. `check`는 모든 검사의 결과를 모은 것이고, 병합 직전에 라벨을 붙여 돌린다(ADR-T070-01). 저장소가 비공개이고 무료 플랜이면 이 규칙이 걸리지 않는다.

## 시작하기 B: 내 PC의 Claude Code 에이전트 팀

1. Claude Code를 설치하고 이 저장소를 내려받는다.
2. 저장소 폴더에서 `./scripts/team.sh`를 실행한다. 에이전트 팀을 켠 채로 Claude Code가 시작된다.
3. `prompts/kickoff-agent-team.md`의 프롬프트를 붙여 넣는다.

팀원은 기본으로 같은 터미널 안에서 돈다. 팀원마다 창을 따로 보려면 tmux나 iTerm2가 필요하다. Windows에서는 WSL 안에서 쓴다.

## 사람이 정하는 것

이미 정한 것은 `docs/decisions/`의 `ADR-00nn` 파일에 있다.

| 결정 | 내용 |
|---|---|
| 용도 | 사내 PoC·레퍼런스 구현 |
| 자율 범위 | 병합까지 자율. 사람에게는 정책성 결정만 묻는다 |
| 모델 정책 | 개발은 상용 API 허용, 운영은 폐쇄망 전제 |
| 기준 구조 | 테크니컬 맵의 계층과 오픈소스 기준 스택 |
| 라이선스 | 허용 목록에 PSF-2.0, MIT-0, CNRI-Python과 관대한 라이선스 묶음 추가. LGPL-3.0은 psycopg만 허용. 따로 띄우는 서비스는 서비스 자체의 라이선스로 판단 |

앞으로 올라올 질문의 종류는 `docs/02-decision-policy.md`의 L0 목록이다. 가장 먼저 올라올 것은 M1에서 시연할 업무 시나리오다(T-002).

권장안으로 먼저 진행 중인 결정은 ADR의 상태가 `임시`다. `make check`를 돌리면 목록이 나온다.

## 알아둘 한계

- **병합까지 자율의 한계.** 리뷰 에이전트는 작성 에이전트와 같은 모델이라 같은 종류의 실수를 함께 놓칠 수 있다. 마일스톤 끝의 검증 보고(`qa-engineer`)를 읽고, 가끔 `main`의 최근 PR을 훑어보는 것을 권한다.
- **클라우드 스레드에는 훅과 권한 규칙이 적용되지 않는다.** `.claude/settings.json`의 훅, 권한 규칙, 환경 변수는 로컬 세션에서만 동작한다. 클라우드 스레드에서 강제력이 있는 것은 CI와 브랜치 보호다.
- **에이전트 팀은 실험 기능이다.** 대화형 터미널 세션에서만 팀원을 띄우고, 세션을 다시 열면 팀원이 이어지지 않는다.
- **사용량.** 스레드와 팀원은 각각 독립된 세션이라 수만큼 사용량이 늘어난다. 동시 스레드 3개로 시작하게 해 두었다.
- **훅은 실제 에이전트 팀 세션에서 돌려 보지 않았다.** 설정 형식과 스크립트 동작만 확인했다. 처음 쓸 때 작업 완료 시점에 검사가 도는지 확인한다.

## 참고 문서

- [Projects](https://code.claude.com/docs/en/claude-projects.md)
- [Agent teams](https://code.claude.com/docs/en/agent-teams.md)
- [Subagents](https://code.claude.com/docs/en/sub-agents.md)
- [Run agents in parallel](https://code.claude.com/docs/en/agents.md)
