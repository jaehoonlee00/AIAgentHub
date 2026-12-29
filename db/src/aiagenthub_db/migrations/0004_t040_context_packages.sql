-- 약속은 contracts/db/app.sql에 있다. 권한은 grants.sql이 app의 모든 표에 주는 읽기와 추가다.

CREATE TABLE app.context_packages (
    version     text PRIMARY KEY CHECK (version ~ '^[0-9a-f]{64}$'),
    package_id  text NOT NULL CHECK (package_id ~ '^[a-z0-9][a-z0-9-]{0,39}$'),
    -- 패키지의 표준 꼴(contracts/context/README.md의 "판"). 이 글을 UTF-8로 바꾼 것의 SHA-256이 version이다.
    content     text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX context_packages_by_package ON app.context_packages (package_id, recorded_at);
