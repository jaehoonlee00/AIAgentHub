---
id: T-025
title: 진입 API 시험의 DB 권한을 실제와 맞추기
role: backend-dev
status: done
phase: 4
milestone: M1
depends_on: [T-010, T-014]
owns: [services/api/tests/]
---

## 목표

진입 API가 권한 없는 표나 열을 고치게 바뀌면 모듈 시험에서 바로 드러나게 한다. 지금은 `services/api/tests/test_api.py`가 임시 역할에 `app`의 모든 표의 UPDATE를 주어, 전체를 이어 돌리는 T-017에서야 드러난다.

## 산출물

- 시험의 접속 역할이 `app`에서 실제 `runtime`과 같은 권한을 갖는다. 실제 권한은 `db/src/aiagenthub_db/grants.sql`에 있다. `app.runs`의 `status`, `error_code`, `trace_id`, `finished_at`만 고칠 수 있다.

## 완료 기준

- 시험의 역할로 `app.events`나 `app.runs`의 `subject`를 고치면 거부되는 것을 시험으로 확인한다.
- `grants.sql`의 `runtime` 권한이 바뀌었는데 이 시험이 옛 권한으로 계속 통과하는 일이 없다. `grants.sql`을 그대로 쓰거나 둘을 비교한다.
- `make check`와 `make check-integration`이 통과한다.

## 참고

- 막는 작업은 없지만 T-017보다 먼저 끝나면 T-017에서 찾을 문제가 줄어든다.
- T-010이 시험의 사본을 진짜 `runtime` 역할로 한 번 돌려 통과했다. 지금 코드에 권한 문제는 없을 것이다.
- `grants.sql`은 지금의 시험 DB에 그대로 실행되지 않는다. `checkpoint`와 `ledger` 스키마, 이름이 정해진 두 역할이 있어야 하는데, 시험은 `app.sql`만 적용하고 역할 이름을 무작위로 짓는다. 역할은 DB가 아니라 서버 전체에 걸린다.
- 진입 API의 코드를 고쳐야 통과하면 `services/api/`의 한두 줄은 `docs/03-workflow.md`에 따라 같은 PR에 넣는다.

## 결과

- `services/api/tests/test_api.py`의 DB를 준비 명령(`python -m aiagenthub_db`)으로 만들고, 진입 API는 진짜 `runtime` 역할로 접속한다. 시험에 따로 적은 권한이 없으므로 `grants.sql`이 바뀌면 시험의 권한도 바뀐다.
- `runtime`이 `app.events`, `app.runs`의 `subject`, `app.sessions`를 고치거나 이벤트를 지우려 하면 거부되는 것을 시험으로 확인한다.
- 사본에서 두 가지를 일부러 망가뜨려 시험이 실패하는 것을 확인했다. `grants.sql`에서 `trace_id`의 UPDATE를 뺀 것과, 진입 API가 `app.runs`의 `message`도 고치게 한 것이다.
- 진입 API의 코드는 고치지 않았다.
- `runtime`과 `ledger_reader`는 서버 전체에 하나씩이다. `db/tests/`와 이 시험은 같은 서버에서 동시에 돌리지 못한다. 나눠 돌리려면 PostgreSQL을 따로 띄운다. 끝나면 두 역할을 지우므로 시험 전용 서버에만 돌린다.
