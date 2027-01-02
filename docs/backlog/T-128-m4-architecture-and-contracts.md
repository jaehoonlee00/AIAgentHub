---
id: T-128
title: M4 아키텍처와 계약 (화면 로그인, 세션 목록, 기록 조회)
role: architect
status: todo
phase: 2
milestone: M4
depends_on: [T-126, T-127]
owns: [docs/architecture/, contracts/, docs/04-module-map.md, docs/decisions/, .env.example]
---

## 목표

M4의 PRD(T-126)와 기술 검증(T-127)을 받아, 화면과 서비스가 따로 만들어도 맞물리도록 아키텍처 문서와 계약을 쓴다.

## 산출물

- `docs/architecture/m4.md`: 구성도, 로그인에서 승인까지의 흐름, 모듈별 책임과 따로 시험하는 방법, 네트워크의 경계, 수용 기준 대응표, 생략하는 것, 구현의 순서, 확인한 것과 확인하지 못한 것.
- `contracts/`: 화면이 쓰는데 지금 없는 것. 지금 아는 것은 세션 목록, 신청 하나의 기록 조회, 화면 로그인의 클라이언트다. 구현 쪽과 한 PR에서만 고칠 수 있는 파일은 `contracts/pending/`에 둔다(`docs/03-workflow.md`의 "계약 먼저").
- 설계 결정마다 ADR. 프론트엔드의 재료와 토큰을 두는 자리를 넣는다. `docs/04-module-map.md`에 새 경로가 필요하면 ADR과 함께 고친다.

## 완료 기준

- PRD의 수용 기준마다 어느 모듈의 무엇으로 채우는지 대응표에 있다.
- 새로 여는 조회마다 누가 무엇을 볼 수 있고 아니면 무엇이 돌아오는지 적었다. 판정은 화면이 아니라 서비스가 한다.
- `docs/architecture/m3.md` 8절의 표와 `docs/prd/m3-verification.md`의 "남음"에서 다시 볼 때가 운영 콘솔이거나 화면이 생길 때인 것을 **전부** 하나씩 다뤘다.
- 비밀번호 방식을 언제 어떻게 끄는지, 그 방식에 기대는 시험과 명령을 어떻게 할지 정했다.
- `make check`가 통과한다. `architect`(작성자와 다른 서브에이전트), `code-reviewer`, `security-reviewer` 검토를 받았다.

## 결과

(끝낼 때 적는다)
