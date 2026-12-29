---
id: T-034
title: M2 아키텍처와 계약
role: architect
status: done
phase: 2
milestone: M2
depends_on: [T-032, T-033, T-027, T-031]
owns: [docs/architecture/, contracts/, docs/04-module-map.md, packages/context/]
---

## 목표

M2의 PRD와 기술 검증을 받아, 컨텍스트 계층을 어디에 두고 모듈들이 어떻게 만나는지 정한다. 병렬 개발을 시작할 수 있게 계약을 먼저 적는다.

## 산출물

- `docs/architecture/m2.md`: 부착 지점별 책임과 흐름, 수용 기준 대응표, M2에서 생략하는 것, 확인한 것과 확인하지 못한 것.
- `contracts/`: 의미 모델의 형식, 하네스의 컨텍스트 조립, 도구 경계의 검사, 시맨틱 조회, 트레이스의 정의 기록 가운데 PRD가 넣기로 한 것의 약속. 기계가 검사할 수 있는 형식 파일로 적는다.
- 모듈 지도의 변경과 설계 결정의 ADR.

## 완료 기준

- PRD의 수용 기준마다 채우는 모듈과 계약이 대응표에 있다.
- 계약에 프로세스의 가장자리(띄우는 법, 실패하는 모습)와 계층을 지나는 시간 제한이 있다. M1에서 계약만 고치는 PR 넷이 여기서 나왔다(`docs/prd/m1-retro.md` 질문 2).
- 모듈마다 상대편 없이 시험하는 방법이 있다. M1의 계약을 깨는 변경은 이유와 옮기는 순서를 적었다.
- 작성자와 다른 맥락의 `architect`, `code-reviewer`의 검토를 받았다. 도구 경계에 닿으면 `security-reviewer`도 받는다. `make check`가 통과한다.

## 참고

- `contracts/gateway/`와 `contracts/common.md`를 고치는 T-027, `docs/architecture/m1.md`를 고치는 T-031 뒤에 시작한다. 경로가 겹친다.
- 쓰기 도구는 열리지 않았다(ADR-0012).

## 결과

**한 것**

- `docs/architecture/m2.md`: 구성도, 흐름 둘(질문, 전용 신청), 모듈별 책임과 따로 시험하는 방법, 시작과 실패와 시간 제한, 자료, 보안, 수용 기준 19개의 대응표, 생략한 것, 구현의 순서, 확인한 것과 못 한 것.
- `contracts/context/`(새것): 패키지의 스키마, 규칙(id와 해시, 판, 읽는 때, 검사, 식의 문법, 이름 풀기, 고르기와 붙이기), 코드와 만나는 이름(`bindings.json`).
- `packages/context/finance-budget/package.yaml`: 첫 패키지. PRD 4.3절의 정의와 행동 계약 하나.
- `contracts/gateway/`: "행동 계약의 검사" 절, 판정 기록의 스키마, 감사 기록 읽는 법의 줄 하나. T-027의 PR 38이 넘긴 제안 셋(설정 검사가 보는 곳)도 반영했다.
- `contracts/tools/`, `harness/`, `telemetry/`, `db/`, `common.md`: 시맨틱 조회의 규칙, 하네스가 지킬 것 다섯, 스팬의 속성, 환경 변수, 시간 제한.
- `contracts/pending/`: 구현과 한 PR에서 옮길 파일 넷(도구 파일, 에이전트 정의의 스키마, 게이트웨이의 기준 설정, `app.context_packages`).
- ADR-T034-01~06, 모듈 지도(`libs/context/`, `services/gateway/contract-check/`).

**정한 것 (모두 L1)**

- 패키지에는 선언(뜻, 관계, 좁은 문법의 식, 자료의 이름, 계약의 조항)만 두고 읽고 계산하는 것은 코드가 한다. 헌장 원칙 3의 "정의 계층"은 에이전트 정의와 스킬을 가리킨다고 읽었다(ADR-T034-01).
- 판은 내용의 해시다. 세 서비스가 시작할 때 한 번 읽고, 판이 어긋난 값은 쓰지 않는다(ADR-T034-02).
- 행동 계약은 게이트웨이의 `mcpGuardrails`에 붙인 검사 서비스가 본다. 값은 원장 MCP 서버의 조회 도구로 얻는다(ADR-T034-03).
- 정의는 세션의 사용자 메시지에 나온 이름으로 고른다. 스팬에는 두 이름으로 남긴다(ADR-T034-04).
- 사본을 견주는 계약 파일은 `contracts/pending/`에 정해 두고 구현 PR이 옮긴다(ADR-T034-05).

**돌려 본 것**

- agentgateway 1.8.1에 `remote` 처리기와 시험용 검사 서비스를 붙여 통과, 거부, 내려감, 늦은 답을 보았다. **검사가 허용 판정보다 먼저 돈다**는 것을 찾았고, 그래서 검사 서비스가 허용되지 않은 호출을 계산하지 않고 넘기게 정했다(`m2.md` 6절, 10절).

**확인하지 못한 것**

- 구현은 만들지 않았다. `m2.md` 10절의 "확인하지 못한 것"에 있다.

**T-035에 넘기는 것**

- `m2.md` 9절의 "작업의 순서"와 "M1의 계약에서 바뀌는 것". 워크스페이스와 `grpcio`를 들이는 작업이 맨 앞이다. `infra/`에 닿는 작업은 T-030 뒤다.
- `docs/backlog/inbox/T-034-workflow-copied-contract-exception.md`: 작업 흐름 문서에 예외 두 줄을 더하는 제안.
