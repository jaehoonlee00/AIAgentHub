---
id: T-086
title: 전용 신청과 전용의 표, 접속 역할 둘, 원장을 되돌리는 명령, 편성을 읽는 문장
role: db-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-085]
owns: [db/, contracts/db/, contracts/pending/db/, contracts/pending/context/, contracts/pending/README.md, contracts/context/bindings.json, libs/context/src/aiagenthub_context/bindings.json, services/mcp-servers/expense-ledger/src/, services/mcp-servers/expense-ledger/tests/, infra/compose.yaml, infra/compose.e2e.yaml, infra/compose.cloud.yaml, infra/tools/make_secrets.py, infra/tests/test_compose.py, infra/tests/test_make_secrets.py, infra/tests/test_cloud.py, infra/README.md, .env.example, contracts/common.md, scripts/tests/test_env_example.py]
---

## 목표

`ledger`에 신청과 전용의 표 둘, 방아쇠, 접속 역할 `ledger_intake`와 `ledger_writer`를 넣고, 원장 MCP 서버가 편성을 읽을 때 실행된 전용을 더하고 빼게 한다. `docs/architecture/m3.md` 9절의 차례 1이고 `contracts/pending/README.md`의 옮기는 순서 1번이다. 전용이 한 건도 없으면 값이 M2와 같아서, 이 PR 뒤에도 M1과 M2의 기준은 그대로 통과한다.

## 산출물

- `contracts/pending/db/ledger.sql`과 `contracts/pending/context/bindings.json`을 제자리로 옮기고 `pending`에서 지운다. `contracts/pending/README.md`의 표를 남은 둘에 맞춘다.
- `db/`의 마이그레이션, 두 역할과 그 권한(`contracts/db/README.md`의 "전용"), 원장을 처음으로 되돌리는 명령(신청과 전용을 지운다. `docs/prd/prd-m3.md` 4.6절).
- `libs/context/`의 `bindings.json` 사본, 원장 MCP 서버가 `budget_allocated`를 읽는 문장(`contracts/tools/README.md`의 "전용이 조회에 보이는 방법").
- 구성: `migrate`에 `LEDGER_INTAKE_DB_PASSWORD`, `LEDGER_WRITER_DB_PASSWORD`를 준다. `make_secrets.py`가 두 비밀번호를 만든다. 다섯 역할의 비밀번호가 서로 다르다. 구성에 넣는 변수는 이 둘뿐이다.
- **M3의 변수를 구성에 처음 넣는 작업이 이것이다.** `contracts/common.md`의 M3 변수 표의 머리를 `| 변수 | 쓰는 곳 |`으로 고치고, `infra/tests/test_compose.py`의 표 수를 2에서 3으로 고친다(`contracts/common.md`의 "M3에서 더하는 것"). 그 시험은 서비스가 받은 변수가 머리가 그런 표에 있기를 요구하므로, 고치지 않으면 `make check-integration`이 실패한다. `scripts/tests/test_env_example.py`와 `.env.example`이 M3의 표 전체를 받게 맞춘다. 아직 없는 서비스의 줄은 `USERS`에 넣지 않는다. 새 서비스의 `USERS`는 그 서비스를 구성에 넣는 작업(T-094, T-095)이 더한다.
- 검토에서 넘어온 것(`docs/backlog/inbox/`에 있던 T-083의 제안).
  - `guard_transfer`가 신청 줄을 `FOR UPDATE`로 읽게 하고, "전용 줄이 있으면 `failed`가 될 수 없다"와 커밋 때 "전용 줄이 있으면 `executed`다"를 보는 미뤄진 제약 방아쇠를 더한다. `pending`의 내용을 바꾸는 것이므로 이유를 PR 설명에 적고 `architect` 검토에서 본다. 더하지 않기로 하면 `contracts/db/README.md`의 "DB가 막지 못하는 것"에 적는다.
  - 거절 사유의 제약은 DB의 인코딩이 UTF-8일 때만 맞다. `db/`의 시험이 인코딩을 본다.

## 완료 기준

- 진짜 PostgreSQL(`integration`)에서 `docs/architecture/m3.md` 10절의 "`contracts/pending/db/ledger.sql`과 세 역할의 권한" 줄에 적힌 거절과 허용이 역할마다 시험으로 있다. 보안 리뷰어가 두 접속으로 재현한 경우(전용 줄을 넣고 커밋하기 전에 다른 접속이 `failed`로 바꾸기)가 시험에 있다.
- PostgreSQL 18(구성의 판)에서 표의 정의가 계약과 같다. T-083은 16에서만 보았다.
- 전용이 없는 원장에서 M1의 도구와 M2의 조회가 내는 값이 이 변경 앞과 같다. 손으로 넣은 실행된 전용 한 건 뒤에 두 칸의 편성이 그만큼 늘고 준다(AC-M3-02의 값).
- 되돌리는 명령 뒤에 원장이 처음과 같다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`, `security-reviewer`, `code-reviewer` 검토를 받았다.
- `owns` 밖의 시험이 이 변경으로 깨지면 고치지 않고 조정자에게 알린다. 깨질 것으로 알려진 둘(준비 명령을 부르는 `services/api/tests/test_api.py`, `secrets.env`의 이름을 견주는 `evals/e2e/failure_boundary/test_ac16_secrets.py`)은 T-085가 미리 맞췄다. 하나 더 볼 곳이 있다. `services/harness/tests/test_context.py`는 `contracts/db/ledger.sql`의 표와 열 이름이 모델에게 가는 글에 없기를 본다. 표를 옮기면 이름이 늘어난다. 통과할 것으로 보았지만 돌려 본 것이 아니므로 이 시험을 이름으로 돌려 확인한다. `services/harness/`, `services/api/`, `evals/`는 함께 도는 T-088의 경로다.

## 참고

- 권하는 모델: Fable. 방아쇠와 권한이 "코드가 틀려도 남는 막"이다(`m3.md` 6절).
- 채우는 수용 기준: AC-M3-02(편성에 전용), AC-M3-06(자기 승인을 DB가 거절), AC-M3-08(전용 줄의 기본 키), AC-M3-22(전용 없는 원장에서 같은 값).
- 원장 MCP 서버에서는 편성을 읽는 문장과 그 시험만 고친다. 접수 도구와 토큰 검증은 T-091이다. `ledger_intake`와 `ledger_writer`의 접속 주소를 서비스에 주는 것도 T-091과 T-095가 한다.
- `make reset-ledger`는 T-095가 만든다. 여기서는 `db/`의 명령까지다.
- 패키지의 "편성" 뜻풀이는 고치지 않는다(미뤘다. T-084의 결과).

## 결과

(끝낼 때 채운다)
