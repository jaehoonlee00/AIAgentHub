-- contracts/db/app.sql의 끝에 더할 표. PostgreSQL 18.
-- 하네스가 시작할 때 읽은 컨텍스트 패키지를 판마다 한 줄 남긴다. 트레이스에 남은 판으로 그때의 내용을 되찾는 자리다.
-- 고치거나 지우지 않는다. runtime 역할에는 app의 다른 표처럼 읽기와 추가만 준다.

CREATE TABLE app.context_packages (
    version     text PRIMARY KEY CHECK (version ~ '^[0-9a-f]{64}$'),
    package_id  text NOT NULL CHECK (package_id ~ '^[a-z0-9][a-z0-9-]{0,39}$'),
    -- 패키지의 표준 꼴(contracts/context/README.md의 "판"). 이 글을 UTF-8로 바꾼 것의 SHA-256이 version이다.
    content     text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX context_packages_by_package ON app.context_packages (package_id, recorded_at);
