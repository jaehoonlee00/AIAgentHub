---
id: T-093
title: 전용을 실행하는 서비스 (expense-ledger-writer)
role: backend-dev
status: done
phase: 4
milestone: M3
depends_on: [T-091]
owns: [services/mcp-servers/expense-ledger/, contracts/db/README.md, contracts/approvals/, contracts/common.md]
---

## 목표

승인과 거절을 적고 전용을 원장에 한 번만 반영하는 서비스를 만든다(ADR-T083-03, ADR-T083-04). 쓰기 역할 `ledger_writer`를 가진 단 하나의 프로세스다. 원장 MCP 서버와 같은 코드 묶음의 다른 실행 파일(`python -m expense_ledger.writer`)이고 MCP 서버가 아니다.

## 산출물

- `contracts/approvals/writer.openapi.yaml`의 API. 신청 읽기와 목록, 승인(`pending → approved`를 조건부로 적고 이어서 실행), 거절.
- 실행: 보내는 칸을 잠그고(권고 잠금), 기준 지표를 다시 계산하고, 전용 줄을 넣고 신청을 `executed`로 바꾸는 한 트랜잭션. 모자라면 `failed`와 `insufficient_balance`. 부른 쪽이 끊겨도 시작한 트랜잭션을 그만두지 않는다.
- 다시 뜬 뒤 `approved`이고 `applied: false`인 신청의 남은 실행을 마친다. 사람이 다시 승인하지 않는다.
- 시험용 멈춤. 이름과 값은 계약이 정했다(`contracts/approvals/README.md`의 `TEST_WRITER_PAUSE`와 `TEST_WRITER_PAUSE_SECONDS`). `contracts/common.md`의 표와 `.env.example`에는 T-095가 넣는다.
- 권고 잠금의 키를 만드는 법을 `contracts/db/README.md`에 적는다. 집행이나 약정을 고치는 쓰기가 생기면 같은 키를 잡아야 한다.

## 완료 기준

진짜 PostgreSQL(`integration`)에서 HTTP로 직접 시험한다.

