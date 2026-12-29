---
id: T-035
title: M2 작업 분해
role: product-planner
status: done
phase: 3
milestone: M2
depends_on: [T-034]
owns: [docs/backlog/]
---

## 목표

M2의 아키텍처와 계약을 받아, 서로 기다리지 않고 진행할 수 있는 작업으로 나눈다.

## 산출물

- 모듈별 구현 작업, 종단 시험, 통합 검증, 실제 모델 확인, 회고의 작업 파일.

## 완료 기준

- 작업 하나가 PR 하나로 끝나는 크기다. 함께 진행될 작업끼리 `owns`가 겹치지 않거나 `depends_on`으로 순서가 있다.
- PRD의 수용 기준마다 그것을 채우는 작업과 확인하는 작업이 있다.
- 한 번에 하나만 되는 자원(의존성 잠금 파일, 서버에 하나뿐인 DB 역할을 쓰는 통합 시험)을 쓰는 작업은 순서를 주었다(`docs/prd/m1-retro.md` 4절).
- 사람이 준비할 것이 있는 작업은 무엇이 필요한지 적고, 없어도 다른 작업이 막히지 않게 나눴다.
- `architect`와 `code-reviewer`의 검토를 받았다. `make check`가 통과한다.

## 참고

- 기술적으로 어디서 끊을지는 설계자의 판단을 따른다.
- `docs/backlog/inbox/`에 쌓인 제안이 있으면 함께 정리한다.

## 결과

**한 일.** M2를 작업 20개(T-036~T-055)로 나눴다. `docs/architecture/m2.md` 9절의 순서를 따랐고, 제안함의 넷과 PR 37, 43, 44의 재검토가 남긴 막지 않는 제안을 작업에 넣거나 닫았다.

### 작업

| 작업 | 역할 | depends_on | owns | 하는 일 |
|---|---|---|---|---|
| T-036 | platform-dev | 없음 | `pyproject.toml`, `uv.lock`, `libs/context/`, `services/gateway/contract-check/`, 하네스와 원장 MCP 서버의 `pyproject.toml`, `infra/`, `.env.example`, `scripts/tests/` | 워크스페이스 구성원, `grpcio` 등 의존성과 라이선스, 이미지, 패키지 붙이기 |
| T-037 | architect | 없음 | `contracts/context/`, `contracts/gateway/README.md`, `contracts/gateway/contract-decision.schema.json`, `contracts/README.md`, `packages/context/`, `docs/architecture/m2.md` | 재검토 제안을 계약에 반영, 패키지에서 답 규칙 문장 빼기, `m2.md` 9절을 이 분해에 맞추기 |
| T-038 | product-planner | 없음 | `docs/prd/prd-m2.md`, `docs/prd/m2-proposal.md` | AC-M2-10의 읽는 법과 경우 둘, 4.3절, M2 제안의 두 줄 |
| T-039 | architect | 없음 | `docs/03-workflow.md` | 사본을 견주는 계약의 예외, 병합 직전의 `main` 확인 |
| T-040 | db-dev | 없음 | `db/`, `contracts/db/`, `contracts/pending/db/` | `app.context_packages`, 되찾는 명령, 합성 데이터 27칸 |
| T-041 | backend-dev | T-036, T-037 | `libs/context/`, `scripts/code-checks.sh` | 라이브러리와 검사 명령 |
| T-042 | backend-dev | T-036, T-040, T-041 | `services/mcp-servers/expense-ledger/`, `contracts/tools/`, `contracts/pending/tools/` | 시맨틱 조회 |
| T-043 | backend-dev | T-036, T-040, T-041 | `services/harness/`, `contracts/agent-def/`, `contracts/pending/agent-def/` | 정의 붙이기, 판 남기기, 스팬 |
| T-044 | backend-dev | T-036, T-041 | `services/gateway/contract-check/` | 검사 서비스 |
| T-045 | backend-dev | T-036, T-042, T-044 | `services/gateway/`, `contracts/gateway/`, `contracts/pending/gateway/`, `contracts/pending/README.md`, `infra/`, `.env.example`, `evals/e2e/smoke/test_controls.py`, `evals/e2e/failure_boundary/test_ac08_denied_tool.py` | 게이트웨이에 검사 걸기, 검사 서비스 컨테이너 |
| T-046 | product-planner | T-037, T-038, T-043, T-045 | `packages/agent-defs/` | `expense-agent`의 정의 |
| T-047 | qa-engineer | T-043, T-045 | `evals/src/`, `evals/tests/`, `evals/e2e/conftest.py`, `evals/README.md`, `infra/compose.e2e.yaml`, `scripts/e2e.sh` | 종단 시험이 함께 쓰는 도구 |
| T-048 | qa-engineer | T-046, T-047 | `evals/e2e/context/` | AC-M2-02~09, 11, 12의 종단 시험 |
| T-049 | qa-engineer | T-038, T-047 | `evals/e2e/contract/` | AC-M2-10의 종단 시험 |
| T-050 | qa-engineer | T-046, T-047 | `evals/e2e/main_path/`, `evals/e2e/failure_boundary/`, `evals/e2e/smoke/` | M1의 자동 기준 13개 다시 맞추기 |
| T-051 | qa-engineer | T-038, T-046, T-047 | `evals/real_model/`, `evals/agent-defs/` | 실모델 평가 도구, 기준선 에이전트 |
| T-052 | platform-dev | T-045 | `infra/tools/`, `infra/tests/test_cloud.py`, `infra/tests/test_model_relay.py`, `infra/README.md` | PR 43의 제안 여덟 |
| T-053 | qa-engineer | T-048, T-049, T-050, T-051 | `docs/prd/m2-verification.md`, `docs/prd/m2-demo.md`, `evals/` | 통합 검증, AC-M2-13, 시연 절차 |
| T-054 | qa-engineer | T-053 | `docs/prd/m2-verification.md`, `docs/prd/m2-demo.md`, `evals/real_model/` | 실제 모델로 확인 |
| T-055 | product-planner | T-039, T-052, T-053, T-054 | `docs/prd/m2-retro.md`, `docs/prd/m3-proposal.md`, `docs/backlog/` | 회고와 다음 마일스톤 제안 |

