---
id: T-034
title: M2 아키텍처와 계약
role: architect
status: todo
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

(끝낼 때 채운다)
