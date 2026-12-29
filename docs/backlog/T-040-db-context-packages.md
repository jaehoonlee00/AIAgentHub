---
id: T-040
title: 판을 남기는 표, 판으로 내용을 되찾는 명령, 합성 데이터 27칸
role: db-dev
status: done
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

**한 것**

- `contracts/pending/db/app-context-packages.sql`을 `contracts/db/app.sql`의 끝으로 옮기고 지웠다. SQL은 그대로다. 파일의 첫 주석 줄("`contracts/db/app.sql`의 끝에 더할 표. PostgreSQL 18.")만 뺐다. 옮긴 뒤에는 틀린 말이 되기 때문이다.
- 마이그레이션 `0004_t040_context_packages.sql`. 권한은 `grants.sql`이 `app`의 모든 표에 주는 읽기와 추가를 그대로 받는다. `grants.sql`에는 주석 한 줄만 더했다.
- 되찾는 명령 `python -m aiagenthub_db.context_package <판>`. `DATABASE_URL`(`runtime` 역할)로 읽기 전용으로 접속한다. 해시가 맞을 때만 `content`를 줄 바꿈 없이 표준 출력에 내놓아, 출력의 SHA-256이 그대로 판이다. 끝나는 코드 다섯(0 맞음, 1 내용이 바뀜, 2 인자나 변수, 3 없는 판, 4 읽지 못함)은 `contracts/db/README.md`에 적었다.
- 합성 데이터 `seed_m2.sql`: 새 27칸의 편성, 건 60개, 지출 159개. M1의 `seed.sql`은 고치지 않았다. 번호는 `TR-<부서><비목><분기><순번>`의 네 자리라 M1의 세 자리와 겹치지 않는다. 새 자료에는 숙박 한도를 넘는 건이 없다.
- `contracts/db/README.md`: 표, 권한의 글, "읽은 컨텍스트 패키지의 판" 절.

**검증**

- `make check` 통과(362 passed). `make check-integration` 통과(158 passed). 클라우드 세션에서는 `BUILD_CA_FILE=/root/.ccr/ca-bundle.crt`를 주어야 `infra/`의 구성 시험이 돈다.
- 진짜 PostgreSQL 18.7로 본 것: 마이그레이션 결과가 `contracts/db/*.sql`과 같다. `runtime`은 `app.context_packages`에 읽기와 추가만 하고, `UPDATE`, `DELETE`, `TRUNCATE`가 거부된다. 같은 판을 `ON CONFLICT (version) DO NOTHING`으로 두 번 넣으면 한 줄만 남는다. 33칸의 편성, 집행, 약정이 PRD 4.6절과 같다(시험이 PRD의 표를 읽어 견준다). PRD 4.7절 Q1의 기초 값(편성 61,500,000, 집행 38,750,000, 약정 3,600,000)이 원장에서 나온다. 되찾는 명령이 넣은 내용을 그대로 돌려주고, 내용을 바꿔 넣은 줄은 1로 끝나며 지금 내용의 해시를 알린다.
- T-034가 돌려 보지 않은 SQL은 PostgreSQL 18.7에서 그대로 돌았다. 고칠 것이 없었다.
- 판의 값은 시험에 박지 않았다. 시험이 만든 내용에서 계산한다.

**고친 기존 시험**

- `test_ledger_matches_the_prd`의 잔액 조회에 부서 조건(영업1팀, 영업2팀)을 넣었다. 2026-Q4 국내출장비에 부서 셋이 더 생겨서다. 기대하는 값은 그대로다. 나머지 M1 시험은 고치지 않고 통과한다.

**가정한 것과 확인하지 못한 것**

- 표는 `content`의 해시가 `version`과 같은지 보지 않는다(계약 그대로). 넣는 쪽인 하네스(T-043)가 맞게 넣어야 한다. 표에 CHECK로 넣으면 "내용을 바꿔 넣은 줄을 알린다"는 완료 기준을 시험할 길이 없어지고 계약을 바꾸는 일이라 넣지 않았다.
- 되찾는 명령은 판 64자만 받는다. 화면에 보이는 앞 12자로는 찾지 않는다.
- `make e2e`는 돌리지 않았다. M1의 칸은 그대로이고 원장 MCP 서버의 통합 시험은 자기 자료를 쓴다.
- PRD 4.7절의 나머지 정답 값(집행률, 틀린 답의 값)은 식의 계산이 필요해 T-042의 시험이 본다.

**새로 생긴 일**

- `docs/backlog/inbox/T-040-stale-pending-db-references.md`: 옮긴 표를 아직 pending에 있다고 적은 문서 둘, `common.md`의 변수 표, 되찾는 명령을 돌릴 자리(`runtime` 컨테이너에 패키지와 `DATABASE_URL`이 있어 그곳에서 돌 것으로 보이나 띄워서 돌려 보지는 않았다).
- `docs/backlog/inbox/T-040-context-package-slot-squatting.md`: `runtime`의 접속을 쥔 쪽이 틀린 내용으로 판의 자리를 먼저 차지할 수 있다. 틀린 내용이 맞는 것처럼 나오지는 않고 그 판의 기록을 잃는다. M2에서는 막지 않는 것으로 `contracts/db/README.md`에 적었고, 막을 자리(하네스의 다시 읽기, 표의 CHECK)를 제안했다.

**검토에서 고친 것 (PR 47)**

- `security-reviewer`: `contracts/db/README.md`가 끝나는 코드 1의 뜻을 "남긴 뒤에 바뀐 것"으로만 적었다. `runtime`은 남긴 줄을 바꾸지 못하므로, 처음부터 다른 내용으로 넣은 경우를 적고 "막지 않는 것" 절을 더했다. 자리를 빼앗긴 판에 맞는 내용을 다시 넣어도 그대로임을 시험에 넣었다.
- `code-reviewer`: 시드 주석의 숙박 한도 범위를 국내출장비로 좁혔다.