바로 시작할 수 있는 것은 T-036, T-037, T-038, T-039, T-040이다. 동시에 셋이면 T-036, T-037, T-040을 먼저 돌린다. 이 셋이 가장 긴 줄(T-041, 서비스 셋, T-045)을 막고 있다. T-038과 T-039는 자리가 나는 대로 돌린다.

### 수용 기준마다 채우는 작업과 확인하는 작업

| 기준 | 채우는 작업 | 확인하는 작업 |
|---|---|---|
| AC-M2-01 | T-041 | T-041(단위 시험, `make check`), T-053 |
| AC-M2-02 | T-043, T-046 | T-043, T-048 |
| AC-M2-03 | T-041, T-043 | T-043, T-048 |
| AC-M2-04 | T-042, T-043 | T-048 |
| AC-M2-05 | T-040, T-041, T-042 | T-042, T-048 |
| AC-M2-06 | T-041, T-042 | T-042, T-048 |
| AC-M2-07 | T-042, T-043 | T-042, T-048 |
| AC-M2-08 | T-042 | T-042, T-048 |
| AC-M2-09 | T-042 | T-042, T-048 |
| AC-M2-10 | T-037, T-042, T-044, T-045 | T-044, T-049 |
| AC-M2-11 | T-042, T-043 | T-043, T-048 |
| AC-M2-12 | T-040, T-043 | T-048 |
| AC-M2-13 | T-043 | T-053 |
| AC-M2-14 | T-046과 구현 전부 | T-051(도구), T-054 |
| AC-M2-15 | T-045(허용 한 줄), T-051(기준선) | T-054 |
| AC-M2-16 | T-046과 구현 전부 | T-051(도구), T-054 |
| AC-M2-17 | T-042, T-046 | T-054 |
| AC-M2-18 | T-051 | T-054 |
| AC-M2-19 | T-045, T-046 | T-050(자동 13개), T-054(실모델 셋) |

### 정한 것

- **패키지의 답 규칙 문장은 에이전트의 지침으로 옮긴다.** `package.yaml`의 뜻풀이 셋에 "답에 그 지표의 이름을 밝힌다" 같은 답의 규칙이 섞여 있고, `contracts/context/README.md`는 그런 것을 패키지에 넣지 않는다고 했다. T-034가 판단을 청한 것이다. 판이 바뀌는 변경이라 구현이 예시 값을 시험에 옮겨 적기 전에 T-037이 한다. PRD는 T-038, 지침은 T-046이 고친다.
- **에이전트 정의는 게이트웨이의 PR과 나눈다.** `m2.md` 9절이 T-035에 넘긴 물음이다. `services/gateway/check_config.py`의 `check_agent_defs`는 정의의 도구가 허용 규칙 안에 있는지만 본다. 허용 규칙에 `query_budget_metric`을 먼저 넣어도(T-045) 통과하고, 정의는 그 뒤에 따로 고친다(T-046).
- **구성의 변수와 붙이기는 서비스보다 먼저 넣는다.** `m2.md` 9절은 원장 MCP 서버의 PR이 `infra/`를 함께 고치라고 했다. 그러면 하네스의 작업과 `infra/`에서 겹쳐 둘이 함께 돌지 못한다. 서비스가 아직 읽지 않는 변수와 붙이기는 먼저 넣어도 깨지는 것이 없으므로 T-036에 넣었다. 뜻(그 사이 `make check-integration`이 실패하지 않는다)은 같다.
- **한 번에 하나만 되는 자원.** `uv.lock`은 T-036만 고친다. 뒤의 작업이 의존성을 더 필요로 하면 고치지 않고 제안하고 조정자에게 알린다. 조정자는 `platform-dev`의 작은 작업 하나를, `uv.lock`을 고치는 다른 작업이 없을 때 끼워 넣는다. `infra/`는 T-036, T-045, T-047(종단 시험의 구성 파일 하나), T-052의 순서다. DB를 쓰는 통합 시험은 스레드마다 자기 컨테이너의 PostgreSQL을 쓰므로 작업 사이에는 순서를 주지 않았고, 한 세션 안에서 리뷰어 여럿이 동시에 돌리지 않게 작업 파일에 적었다.
- **종단 시험이 함께 쓰는 도구를 따로 뺐다(T-047).** 그래야 종단 시험 셋과 실모델 평가 도구가 함께 돈다. M1의 T-017과 같다.

