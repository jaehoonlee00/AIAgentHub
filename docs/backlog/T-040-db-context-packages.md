---
id: T-040
title: 판을 남기는 표, 판으로 내용을 되찾는 명령, 합성 데이터 27칸
role: db-dev
status: todo
phase: 4
milestone: M2
depends_on: []
owns: [db/, contracts/db/, contracts/pending/db/]
---

## 목표

하네스가 읽은 패키지의 판을 남길 표와, M2의 질문에 답할 합성 데이터를 만든다. 원장 MCP 서버(T-042)와 하네스(T-043)가 이 작업 뒤에 시작한다. 설계는 `docs/architecture/m2.md` 5절과 9절의 3번이다.

## 산출물

- `contracts/pending/db/app-context-packages.sql`을 `contracts/db/app.sql`의 끝으로 옮기고(내용은 바꾸지 않는다), `app.context_packages`를 만드는 마이그레이션과 `runtime` 역할의 권한(읽기와 추가만)을 넣는다. `contracts/db/README.md`의 권한 표도 맞춘다. 옮긴 파일은 `contracts/pending/`에서 지운다. 그 README의 표는 T-045가 정리한다.
- 판으로 그때의 패키지 내용을 되찾는 명령 하나(`contracts/context/README.md`의 "판을 남기고 되찾기"). `content`의 SHA-256이 `version`과 같은지도 확인한다.
- `docs/prd/prd-m2.md` 4.6절의 33칸 가운데 새 27칸의 합성 데이터. 칸마다 집행과 약정이 표의 값과 맞게 건과 지출을 만든다. M1의 건과 지출은 고치지 않는다. 원장의 표는 바꾸지 않는다.

## 완료 기준

- 진짜 PostgreSQL로(`integration`) 아래를 확인한다.
  - 마이그레이션 결과가 `contracts/db/*.sql`과 같다. `runtime` 역할로 `app.context_packages`의 줄을 고치거나 지우면 거부된다.
  - 33칸마다 원장에서 더한 편성, 집행, 약정이 PRD 4.6절의 값과 같다. M1의 시드로 도는 기존 시험이 그대로 통과한다.
  - 되찾는 명령이 넣은 판의 내용을 돌려주고, 내용을 바꿔 넣은 줄은 해시가 다르다고 알린다.
- `make check`와 `make check-integration`이 통과한다. `architect`와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-05, AC-M2-12의 자료와 보관.
- 판의 값을 시험에 박지 않고 내용에서 계산한다. T-037이 함께 돌며 패키지를 고쳐 `contracts/context/README.md`의 예시 판이 바뀐다.
- T-034는 `app-context-packages.sql`을 돌려 보지 않았다. 돌려서 고칠 것이 나오면 `architect` 검토에서 이유를 밝히고 고친다(ADR-T034-05).
- 통합 시험은 세션 안에 띄운 PostgreSQL 하나를 쓴다. 리뷰어를 여럿 띄울 때 통합 시험을 동시에 돌리게 하지 않는다(`m1-retro.md` 4절).
- 합성 데이터만 쓴다. 사람이 준비할 것은 없다.

## 결과

(끝낼 때 채운다)
