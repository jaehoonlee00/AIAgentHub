---
id: T-083
title: M3 아키텍처와 계약 (쓰기 도구, 승인, 멱등, 정책)
role: architect
status: todo
phase: 2
milestone: M3
depends_on: [T-078, T-079, T-081, T-082]
owns: [docs/architecture/, contracts/, docs/04-module-map.md, docs/decisions/]
---

## 목표

M3의 PRD(T-081)와 기술 검증(T-082)을 받아, 모듈들이 따로 만들어도 맞물리도록 아키텍처 문서와 계약을 쓴다.

## 산출물

- `docs/architecture/m3.md`: 구성도, 전용 신청 한 건의 흐름(신청, 검사, 승인 대기, 실행, 기록), 모듈별 책임과 따로 시험하는 방법, 프로세스의 가장자리와 시간 제한, 수용 기준 대응표, 생략하는 것, 구현의 순서, 확인한 것과 확인하지 못한 것.
- `contracts/`: 쓰기 도구의 입력과 멱등 키, 승인 요청의 형식과 상태, 승인하는 API, 정책의 입력, 감사 기록에 더할 것, 원장의 쓰기 표와 역할. 구현 쪽과 한 PR에서만 고칠 수 있는 파일은 `contracts/pending/`에 둔다(`docs/03-workflow.md`의 "계약 먼저").
- 설계 결정마다 ADR. `docs/04-module-map.md`에 새 경로가 필요하면 ADR과 함께 고친다.

## 완료 기준

- PRD의 수용 기준마다 어느 모듈의 무엇으로 채우는지 대응표에 있다.
- `docs/architecture/m2.md` 8절에서 통제 계층이나 쓰기 도구를 열 때 다시 보기로 한 것(리뷰를 거친 판인지, 어느 도구에 계약이 있어야 하는지, 검사와 실행 사이의 원장 변화, 조회에 신원 싣기)을 하나씩 다뤘다. 이번에도 생략하면 이유를 적는다.
- `docs/backlog/T-055-m2-retro.md`의 "참고"에 있는 쓰기 도구의 주의 넷을 다뤘다.
- `make check`가 통과한다. `architect`(작성자와 다른 서브에이전트), `code-reviewer`, `security-reviewer` 검토를 받았다.

## 참고

- 경로가 겹쳐 T-078(설계와 계약의 글 반영), T-079(하네스 계약) 뒤에 시작한다.

## 결과

(끝낼 때 채운다)
