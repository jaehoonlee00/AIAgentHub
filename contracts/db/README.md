# DB의 논리 모델

PostgreSQL 데이터베이스 하나에 스키마 셋을 둔다. `app.sql`과 `ledger.sql`은 빈 DB에서 그대로 실행된다. 실제 적용은 `db/`의 마이그레이션이 하고, 결과가 여기와 같은지 시험한다.

| 스키마 | 내용 | 만드는 곳 | 쓰는 곳 |
|---|---|---|---|
| `app` | 세션, 실행, 이벤트 | `db/` | 진입 API |
| `checkpoint` | 하네스의 상태 | 빈 스키마는 `db/`, 테이블은 LangGraph의 `setup()` | 하네스 |
| `ledger` | 모의 지출 원장 | `db/` | MCP 서버 |

| 접속 역할 | 권한 |
|---|---|
| `runtime` | `app`은 읽기(SELECT)와 추가(INSERT). 고치기(UPDATE)는 `app.runs`의 `status`, `error_code`, `trace_id`, `finished_at` 네 열만. `checkpoint`에는 테이블을 만들고, 만든 테이블을 소유한다. `ledger`에는 권한이 없다 |
| `ledger_reader` | `ledger`의 읽기만 |

`app`과 `ledger`의 `DELETE`는 두 역할 모두에 없다. 그래서 두 역할은 이미 쓴 세션과 이벤트, 실행의 질문과 신원을 고치거나 지우지 못한다.

- 두 역할은 슈퍼유저도 테이블 소유자도 아니다(`checkpoint`의 테이블은 예외). 마이그레이션은 별도의 관리 역할로 돌린다.
- 하네스는 접속의 `search_path`를 `checkpoint`로 두어 LangGraph의 테이블을 그 스키마에 넣는다. 비동기 체크포인터로 확인했다.
- 세션의 상태는 열로 두지 않는다. 가장 최근 실행의 상태다.
- `events.seq`는 세션의 마지막 번호에 1을 더한다. 세션의 이벤트는 실행을 맡은 프로세스 하나만 쓴다.
- M2에서 `app.context_packages`가 더해진다. 하네스가 읽은 컨텍스트 패키지를 판마다 한 줄 남기는 표이고, `runtime`에는 다른 `app`의 표처럼 읽기와 추가만 준다. 정의는 `contracts/pending/db/app-context-packages.sql`에 있고, 마이그레이션과 한 PR에서 `app.sql`로 옮긴다. `ledger`의 표는 M2에서 바뀌지 않는다. 교육훈련비의 지출도 지금의 `trips`와 `expenses`에 담는다(`docs/architecture/m2.md` 5절).
