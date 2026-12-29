---
id: T-014
title: 진입 API
role: backend-dev
status: doing
phase: 4
milestone: M1
depends_on: [T-006]
owns: [services/api/]
---

## 목표

질문을 받아 세션과 실행을 만들고, 이벤트를 저장해 내보내고, 중단된 세션을 재개하는 API를 만든다. 도구 호출에 쓸 신원 토큰도 여기서 서명한다.

## 산출물

- `contracts/api/openapi.yaml`의 경로 전부. FastAPI, 프로세스 하나(uvicorn 일꾼 1). 실행 명령은 `python -m aiagenthub_api`.
- `contracts/harness/README.md`의 "진입 API가 지킬 것" 1~6.
- `X-User-Id` 확인, `contracts/gateway/token.schema.json`의 5분짜리 토큰 서명. 하네스에는 토큰을 만드는 함수만 준다.
- `contracts/common.md`의 오류 형식, 설정, 로깅.

## 완료 기준

- 가짜 `Harness`와 진짜 PostgreSQL로 아래를 확인한다(`integration`). DB는 `contracts/db/app.sql`로 만든다.
  - 세션 생성, 조회, 후속 메시지, 재개, 이벤트 스트림의 응답이 OpenAPI와 맞는다.
  - `Last-Event-ID`로 다시 연결하면 빠지거나 겹치는 이벤트가 없다.
  - 오류 코드 표의 상황마다 맞는 상태와 `code`가 나온다. 동시에 두 메시지를 보내면 하나만 받아들인다.
  - `running`인 실행을 남기고 다시 띄우면 `interrupted`가 된다. 재개한 실행의 `subject`는 원래 사용자, `requested_by`는 재개를 요청한 사람이다.
  - 토큰의 클레임이 계약과 맞고, 재개한 뒤에도 `sub`가 원래 사용자다.
- 서명 키, 토큰, 메시지 본문이 로그와 오류 응답에 없다.
- `aiagenthub_harness`에서 계약에 적힌 이름만 불러온다.
- `security-reviewer` 검토를 받았다. `make check`와 `make check-integration`이 통과한다.

## 참고

- 채우는 수용 기준: AC-01, AC-03, AC-06, AC-07, AC-09, AC-16.
- 진짜 하네스는 T-013이 만든다. 둘을 이어 돌리는 것은 T-017이다.

## 결과

(끝낼 때 채운다)
