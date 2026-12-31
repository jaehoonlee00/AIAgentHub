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
| `ledger_intake`, `ledger_writer` | M3에서 생겼다. 아래 "전용"의 표에 있다 |

`app`과 `ledger`의 `DELETE`는 어느 역할에도 없다. 그래서 `runtime`과 `ledger_reader`는 이미 쓴 세션과 이벤트, 실행의 질문과 신원, 남긴 컨텍스트 패키지의 판을 고치거나 지우지 못한다.

- 접속 역할은 슈퍼유저도 테이블 소유자도 아니다(`checkpoint`의 테이블은 예외). 마이그레이션은 별도의 관리 역할로 돌린다.
- 하네스는 접속의 `search_path`를 `checkpoint`로 두어 LangGraph의 테이블을 그 스키마에 넣는다. 비동기 체크포인터로 확인했다.
- 세션의 상태는 열로 두지 않는다. 가장 최근 실행의 상태다.
- `events.seq`는 세션의 마지막 번호에 1을 더한다. 세션의 이벤트는 실행을 맡은 프로세스 하나만 쓴다.
- `ledger`의 표는 M2에서 바뀌지 않는다. M3에서 전용의 표 둘과 접속 역할 둘이 생겼다(아래 "전용"). 교육훈련비의 지출도 `trips`와 `expenses`에 담는다(`docs/architecture/m2.md` 5절). 합성 데이터는 `docs/prd/prd-v0.md` 4.4절과 `docs/prd/prd-m2.md` 4.6절의 33칸이다.

## 읽은 컨텍스트 패키지의 판

`app.context_packages`는 하네스가 시작할 때 읽은 컨텍스트 패키지를 판마다 한 줄 남기는 표다(`contracts/context/README.md`의 "판을 남기고 되찾기").

- `runtime`에는 `app`의 다른 표처럼 읽기와 추가만 있다. 하네스는 `INSERT ... ON CONFLICT (version) DO NOTHING`으로 넣는다. 그 판의 줄이 이미 있으면 내용이 같든 다르든 그 줄이 그대로 남고 오류가 나지 않는다.
- 표는 `content`의 SHA-256이 `version`과 같은지 보지 않는다. 넣는 쪽이 맞게 넣고, 읽는 쪽이 아래 명령으로 확인한다. `package_id`와 `recorded_at`도 넣는 쪽이 적은 값이다. 해시가 보증하는 것은 `content`뿐이다.
- 판으로 그때의 내용을 되찾는 명령은 `python -m aiagenthub_db.context_package <판>`이다. 판은 64자를 모두 준다. 접속 주소는 `DATABASE_URL`(`runtime` 역할)로 받는다. 읽기만 한다. 로컬 구성에서는 `runtime` 컨테이너에서 돌린다. 그 이미지에 `aiagenthub_db`가 들어 있고 `DATABASE_URL`이 그 컨테이너에 있다. 종단 시험의 기반(T-047, `evals/e2e/`)이 구성을 띄워 이 명령을 돌린다.

| 끝나는 코드 | 뜻 | 표준 출력 |
|---|---|---|
| 0 | 그 판의 줄이 있고 `content`의 SHA-256이 판과 같다 | `content` 그대로. 줄 바꿈을 붙이지 않으므로 출력의 SHA-256이 판이다 |
| 1 | 줄은 있는데 `content`의 SHA-256이 판과 다르다. 처음부터 판과 다른 내용으로 넣었거나, 관리 역할이 남긴 뒤에 바꾼 것이다. `runtime`은 남긴 줄을 바꾸지 못한다 | 없다 |
| 2 | 판이 16진수 소문자 64자가 아니거나 `DATABASE_URL`이 없다 | 없다 |
| 3 | 그 판의 줄이 없다 | 없다 |
| 4 | DB에서 읽지 못했다 | 없다 |

