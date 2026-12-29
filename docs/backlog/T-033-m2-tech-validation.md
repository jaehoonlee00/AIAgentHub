---
id: T-033
title: M2 기술 검증, 컨텍스트 계층을 붙일 자리
role: architect
status: done
phase: 2
milestone: M2
depends_on: [T-023]
owns: [docs/spikes/, docs/01-architecture-baseline.md]
---

## 목표

컨텍스트 계층의 부착 지점 다섯(`docs/01-architecture-baseline.md` 5절)이 M1의 구성에 실제로 붙는지, 가장 불확실한 연결을 돌려 보고 설계 전에 사실을 확인한다.

## 산출물

- `docs/spikes/context-check.md`: 지점마다 붙일 자리와 방법의 후보, 직접 확인한 것과 확인하지 못한 것.
  - B 주입: 하네스의 어느 자리에서 요청마다 조각을 골라 넣을 수 있는가. M1은 Deep Agents의 내장 기능 여럿을 뺐다(ADR-T013-01). 그 상태에서 되는지 본다.
  - C 검증: 도구 호출의 입력과 전제 조건을 도구 경계에서 검사할 수 있는가. agentgateway의 규칙으로 되는 범위와 직접 만들어야 하는 범위.
  - D 조회: 의미 모델에 정의한 조회를 MCP 서버와 PostgreSQL 사이에 두는 방법.
  - E 기록: 어떤 정의로 답했는지를 스팬에 넣었을 때 Langfuse에서 보이고 찾아지는가. 띄워서 본다.
- `docs/spikes/context-min/`: 가장 불확실한 지점 하나의 최소 동작 확인. 버릴 코드다.
- 새 의존성이나 서비스가 필요하면 그 라이선스를 이미지에 든 구성품까지 한 번에 훑은 표.

## 완료 기준

- 돌린 명령과 결과가 문서에 있다. 돌리지 못한 것은 무엇이 없어서인지 적는다.
- 허용 목록 밖의 라이선스가 나오면 **모아서 한 번에** 사람에게 물었다(`docs/prd/m1-retro.md` 5절). 새 구성요소가 없으면 없다고 적는다.
- 기준 구조와 다른 점이 있으면 `docs/01-architecture-baseline.md`를 ADR과 함께 고쳤다. `make check`가 통과한다.

## 참고

- 제안서는 이 후보에 새 외부 구성요소가 없다고 보았다(YAML과 PostgreSQL). 맞는지 확인한다. 핵심 구성요소를 기준 스택 밖의 것으로 바꿔야 하면 사람 결정이다.
- T-032(PRD)와 서로 기다리지 않는다. 시나리오가 정해지기 전이므로 지출·예산 도메인의 용어 두세 개로 확인하면 된다.

## 결과

- `docs/spikes/context-check.md`에 지점 B, C, D, E의 후보, 돌린 명령과 결과, 확인하지 못한 것을 적었다. 확인용 코드는 `docs/spikes/context-min/`에 있다. 네 지점을 모두 돌려 보았다.
- 새 외부 구성요소와 새 의존성이 없다. 사람에게 물을 라이선스가 없다. 기준 구조와 다른 점도 없어 `docs/01-architecture-baseline.md`는 고치지 않았고 ADR도 없다.
- B: 경계 미들웨어 앞에 미들웨어 하나를 더하면 요청마다 고른 조각이 모델과 `chat` 스팬에 간다. Deep Agents의 메모리와 스킬은 맞지 않는다.
- C: agentgateway 1.8.1의 `mcpAuthorization` 규칙은 도구 인자를 보지 못한다. 인자 검사는 `mcpGuardrails`로 된다. 이때 막힌 호출이 감사 기록의 "읽기" 표로는 "허용, 실패"로 읽힌다. 원장을 봐야 하는 전제 조건은 직접 만들어야 한다.
- D: YAML의 정의에서 만든 SQL 한 문장이 M1의 `get_budget_status`와 같은 값을 주고, 식을 바꾸면 값이 따라 바뀐다. 계산식을 YAML에 두는 것과 헌장 원칙 3의 관계는 T-034가 정한다.
- E: `langfuse.observation.metadata.<키>` 속성으로 넣은 정의의 참조는 Langfuse의 화면과 API에서 찾아진다.
- 돌리지 못한 것: 실제 모델로 답이 바뀌는지, 게이트웨이의 `remote` 처리기와 `extAuthz`, 실제 MCP 서버에 넣은 조회. 이유와 범위는 문서의 "확인하지 못한 것"에 있다.
