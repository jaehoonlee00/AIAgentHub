---
id: T-024
title: 구현에서 정해진 것을 계약에 적기
role: architect
status: done
phase: 4
milestone: M1
depends_on: [T-010, T-013]
owns: [contracts/common.md, contracts/README.md, contracts/db/README.md, contracts/harness/README.md, docs/03-workflow.md]
---

## 목표

T-010과 T-013이 정한 것을 계약에 옮겨, 다른 모듈의 코드를 읽지 않고도 알 수 있게 한다. 동작은 바꾸지 않는다.

## 산출물

- `contracts/db/README.md`의 권한 표. `runtime`은 `app`을 읽고 추가하며, 고치는 것은 `app.runs`의 `status`, `error_code`, `trace_id`, `finished_at`뿐이다. `app`과 `ledger`에 `DELETE`는 없다.
- `contracts/common.md`
  - 관리 역할, `runtime`, `ledger_reader`의 비밀번호는 서로 달라야 한다. 같으면 `migrate`가 `config.invalid`로 끝난다.
  - 로그의 `service`에 `migrate`를 더한다. `migrate`의 `config.invalid`에는 `reason`이 붙는다.
  - 설정 표에 `OTEL_SDK_DISABLED`. `true`면 하네스가 시작하지 않는다.
- `contracts/harness/README.md`의 오류 코드 표. 모델의 408은 `model_unavailable`, 길이 제한에 잘린 답과 빈 답은 `model_error`다.
- `docs/03-workflow.md`와 `contracts/README.md`의 "계약 먼저" 규칙에 DB 스키마의 예외. `db/`의 시험이 마이그레이션 결과를 `contracts/db/*.sql`과 비교하므로, 표 정의만 고친 계약 PR은 CI를 통과하지 못한다. 스키마는 계약과 마이그레이션을 한 PR에 담고 `architect` 검토를 받는다.

## 완료 기준

- 적은 내용마다 근거가 된 코드(`db/src/aiagenthub_db/`, `services/harness/src/`)와 대조했다. 다르면 코드를 고치지 않고 `inbox/`에 제안한다.
- `make check`가 통과한다.

## 참고

- 막는 작업은 없다.
- T-016도 `contracts/`를 고치는 작은 PR을 열 수 있다. `inbox/T-015-tool-result-attribute.md`(도구 결과 속성의 형식)는 T-016이 맡았으니 여기서 다루지 않는다.
- `CLAUDE.md`의 "계약 먼저"는 요약이라 고치지 않는다. 예외는 `docs/03-workflow.md`에 둔다.
- `docs/architecture/m1.md`와 `contracts/telemetry/README.md`는 T-026이 고친다.

## 결과

- 산출물에 적힌 다섯 가지를 계약과 작업 흐름 문서에 옮겼다. 코드의 동작은 바꾸지 않았다.
- 코드와 대조했고 어긋난 것은 없었다. 그래서 `inbox/`에 새로 넣은 제안도 없다.
  - DB 권한: `db/src/aiagenthub_db/grants.sql`과 `db/tests/test_prepare.py`의 `test_table_privileges`
  - 비밀번호, `service`, `reason`: `db/src/aiagenthub_db/__main__.py`의 `read_config`와 `log`. `config.invalid`의 `reason`은 `missing`, `malformed`, `reused` 셋이다.
  - `OTEL_SDK_DISABLED`: `services/harness/src/aiagenthub_harness/settings.py`
  - 오류 코드: `services/harness/src/aiagenthub_harness/model.py`의 `error_code`와 `is_usable`
  - DB 스키마의 예외: `db/tests/test_prepare.py`의 `test_result_matches_the_contracts`. 비교하는 것은 표 정의뿐이라 예외도 `contracts/db/*.sql`로 좁혔다. 권한만 바꿀 때는 계약을 먼저 병합하는 규칙 그대로다.
- `owns` 밖에서 고친 것: `.env.example`에 두 줄. 설정 표의 변수가 이 파일에 없으면 `make check`가 실패한다. 이 파일을 맡은 T-017은 아직 시작 전이다.
- `code-reviewer`, `architect`, `security-reviewer`가 검토했고 막는 지적은 없었다. 결과는 PR 23에 있다.
- 알려진 한계: 비밀번호 비교는 `DATABASE_ADMIN_URL`이나 `PGPASSWORD`에 든 관리 비밀번호만 본다. 다른 방법으로 접속하면 관리 비밀번호가 겹쳐도 알아채지 못한다. 지금 Compose 구성은 `DATABASE_ADMIN_URL`에 넣는다.