표준 오류에는 한 줄이 나온다. 0이면 패키지의 id와 남긴 때, 1이면 지금 내용의 SHA-256, 4면 예외의 종류다. 접속 정보는 나오지 않는다. 내용은 넣는 쪽이 정한 글이므로 터미널에 바로 내지 말고 파일이나 파이프로 받는다.

### 판의 자리를 먼저 차지하는 것

`runtime`의 접속을 쥔 쪽은 아직 남지 않은 판의 자리에 틀린 내용을 먼저 넣을 수 있다. 판은 저장소의 패키지에서 미리 계산할 수 있다.

- 그 판의 자리는 먼저 넣은 줄이 차지한다. 뒤에 뜬 하네스의 `INSERT`는 오류 없이 지나간다.
- **하네스가 알아챈다.** 넣은 뒤 그 판의 줄을 다시 읽어 자기 내용과 견주고, 다르면 뜨지 않는다(`contracts/context/README.md`의 "판을 남기고 되찾기", ADR-T057-01). 그래서 하네스가 돈 판은 그 내용이 이 표에 맞게 있다. 견주는 때는 시작할 때 한 번이다.
- `runtime`으로는 그 줄을 고치거나 지울 수 없다. 관리 역할이 그 줄을 지워야 그 판으로 하네스를 띄울 수 있다. `runtime`의 접속을 쥔 쪽이 하네스를 뜨지 못하게 할 수 있다는 뜻이다. 그쪽은 가짜 실행과 이벤트를 넣을 수도 있어 새로 생기는 힘은 아니고, 조용히 기록을 잃는 것보다 뜨지 않는 쪽이 낫다고 보았다.
- 틀린 내용이 맞는 것처럼 나오지는 않는다. 되찾는 명령은 해시가 맞을 때만 내놓는다.

표는 여전히 `content`의 해시를 직접 보지 않는다. 표에 `CHECK`를 두는 것은 M2에서 하지 않는다. 다시 볼 때는 통제 계층이다(ADR-T057-01).

## 전용 (M3부터)

M3에서 `ledger`에 표 둘과 접속 역할 둘이 생겼다. 표의 정의는 `ledger.sql`에 있고 마이그레이션은 `db/`의 `0005_t086_ledger_transfers.sql`이다(T-086). 이유는 `docs/decisions/ADR-T083-03-ledger-write-model-and-roles.md`에 있다.

| 표 | 줄 하나가 | 넣는 쪽 | 바꾸는 쪽 |
|---|---|---|---|
| `ledger.transfer_requests` | 전용 신청 하나. 신청의 상태는 이 줄에서만 읽는다 | 접수 도구(`ledger_intake`) | 실행 서비스(`ledger_writer`)가 결정의 열만 |
| `ledger.transfers` | 원장에 반영된 전용 하나 | 실행 서비스(`ledger_writer`) | 없다. 넣기만 한다 |

**편성은 그 자리에서 고치지 않는다.** `ledger.budgets.allocated`는 처음의 편성으로 남고, 지금의 편성은 `allocated + 받은 전용의 합 − 보낸 전용의 합`이다. 전용의 줄 하나가 두 칸을 함께 바꾸므로 한 칸만 바뀐 때가 없다. 그 줄이 있으면 반영된 것이고 없으면 반영되지 않은 것이다.

| 접속 역할 | 권한 | 갖는 프로세스 |
|---|---|---|
| `ledger_reader` | `ledger`의 읽기만(새 표 둘 포함) | 원장 MCP 서버(조회, 접수할 때의 값 읽기, 상태 읽기), 검사 서비스는 DB에 닿지 않는다 |
| `ledger_intake` | `ledger.transfer_requests`의 읽기와, 접수의 열 15개만 넣기(`request_id`부터 `contract_version`까지. `requested_at`과 `status`는 기본값이 정한다). 다른 표에는 권한이 없다 | 원장 MCP 서버(`request_budget_transfer`만 이 접속을 쓴다) |
| `ledger_writer` | `ledger`의 읽기. `ledger.transfer_requests`의 결정의 열 7개만 고치기(`status`, `decided_by`, `decided_at`, `decision_id`, `rejection_reason`, `failure_reason`, `finished_at`). `ledger.transfers`에 넣기 | 실행 서비스(`expense-ledger-writer`) 하나 |