### 제안함과 PR의 제안을 정리한 것

| 제안 | 처리 |
|---|---|
| `inbox/T-027-m2-proposal-timeout-facts.md` | M2 제안의 두 줄은 T-038. 쓰기 도구를 열 때 볼 것 넷은 M2에 쓰기 도구가 없어 T-055의 "참고"에 옮겨 다음 마일스톤 제안에 넘겼다 |
| `inbox/T-030-env-key-make-up-unverified.md` | 사람의 컴퓨터가 필요하다. 막히는 작업이 없어 따로 작업을 만들지 않고 T-053의 "참고"에 명령과 함께 옮겼다. 사람이 돌려 주면 보고에 적고, 아니면 확인하지 못한 것으로 남는다 |
| `inbox/T-034-prd-m2-ac10-readings.md` | T-038. 답 규칙 문장은 위 "정한 것" |
| `inbox/T-034-workflow-copied-contract-exception.md` | T-039 |
| PR 37 재검토의 제안 둘(기준점 넓히기, 맞추지 않은 이유 남기기) | T-039 |
| PR 43 재검토의 제안 여덟 | T-052 |
| PR 44 재검토의 제안 열둘 | 계약의 글 여덟은 T-037, 금액의 경계값 시험은 T-044, `undefined_name`은 T-044와 T-049, `contract.loaded`의 도구 목록 시험은 T-049, 검사 규칙 8과 다른 영역의 패키지는 T-055(두 번째 패키지를 들일 때) |
| `m2.md` 10절의 확인하지 못한 것 | `grpcio`의 라이선스는 T-036, SQL은 T-040, 조회 시간과 같은 키가 두 번 든 입력은 T-042와 T-044, 검사 서비스가 내려간 동안 사용자에게 보이는 것은 T-049, Langfuse의 `context_version`은 T-053, 모델이 별칭을 어떻게 넘기는지는 T-054, 나머지(묶음 요청, 접두사, agentgateway 올리기)는 T-055. T-053이 표로 닫는다 |

제안 파일 넷은 지웠다.

### 사람이 준비할 것

- 없다. 모델 키는 이미 연결돼 있다.
- 사람 결정이 생길 수 있는 곳은 둘이다. T-036에서 `grpcio`가 끌고 오는 구성품이 허용 목록 밖이면 모아서 한 번 묻는다. T-055가 다음 마일스톤을 묻는다.
- 해 주면 좋은 확인 하나: 자기 컴퓨터에서 `.env`에 키를 넣고 `make up`만으로 실제 모델에 닿는지(T-053의 "참고"). 없어도 막히는 작업이 없다.

### 검증

- `make check` 통과. 요약 줄과 검토 결과는 PR에 있다.

### 가정한 것과 확인하지 못한 것

- 작업의 크기는 `m2.md`의 책임 표로 어림했다. T-036(의존성, 이미지, 구성)과 T-045(설정, 설정 검사, 컨테이너)가 가장 넓다. 맡은 쪽이 PR 하나로 끝내기 어려우면 멈추고 나눌 것을 제안한다.
- 작업이 병합된 직후의 `main`에서 남의 시험이 깨지는 곳은 검토에서 코드를 읽어 찾았고 돌려 보지는 않았다. T-045의 검사가 걸리면 M1의 종단 시험 둘의 호출 수가 달라진다(T-045가 고친다). T-046이 정의를 고치면 하네스의 통합 시험과 종단 시험 하나가 깨진다(하네스의 시험은 T-043이 정의에서 떼어 놓고, 종단 시험의 두 줄은 T-046이 고친다). 이 밖에 더 깨지는 곳이 나오면 맡은 쪽이 멈추고 조정자에게 알린다.
- 브랜치 이름은 `t-035-...` 대신 세션에 주어진 `claude/project-thread-owe5nw`를 썼다. 클라우드 세션이 다른 브랜치로의 푸시를 막는다.
