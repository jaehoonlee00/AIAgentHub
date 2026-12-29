---
id: T-004
title: M1 아키텍처와 계약 v0
role: architect
status: done
phase: 2
milestone: M1
depends_on: [T-002, T-003]
owns: [docs/architecture/, contracts/, docs/04-module-map.md, packages/context/]
---

## 목표

M1을 여러 개발 에이전트가 동시에 만들 수 있게 모듈 경계와 계약을 정한다. 이 작업이 병합된 뒤에 개발 작업이 시작된다.

## 산출물

- `docs/architecture/m1.md`: M1의 구성도, 요청 한 건의 흐름(기준 문서 3절을 이 저장소의 모듈로 옮긴 것), 모듈별 책임, PoC에서 생략하는 것.
- `docs/04-module-map.md` 확정.
- `contracts/`
  - 진입 API 명세 (세션 생성, 메시지 전송, 스트리밍, 재개)
  - 도구 경계의 요청·응답 형식과 감사 기록 형식
  - DB의 논리 모델 (하네스 라이브러리가 만드는 테이블은 제외)
  - 트레이스에 남길 속성
- 공통 규칙: 오류 형식, 설정 방식, 로깅.
- 기술 선택의 ADR.

## 완료 기준

- PRD의 수용 기준마다 어느 모듈과 어느 계약이 그것을 채우는지 대응표가 있다.
- 계약만 읽고 각 모듈을 독립적으로 구현하고 테스트할 수 있다.
- 신원이 진입 API에서 도구 경계까지 어떻게 전달되는지 적혀 있고 `security-reviewer`가 검토했다.

## 결과

- 아키텍처는 `docs/architecture/m1.md`, 계약은 `contracts/`, 결정은 `ADR-T004-01`~`04`에 있다. 수용 기준 대응표는 `m1.md` 6절이다.
- 핵심 가정은 임시 코드로 실제 구성요소를 이어 돌려 확인했다. 확인한 것과 못한 것은 `m1.md` 9절에 있다.
- `packages/context/`는 M1에 필요 없어 만들지 않았다.
- `docs/backlog/inbox/T-003-gateway-open-points.md`의 다섯 항목을 모두 정해 파일을 지웠다.
- T-005에 넘기는 것: `m1.md` 8절의 준비 작업을 병렬 작업보다 먼저 두어야 한다.