- 세 역할 모두 `DELETE`와 `TRUNCATE`가 없고, `ledger.budgets`, `trips`, `expenses`, `policies`를 고치지 못한다. `runtime`은 여전히 `ledger`에 권한이 없다. 세 역할은 슈퍼유저도 테이블 소유자도 아니다.
- 비밀번호는 역할마다 다르다. `migrate`가 `LEDGER_INTAKE_DB_PASSWORD`와 `LEDGER_WRITER_DB_PASSWORD`를 더 받는다. 관리 역할, `runtime`, `ledger_reader`의 것까지 다섯이 서로 달라야 한다.
- **코드가 틀려도 DB가 막는 것.** 표의 제약과 방아쇠가 아래를 거절한다. 실행 서비스나 접수 도구의 조건문에만 기대지 않는다.
  - 같은 세션의 같은 단계로 두 번째 신청(`UNIQUE (session_id, step_id)`)
  - 없는 칸, 같은 부서 사이의 신청
  - 접수의 열을 고치는 것, 접수하면서 상태를 정하는 것
  - 자기가 낸 신청의 결정(`decided_by <> requested_by`)
  - 정해진 길 밖의 상태 변화. `pending → approved | rejected`, `approved → executed | failed`만 된다. 끝난 신청은 바뀌지 않는다
  - 승인되지 않은 신청의 전용 줄, 신청과 값이 다른 전용 줄, 같은 신청의 두 번째 전용 줄, 전용 줄 없이 `executed`가 되는 것
  - 전용 줄이 있는데 `executed`가 아닌 신청. 전용 줄이 있는 신청은 `failed`가 되지 못하고, 전용 줄을 넣은 트랜잭션은 그 신청이 `executed`여야 커밋된다(미뤄진 제약 방아쇠 `transfer_is_executed`). 전용 줄을 넣는 방아쇠는 신청 줄을 `FOR UPDATE`로 잠그고 읽는다. 그래서 다른 접속이 그 신청을 바꾸는 중이면 그것이 끝난 뒤의 상태를 보고, 넣은 쪽이 끝날 때까지 다른 접속은 그 신청을 바꾸지 못한다. T-083의 보안 검토가 두 접속으로 재현한 경우(전용 줄을 넣고 커밋하기 전에 다른 접속이 `failed`로 바꾸기)를 닫는다(T-086)
- 위의 규칙 가운데 방아쇠와 제약이 보는 넣기와 고치기는 관리 역할에도 걸린다. 지우기는 방아쇠가 보지 않는다. 관리 역할이 `ledger.transfers`의 줄만 지우면 `executed`인데 전용 줄이 없는 신청이 남는다. 세 접속 역할에는 지우는 권한이 없고, 되돌리는 명령은 두 표를 함께 비운다. 방아쇠를 끄거나 고치는 것도 표의 소유자(관리 역할)만 한다.
- 거절 사유의 제약은 글자의 코드로 제어 문자와 줄 나눔을 가린다. DB의 인코딩이 UTF-8일 때만 맞으므로 마이그레이션은 인코딩이 UTF-8이 아니면 멈춘다.
- 신청과 전용의 값에서 DB가 막지 **못하는** 것은 둘이다. 관리 역할의 지우기(위)와 권고 잠금을 쥐는 것(아래 "실행 서비스가 쓰는 방법")은 따로 적었다. 보내는 부서의 책임자가 아닌 사람의 승인(정책이 본다. DB는 조직을 모른다)과, 실행할 때 잔액이 모자란 전용(값을 계산하는 식이 패키지에 있어 DB가 모른다. `available_before >= amount`는 실행 서비스가 적은 값을 볼 뿐이다).

### 실행 서비스가 쓰는 방법

