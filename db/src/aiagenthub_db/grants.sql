-- 접속 역할의 권한. 약속은 contracts/db/README.md의 표에 있다.
-- 돌릴 때마다 모두 거둔 뒤 다시 준다. 손으로 더 준 권한이 남지 않게 하려는 것이다.
-- 다른 역할의 소속은 prepare.py가 거둔다.
-- app에 표를 더하면 여기의 UPDATE도 본다. 번호 열은 serial이 아니라 identity로 만든다.
-- serial은 시퀀스 권한이 따로 필요해 INSERT가 거부된다.

REVOKE ALL ON SCHEMA app, checkpoint, ledger FROM PUBLIC, runtime, ledger_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA app, ledger FROM PUBLIC, runtime, ledger_reader;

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
