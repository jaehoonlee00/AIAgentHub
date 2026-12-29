-- 접속 역할의 권한. 약속은 contracts/db/README.md의 표에 있다.
-- 돌릴 때마다 모두 거둔 뒤 다시 준다. 손으로 더 준 권한이 남지 않게 하려는 것이다.

REVOKE ALL ON SCHEMA app, checkpoint, ledger FROM PUBLIC, runtime, ledger_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA app, ledger FROM PUBLIC, runtime, ledger_reader;

GRANT USAGE ON SCHEMA app TO runtime;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA app TO runtime;
-- app.events는 고치지 않으므로 뺀다. 지우는 기능은 없어서 DELETE는 어디에도 주지 않는다.
GRANT UPDATE ON app.sessions, app.runs TO runtime;

-- 이 스키마의 표는 runtime이 만들고 소유한다.
GRANT USAGE, CREATE ON SCHEMA checkpoint TO runtime;

GRANT USAGE ON SCHEMA ledger TO ledger_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ledger TO ledger_reader;