1. **승인을 적는다**(트랜잭션 하나). `UPDATE … SET status = 'approved', decided_by, decided_at, decision_id WHERE request_id = … AND status = 'pending'`. 바뀐 줄이 없으면 지금의 상태를 읽어 `contracts/approvals/writer.openapi.yaml`대로 답한다.
2. **실행한다**(트랜잭션 하나. `READ COMMITTED`).
   1. 보내는 칸을 잠근다. `pg_advisory_xact_lock`에 보내는 칸(부서, 비목, 분기)에서 만든 키를 준다(아래 "권고 잠금의 키"). 같은 칸에서 보내는 실행은 한 번에 하나만 돈다. 기다리는 시간은 5초(`lock_timeout`)다.
   2. 신청 줄을 `FOR UPDATE`로 읽는다. `approved`가 아니면 아무것도 하지 않고 끝낸다.
   3. 보내는 칸에서 계약의 기준 지표를 다시 계산한다. 접수 도구와 같은 코드, 같은 패키지의 식이다. 잠근 뒤에 새 문장으로 읽어야 앞선 실행이 커밋한 전용이 보인다.
   4. 값이 금액 이상이면 `ledger.transfers`에 줄을 넣고 신청을 `executed`로 바꾼다. 모자라면 줄을 넣지 않고 `failed`, `insufficient_balance`로 바꾼다.
- 1번과 2번을 나눈 까닭은 승인(사람의 결정)이 실행의 성패와 따로 남아야 해서다. 2번이 끊겨도 승인은 남고, 다시 띄운 실행 서비스나 같은 승인의 재요청이 사람 없이 2번을 마친다.
- 2번의 넣기와 상태 바꾸기는 한 트랜잭션이라, 커밋되기 전에 죽으면 둘 다 없고 커밋된 뒤에 죽으면 둘 다 있다. "원장에는 반영됐는데 결과를 적지 못한" 때가 없다.
- 실행 서비스는 시작할 때 `approved`로 남은 신청을 모두 찾아 2번을 한다. 도는 동안에는 30초마다 같은 것을 한다.
- 문장 하나의 시간을 10초(`statement_timeout`)로 묶는다. 트랜잭션 전체의 제한이 아니다. 부른 쪽(승인 창구)은 15초를 기다린다.
- 보내는 칸의 권고 잠금을 신청 줄의 잠금보다 먼저 잡는다(2번의 1, 2). 전용 줄을 넣을 때 방아쇠가 같은 신청 줄을 다시 잠그는데, 이미 잡은 줄이라 기다리지 않는다. 순서를 거꾸로 하면 계약의 순서로 도는 다른 실행과 교착이 되어 PostgreSQL이 한쪽을 끊는다. 자료는 맞게 남는다.
- 전용 줄이 있는데 `executed`가 아닌 신청의 거절(`transfer_is_executed`)은 문장이 아니라 커밋에서 난다. 커밋이 성공한 뒤에만 실행됐다고 답한다. `lock_timeout`은 방아쇠 안의 잠금 기다림에도 걸린다.
- 권고 잠금은 권한을 보지 않는다. 보내는 칸의 키를 아는 접속 역할은 그 잠금을 쥐어 실행을 기다리게 할 수 있다. 신청은 `approved`로 남고 원장은 틀려지지 않는다. DB가 막지 못하는 것이고 M3에서는 받아들인다.
- 잠금의 키는 받는 칸에는 걸지 않는다. 받는 쪽은 늘기만 하므로 다른 실행의 잔액 확인을 틀리게 하지 않는다.
- 집행과 약정을 고치는 프로세스는 M3에 없다. 생기면 그것도 같은 잠금을 잡아야 2번의 확인이 맞다.
- **커밋의 성패를 모를 때**(커밋을 보낸 뒤 접속이 끊겼다)는 바뀐 것이 없다고 답하지 않는다. 신청을 다시 읽어 그 상태로 답하고, 읽지 못하거나 아직 앞의 상태로 보이면 500 `internal_error`로 답한다. 앞의 상태로 보여도 커밋이 아직 끝나지 않은 것일 수 있어서다. 승인 창구는 이것을 `execution_unknown`으로 전한다. 커밋에 DB가 거절로 답한 것(제약 위반인 SQLSTATE 23 부류, 직렬화 실패 40001, 교착 40P01)은 반영되지 않은 것이 확실하므로 모르는 것으로 치지 않는다(T-093).
- 승인을 적은 요청은 그 뒤에 무슨 일이 있어도 503 `ledger_unavailable`로 답하지 않는다. 그 코드는 "이 요청으로 바뀐 것이 없다"는 뜻이다. 커밋의 성패를 몰랐다가 다시 읽은 신청에 이 요청의 `decision_id`가 적혀 있으면 이 요청이 적은 것으로 친다.

