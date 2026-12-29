---
id: T-003
title: 기준 스택 기술 검증
role: architect
status: done
phase: 2
milestone: M1
depends_on: []
owns: [docs/spikes/]
---

## 목표

`docs/01-architecture-baseline.md`의 기준 스택은 조사 자료를 옮긴 것이다. 설계에 쓰기 전에 지금 시점의 사실을 확인하고, 가장 불확실한 연결 하나를 실제로 돌려 본다.

## 산출물

- `docs/spikes/stack-check.md`: M1에 필요한 구성요소(하네스, 세션·상태, 진입 API, 게이트웨이 후보, MCP SDK, 관측)마다 현재 버전, 라이선스, 최근 릴리스 시점, 공식 문서 위치. 직접 확인한 것과 확인하지 못한 것을 구분한다.
- `docs/spikes/harness-min/`: 가장 작은 동작 확인. Deep Agents 에이전트 하나가 OpenAI 호환 엔드포인트의 모델을 부르고, PostgreSQL 체크포인터에 상태를 남기고, 중단 뒤 재개된다. 버릴 코드이므로 `services/`에 두지 않는다.
- 게이트웨이 후보 둘의 비교와 권장안 (ADR).
- 기준 문서 6절의 확인 항목에 대한 답.

## 완료 기준

- 최소 동작 확인을 돌린 명령과 결과가 문서에 있다. 모델 키가 없어 돌리지 못했으면 가짜 엔드포인트로 돌린 범위와 못 돌린 범위를 구분해 적는다.
- 허용 목록 밖의 라이선스가 나오면 사람에게 물었다.
- 조사 자료와 다른 점이 있으면 `docs/01-architecture-baseline.md`를 고쳤다.

## 주의

M2 이후의 구성요소(샌드박스, 신원·정책·금고)는 버전과 라이선스만 확인하고 돌려 보지 않는다.

## 결과

PR #@@PR@@.

**한 일**

- 기준 스택의 버전, 라이선스, 배포 시점을 확인해 `docs/spikes/stack-check.md`에 적었다. 기준 문서 6절의 항목에 답했다.
- Deep Agents 에이전트가 OpenAI 호환 엔드포인트를 부르고, PostgreSQL에 상태를 남기고, 강제 종료 뒤 새 프로세스에서 재개되는 것을 확인했다(`docs/spikes/harness-min/`).
- 게이트웨이 후보 둘을 띄워 비교하고 agentgateway로 정했다(ADR-T003-01, `docs/spikes/gateway-min/`).
- 하네스의 MCP 연결은 `langchain[mcp]`로 정했다(ADR-T003-02).
- 허용 목록 밖 라이선스를 사람에게 물었다(ADR-0007~0010).

**검증**

- 두 확인 스크립트의 명령과 출력이 `docs/spikes/stack-check.md`에 있다.

**확인하지 못한 것**

- 실제 모델. 환경에 `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`가 없어 가짜 엔드포인트로만 돌렸다.
- Langfuse는 띄워 보지 않았다. Valkey와 SeaweedFS를 쓰는 구성은 관측 스택을 만드는 작업에서 확인한다.
