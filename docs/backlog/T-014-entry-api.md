---
id: T-014
title: 진입 API
role: backend-dev
status: done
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

- `openapi.yaml`의 경로 전부, 백그라운드 실행과 이벤트 저장, SSE, 중단과 재개, 5분짜리 도구 토큰, 오류 형식, JSON 로그를 만들었다. 실행 명령은 `python -m aiagenthub_api`이고 컨테이너에서는 `--host 0.0.0.0`을 붙인다.
- 먼저 `contracts/`만 고치는 PR 11로 하네스와의 빈 약속 셋(로그를 남기는 방법, 시작 실패의 모양, 실행 주소)을 정했다.
- 검증: `make check`와 `make check-integration`이 통과했다. 통합 시험은 가짜 하네스를 끼운 진입 API를 하위 프로세스로 띄워, 계약의 `app.sql`을 적용한 진짜 PostgreSQL로 돈다. 응답을 모두 OpenAPI의 스키마와 맞춰 보고, SIGKILL 뒤의 중단 처리와 두 번의 재개, SIGTERM, 동시 요청, DB 장애, 로그와 오류에 비밀이 없는지를 확인한다.
- 정한 것
  - SIGTERM을 받으면 도는 실행을 취소하고 `interrupted`로 기록한 뒤 끝낸다. 열린 이벤트 스트림은 3초까지만 기다린다.
  - PostgreSQL이 저장하지 못하는 글자(NUL, 짝 없는 서로게이트)는 요청이면 400이고, 하네스의 이벤트면 U+FFFD로 바꿔 저장한다. 이벤트의 NaN과 무한대는 null이 된다.
  - 포트를 먼저 연 뒤에 남은 실행을 정리한다. 같은 포트로 실수로 하나 더 띄워도 도는 실행을 건드리지 않는다. 포트를 다르게 띄우면 여전히 막지 못한다(프로세스가 하나라는 전제).
  - 없는 경로와 메서드의 404와 405는 신원을 보지 않고 낸다.
- 받아들인 것: 본문의 크기와 `Host` 헤더를 검사하지 않는다. 루프백에만 여는 M1의 전제에 기댄 것이라, 통제 계층에서 신원을 붙일 때 함께 다룬다.
- 확인하지 못한 것: 진짜 하네스와 이어 돌리지 않았다(T-017). `runtime` 역할은 시험에서 `app`의 SELECT, INSERT, UPDATE 권한으로 흉내 냈다. 실제 역할은 T-010이 만든다.