### 권고 잠금의 키

보내는 칸의 키는 64비트 정수 하나다(`pg_advisory_xact_lock(bigint)`). 글 넷(`ledger.budgets`, 부서, 비목, 분기)을 UTF-8로 바꿔 0x00 한 바이트를 사이에 두고 잇고, 그 SHA-256의 앞 8바이트를 부호 있는 빅 엔디언 정수로 읽는다. 구현은 `expense_ledger.writer.store`의 `lock_key`다. 같은 값을 SQL로는 이렇게 만든다.

```sql
SELECT ('x' || encode(substring(sha256(
    convert_to('ledger.budgets', 'UTF8') || '\x00'::bytea || convert_to(부서, 'UTF8') || '\x00'::bytea
    || convert_to(비목, 'UTF8') || '\x00'::bytea || convert_to(분기, 'UTF8')) from 1 for 8), 'hex'))::bit(64)::bigint;
```

- 예: 영업2팀, 국내출장비, 2026-Q4의 키는 `2713515491974735567`이다. 실행 서비스의 시험이 이 값과, 위 SQL이 코드와 같은 값을 내는지를 본다.
- PostgreSQL의 글에는 0x00이 들어갈 수 없어서, 이어 붙이면 같은 글이 되는 다른 칸이 같은 키를 갖지 않는다. 서로 다른 칸의 키가 우연히 같으면(2^64 가운데 하나) 두 칸의 실행이 서로를 기다릴 뿐이고 원장은 틀려지지 않는다.
- 정수 둘을 받는 권고 잠금(`pg_advisory_xact_lock(int, int)`)은 다른 공간이라 이 키와 부딪히지 않는다. `ledger`에서 권고 잠금을 새로 쓰는 코드는 첫 글(`ledger.budgets`)을 다른 이름으로 바꿔 키를 만든다.
- **집행이나 약정을 고치는 쓰기가 생기면 고치는 칸에서 만든 같은 키를 같은 트랜잭션에서 잡는다.** 잡지 않으면 실행 서비스가 다시 계산한 잔액과 커밋 사이에 그 칸의 값이 바뀔 수 있다.

### 원장을 처음으로 되돌리기

`python -m aiagenthub_db.reset_transfers`가 두 표를 비운다(`TRUNCATE ledger.transfers, ledger.transfer_requests`). 접속 주소는 `DATABASE_ADMIN_URL`(관리 역할)로 받는다. 세 접속 역할로는 하지 못한다. 인자는 없다. 끝나는 코드는 0(비웠다), 2(인자가 있거나 `DATABASE_ADMIN_URL`이 없다), 4(DB에서 하지 못했다)이고, 표준 오류에 한 줄이 나온다. 접속 정보는 나오지 않는다. 전용이 한 건도 없는 원장이 처음의 원장이다(`docs/prd/prd-m3.md` 4.6절). `budgets`와 그 밖의 표는 건드리지 않는다. 로컬 구성에서는 `migrate` 컨테이너의 이미지로 돌리고, `infra/`가 명령 하나(`make reset-ledger`)로 감싼다. 운영에서 쓰는 명령이 아니다. 시험과 시연에만 쓴다.
