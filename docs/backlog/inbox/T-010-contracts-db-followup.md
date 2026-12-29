# DB 준비의 약속을 계약에 맞춰 적기

- 제안한 작업: T-010
- 필요한 역할: architect
- 고칠 경로: contracts/db/README.md, contracts/common.md, contracts/README.md, docs/03-workflow.md

## 무엇이 왜 필요한가

구현이 계약의 문구보다 좁거나, 계약에 없는 약속이 생겼다.

- `contracts/db/README.md`의 권한 표. `runtime`은 `app`에 추가하고 읽으며, 고치는 것은 `app.runs`의 `status`, `error_code`, `trace_id`, `finished_at`뿐이다. `DELETE`는 없다.
- `contracts/common.md`. 관리 역할, `runtime`, `ledger_reader`의 비밀번호는 서로 달라야 한다. 같으면 `migrate`가 `config.invalid`로 끝난다. 로그의 `service`에 `migrate`를, `config.invalid`에 `reason`을 더한다.
- 작업 순서. `db/`의 시험이 마이그레이션 결과를 `contracts/db/*.sql`과 비교하므로, 표 정의만 고친 계약 PR은 CI를 통과하지 못한다. DB 스키마는 계약과 마이그레이션을 한 PR에 담는 예외가 필요하다.

## 이것이 없으면

T-009가 비밀번호를 만들 때 서로 달라야 한다는 것을 모른다. 다음 스키마 변경은 "계약 먼저" 규칙대로 하면 CI에서 막힌다.