- 같은 승인을 두 번 차례로, 둘을 동시에 보내도 전용 줄은 하나다(AC-M3-08).
- 승인을 적은 뒤 전용 줄을 넣기 전, 전용 줄을 넣은 뒤 커밋 전, 커밋 뒤 답하기 전에 각각 죽였다 띄우면 실행 횟수가 정확히 1이고 `applied`가 원장의 실제와 맞는다(AC-M3-09, 13).
- 같은 칸에서 보내는 신청 둘을 승인하면 앞의 것은 실행되고 뒤의 것은 잔액이 모자라 `failed`다. 보내는 칸의 가용 잔액이 0보다 작아지지 않는다(AC-M3-12). **같은 칸의 실행 둘을 동시에 돌려** 잠금과 다시 계산이 맞는지 본다. T-083은 한 접속으로 차례로만 보았다.
- 거절은 사유와 함께 남고, 끝난 신청을 반대로 결정하면 409 `already_decided`다(AC-M3-03).
- 승인을 적는 트랜잭션의 커밋 도중 접속이 끊기면 커밋됐는지 모른다. 그때 503 `ledger_unavailable`("바뀐 것 없음")로 답하지 않는다. 신청을 다시 읽어 답하거나, 답하지 않아 승인 창구가 `execution_unknown`을 주게 한다. 시험에 있다.
- 쓰기 역할의 접속 주소가 없거나 패키지를 읽지 못하면 뜨지 않는다. DB에 닿지 못하면 503 `ledger_unavailable`이고 신청은 그대로다.
- `make check`, `make check-integration`이 통과한다. `architect`(`contracts/db/README.md`), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable. 한 번만 실행되는지가 M3의 중심이다.
- 채우는 수용 기준: AC-M3-02, 03, 08, 09, 12, 13.
- 실행 서비스는 누가 승인해도 되는지를 보지 않는다. 사람의 인증도 하지 않는다. 승인 창구(T-092)의 일이다.
- 원장 MCP 서버의 프로세스에는 `LEDGER_WRITER_DATABASE_URL`을 읽는 코드가 닿지 않게 한다.
- T-094와 함께 돈다. 경로가 겹치지 않는다.
- T-091이 알린 것: 함께 쓸 코드를 `expense_ledger`에 떼어 두었다. `baseline.py`는 계약 조항(`metric_at_least`)의 지표를 패키지의 식으로 읽는다(`baseline.of(package, tool)`, `baseline.read(conn, package, metric, cell)`. 칸이 없으면 `MissingCellError`). `ledger.read_cells_on(conn, …)`은 이미 연 연결(거래 안)에서 칸을 읽는다. `transfers.open_pool(url)`은 접속 풀을 여는데, 문장마다 바로 커밋하는 접속을 준다. 실행 서비스가 그대로 쓰면 승인의 기록과 실행이 한 트랜잭션에 들지 않으므로 트랜잭션을 스스로 열거나 따로 연다. 실행 서비스가 같은 거래에서 기준값을 다시 읽을 때 이것을 쓰면 접수와 식이 갈리지 않는다.
- T-091이 알린 것: `tests/test_metrics.py`는 `expense_ledger/*.py`의 글에서 패키지의 지표 이름(한글)을 찾는다. 새 모듈의 주석과 문구에 그 낱말을 쓰면 실패한다.
- T-091이 알린 것: 원장 MCP 서버의 설정(`config.py`)은 `LEDGER_WRITER_DATABASE_URL`을 읽지 않는다. 실행 서비스의 설정은 따로 둔다. 상태 도구의 `applied`는 `ledger.transfers`에 그 신청의 줄이 있는지로 답한다.
- T-092가 알린 것: 승인 창구는 실행 서비스의 답을 형식을 본 뒤에만 쓴다(`contracts/approvals/README.md`의 "실행 서비스의 답을 읽는 방법"). 200의 본문은 `TransferRequest`의 모든 항목이 있고 다른 항목이 없어야 한다. 시각에는 시간대가, UUID는 줄표가 든 소문자 꼴이어야 한다. 오류는 코드와 상태의 짝(`request_not_found` 404, `already_decided` 409, `self_approval` 403, `invalid_request` 400, `ledger_unavailable` 503)이 맞아야 한다. 승인의 200은 `status`가 `approved`, `executed`, `failed` 가운데 하나, 거절의 200은 `rejected`여야 한다. 목록에는 물은 부서와 상태의 신청만 넣는다. 맞지 않는 답은 읽기에서는 `ledger_unavailable`, 결정에서는 `execution_unknown`이 된다.
- T-092가 알린 것: 승인 창구는 신청을 읽는 데 3초, 결정에 15초를 기다린다. 거절 사유의 Cf와 Cs 글자는 승인 창구만 거른다. 실행 서비스와 DB의 규칙은 그대로다. 가짜 실행 서비스(`services/approvals/tests/fakes.py`)가 승인 창구가 기대하는 답의 예다.
- T-091이 알린 것: 함께 쓸 코드를 `expense_ledger`에 떼어 두었다. `baseline.py`는 계약 조항(`metric_at_least`)의 지표를 패키지의 식으로 읽는다(`baseline.of(package, tool)`, `baseline.read(conn, package, metric, cell)`. 칸이 없으면 `MissingCellError`). `ledger.read_cells_on(conn, …)`은 이미 연 연결(거래 안)에서 칸을 읽는다. `transfers.open_pool(url)`은 접속 풀을 연다. 실행 서비스가 같은 거래에서 기준값을 다시 읽을 때 이것을 쓰면 접수와 식이 갈리지 않는다.
- T-091이 알린 것: `tests/test_metrics.py`는 `expense_ledger/*.py`의 글에서 패키지의 지표 이름(한글)을 찾는다. 새 모듈의 주석과 문구에 그 낱말을 쓰면 실패한다.
- T-091이 알린 것: 원장 MCP 서버의 설정(`config.py`)은 `LEDGER_WRITER_DATABASE_URL`을 읽지 않는다. 실행 서비스의 설정은 따로 둔다. 상태 도구의 `applied`는 `ledger.transfers`에 그 신청의 줄이 있는지로 답한다.

## 결과

실행 서비스를 `expense_ledger.writer`(같은 코드 묶음의 하위 패키지)로 만들었다. `python -m expense_ledger.writer --host … --port 9104`로 띄운다.

**만든 것**

- `writer/config.py`: 설정. `LEDGER_WRITER_DATABASE_URL`을 읽는 코드는 이 파일 하나이고, 원장 MCP 서버의 프로세스는 `expense_ledger.writer`를 불러오지 않는다(시험이 본다).
- `writer/store.py`: 읽기, 결정을 적는 트랜잭션, 실행하는 트랜잭션, 남은 실행 마치기. 기준값은 T-091의 `baseline.read`로 다시 읽는다.
- `writer/app.py`: HTTP(Starlette). 결정은 요청과 따로 도는 작업으로 돌려 부른 쪽이 끊어도 끝까지 한다. 시작할 때와 30초마다 `approved`로 남은 신청을 마친다. 멈출 때 하던 일을 20초까지 기다린다.
- 함께 쓰려고 고친 것: `logs.setup(service)`(로그의 `service`), `context.load`가 받는 설정의 타입.

