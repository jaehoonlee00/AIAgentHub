-- 접속 역할의 권한. 약속은 contracts/db/README.md의 표에 있다.
-- 돌릴 때마다 모두 거둔 뒤 다시 준다. 손으로 더 준 권한이 남지 않게 하려는 것이다.
-- 다른 역할의 소속은 prepare.py가 거둔다.
-- app에 표를 더하면 여기의 UPDATE도 본다. 번호 열은 serial이 아니라 identity로 만든다.
-- serial은 시퀀스 권한이 따로 필요해 INSERT가 거부된다.

REVOKE ALL ON SCHEMA app, checkpoint, ledger
    FROM PUBLIC, runtime, ledger_reader, ledger_intake, ledger_writer;
-- 표의 권한을 거두면 열마다 준 권한도 함께 거둬진다.
REVOKE ALL ON ALL TABLES IN SCHEMA app, ledger
    FROM PUBLIC, runtime, ledger_reader, ledger_intake, ledger_writer;

GRANT USAGE ON SCHEMA app TO runtime;
-- app.context_packages도 여기서 읽기와 추가만 받는다. 남긴 판은 고치거나 지우지 못한다.
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA app TO runtime;
-- 실행의 상태만 고친다. 신원과 질문, app.events는 한 번 쓰면 고치지 못한다.
-- 지우는 기능은 없어서 DELETE는 어디에도 주지 않는다.
GRANT UPDATE (status, error_code, trace_id, finished_at) ON app.runs TO runtime;

-- 이 스키마의 표는 runtime이 만들고 소유한다.
GRANT USAGE, CREATE ON SCHEMA checkpoint TO runtime;

GRANT USAGE ON SCHEMA ledger TO ledger_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ledger TO ledger_reader;

-- 전용(M3). 접수는 원장 MCP 서버의 접수 도구가, 결정과 실행은 실행 서비스 하나가 한다.
-- 접수의 열만 넣는다. requested_at과 status는 기본값이 정하고, 결정의 열은 비어 있다.
GRANT USAGE ON SCHEMA ledger TO ledger_intake;
GRANT SELECT ON ledger.transfer_requests TO ledger_intake;
GRANT INSERT (request_id, session_id, step_id, run_id, call_id, requested_by, agent,
              from_department, to_department, expense_item, quarter, amount,
              available_at_intake, contract_package, contract_version)
    ON ledger.transfer_requests TO ledger_intake;

-- 결정의 열만 고친다. 전용의 줄은 넣기만 한다. 편성, 출장, 집행, 규정은 읽기만 한다.
GRANT USAGE ON SCHEMA ledger TO ledger_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA ledger TO ledger_writer;
GRANT UPDATE (status, decided_by, decided_at, decision_id, rejection_reason, failure_reason,
              finished_at)
    ON ledger.transfer_requests TO ledger_writer;
GRANT INSERT ON ledger.transfers TO ledger_writer;
