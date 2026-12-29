# DB의 논리 모델

PostgreSQL 데이터베이스 하나에 스키마 셋을 둔다. `app.sql`과 `ledger.sql`은 빈 DB에서 그대로 실행된다. 실제 적용은 `db/`의 마이그레이션이 하고, 결과가 여기와 같은지 시험한다.

| 스키마 | 내용 | 만드는 곳 | 쓰는 곳 |
|---|---|---|---|
| `app` | 세션, 실행, 이벤트, 읽은 컨텍스트 패키지의 판 | `db/` | 진입 API, 하네스 |
| `checkpoint` | 하네스의 상태 | 빈 스키마는 `db/`, 테이블은 LangGraph의 `setup()` | 하네스 |
| `ledger` | 모의 지출 원장 | `db/` | MCP 서버 |

| 접속 역할 | 권한 |
|---|---|
| `runtime` | `app`은 읽기(SELECT)와 추가(INSERT). 고치기(UPDATE)는 `app.runs`의 `status`, `error_code`, `trace_id`, `finished_at` 네 열만. `checkpoint`에는 테이블을 만들고, 만든 테이블을 소유한다. `ledger`에는 권한이 없다 |
| `ledger_reader` | `ledger`의 읽기만 |

`app`과 `ledger`의 `DELETE`는 두 역할 모두에 없다. 그래서 두 역할은 이미 쓴 세션과 이벤트, 실행의 질문과 신원, 남긴 컨텍스트 패키지의 판을 고치거나 지우지 못한다.

- 두 역할은 슈퍼유저도 테이블 소유자도 아니다(`checkpoint`의 테이블은 예외). 마이그레이션은 별도의 관리 역할로 돌린다.
- 하네스는 접속의 `search_path`를 `checkpoint`로 두어 LangGraph의 테이블을 그 스키마에 넣는다. 비동기 체크포인터로 확인했다.
- 세션의 상태는 열로 두지 않는다. 가장 최근 실행의 상태다.
- `events.seq`는 세션의 마지막 번호에 1을 더한다. 세션의 이벤트는 실행을 맡은 프로세스 하나만 쓴다.
- `ledger`의 표는 M2에서 바뀌지 않는다. 교육훈련비의 지출도 `trips`와 `expenses`에 담는다(`docs/architecture/m2.md` 5절). 합성 데이터는 `docs/prd/prd-v0.md` 4.4절과 `docs/prd/prd-m2.md` 4.6절의 33칸이다.

## 읽은 컨텍스트 패키지의 판

`app.context_packages`는 하네스가 시작할 때 읽은 컨텍스트 패키지를 판마다 한 줄 남기는 표다(`contracts/context/README.md`의 "판을 남기고 되찾기").

- `runtime`에는 `app`의 다른 표처럼 읽기와 추가만 있다. 하네스는 `INSERT ... ON CONFLICT (version) DO NOTHING`으로 넣는다. 이미 있는 판이면 아무 일도 일어나지 않는다.
- 표는 `content`의 SHA-256이 `version`과 같은지 보지 않는다. 넣는 쪽이 맞게 넣고, 읽는 쪽이 아래 명령으로 확인한다.
- 판으로 그때의 내용을 되찾는 명령은 `python -m aiagenthub_db.context_package <판>`이다. 판은 64자를 모두 준다. 접속 주소는 `DATABASE_URL`(`runtime` 역할)로 받는다. 읽기만 한다.

| 끝나는 코드 | 뜻 | 표준 출력 |
|---|---|---|
| 0 | 그 판의 줄이 있고 `content`의 SHA-256이 판과 같다 | `content` 그대로. 줄 바꿈을 붙이지 않으므로 출력의 SHA-256이 판이다 |
| 1 | 줄은 있는데 `content`의 SHA-256이 판과 다르다. 남긴 뒤에 내용이 바뀐 것이다 | 없다 |
| 2 | 판이 16진수 소문자 64자가 아니거나 `DATABASE_URL`이 없다 | 없다 |
| 3 | 그 판의 줄이 없다 | 없다 |
| 4 | DB에서 읽지 못했다 | 없다 |

표준 오류에는 한 줄이 나온다. 0이면 패키지의 id와 남긴 때, 1이면 지금 내용의 SHA-256, 4면 예외의 종류다. 접속 정보는 나오지 않는다.