**정한 것** (계약에 적었다)

- 권고 잠금의 키: 글 넷(`ledger.budgets`, 부서, 비목, 분기)을 0x00으로 이은 UTF-8의 SHA-256 앞 8바이트(부호 있는 빅 엔디언). `contracts/db/README.md`의 "권고 잠금의 키"에 SQL과 예가 있다.
- 커밋의 성패를 모를 때: 신청을 다시 읽어 그 상태로 답하고, 읽지 못하거나 아직 앞의 상태로 보이면 500 `internal_error`다(승인 창구가 `execution_unknown`으로 전한다). 503 `ledger_unavailable`은 "이 요청으로 바뀐 것이 없다"일 때만 준다. 커밋에 DB가 거절로 답한 것(SQLSTATE 23, 40)만 반영되지 않은 것으로 친다.
- 거절에서도 `decided_by`가 신청한 사람이면 403 `self_approval`이다(DB의 제약이 같은 것을 거절한다). `writer.openapi.yaml`의 거절에 403을 더했다.
- 패키지의 계약에 기준 지표의 조항이 없으면 뜨지 않는다(`context.invalid`). 잔액을 보지 않고 실행하는 길을 두지 않는다.
- 없는 경로와 메서드는 `contracts/common.md`의 `not_found`, `method_not_allowed`다. `writer.openapi.yaml`의 코드 목록에 더했다.

**owns를 넓힌 까닭**

조정자가 PR 102(T-092)의 검토가 남긴 계약의 글 고침을 이 PR에서 하라고 했다. `contracts/approvals/`(답 읽는 표의 409/403 칸, `contract_package`의 `maxLength`, 명령의 종료 코드, `writer.openapi.yaml`의 503 보장)와 `contracts/common.md`(시간 제한 표의 읽기 3초 줄, 부르는 쪽 25초)다. 두 경로를 가진 작업(T-095, T-104)은 아직 시작하지 않았다. `contracts/db/README.md`의 작은 글 고침 셋(PR 100의 제안)도 함께 했다.

**검증**

- `make check`: `2159 passed, 2 skipped, 619 deselected`.
- 진짜 PostgreSQL 18.7에서 HTTP로(`tests/test_writer.py`, 57개): 같은 승인을 차례로, 셋을 동시에 보내도 전용 줄은 하나(AC-M3-08). 세 자리에서 죽였다 띄우면 실행이 정확히 한 번이고 `applied`가 원장과 맞다(AC-M3-09, 13). 같은 칸의 실행 둘과 여섯을 동시에 돌려 잔액이 0 아래로 가지 않는다(AC-M3-12). 거절과 사유, 반대 결정의 409(AC-M3-03). 결정과 실행의 커밋이 닿기 전에 끊긴 경우와 닿은 뒤 답만 잃은 경우(사이에 둔 프록시로 만든다). DB에 닿지 못하면 503이고 신청은 그대로다. 보내는 칸의 잠금을 5초 안에 얻지 못하면 200과 `approved`이고 재실행이 마친다.
- 권고 잠금을 뺀 사본에서는 같은 칸의 시험 일곱이 실패한다.
- `make check-integration` 전체의 결과는 PR에 적는다.

**가정한 것, 확인하지 못한 것**

- 프로세스가 하나라는 것은 구성(T-095)이 지킨다. 둘이 떠도 실행은 한 번이다(시험에서 두 프로세스가 같은 DB에 붙은 적이 있고 DB의 제약과 잠금이 지켰다). 다만 승인을 적은 직후 DB가 끊겨 신청을 다시 읽지 못하면 방금 적은 승인(`approved`, `applied: false`)으로 답하는데, 그 순간 다른 프로세스가 실행을 마쳤다면 답이 한 박자 늦다. 신청 줄은 맞다.
- Docker로 띄운 구성에서는 돌려 보지 않았다. T-095가 한다. 멈출 때 25초 넘게 기다려 주어야 한다(T-095의 "참고"에 적었다).
- 승인 창구(T-092)와 진짜로 붙인 시험은 없다. 승인 창구가 답을 받아들이는 검사(`aiagenthub_approvals.ledger.TransferRequest`)로 답을 검사하는 시험이 하나 있다. 붙이는 것은 종단 시험(T-097~099)이다.

**새로 생긴 일**

- `docs/backlog/inbox/T-093-approvals-desk-followups.md`: PR 102의 남은 제안(승인 창구의 시험과 작은 보강, 조회에서 남의 부서 신청을 404로 가릴지, m3.md 6절의 Cf/Cs).
- T-095, T-099, T-104의 "참고"에 한 줄씩 적었다.
