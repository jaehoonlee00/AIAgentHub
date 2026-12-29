-- 진입 API의 논리 모델. PostgreSQL 18.
-- db/의 마이그레이션은 이 결과와 같은 표, 열, 제약을 만들어야 한다.
-- 하네스의 체크포인트 테이블은 LangGraph가 checkpoint 스키마에 스스로 만든다. 여기서 다루지 않는다.

CREATE SCHEMA app;

CREATE TABLE app.sessions (
    session_id uuid PRIMARY KEY,
    agent_id   text NOT NULL,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 실행 하나. 메시지로 시작했거나, 앞선 실행을 재개한 것이다.
CREATE TABLE app.runs (
    run_id         uuid PRIMARY KEY,
    session_id     uuid NOT NULL REFERENCES app.sessions,
    -- 재개면 메시지로 시작한 원래 실행. 여러 번 재개해도 처음 것을 가리킨다.
    resumes_run_id uuid,
    message        text NOT NULL,           -- 재개면 원래 질문을 그대로 옮긴다
    subject        text NOT NULL,           -- 질문을 보낸 사용자. 재개면 원래 값을 옮긴다
    requested_by   text NOT NULL,           -- 이 실행을 요청한 사용자
    status         text NOT NULL DEFAULT 'running'
                   CHECK (status IN ('running', 'completed', 'failed', 'interrupted')),
    error_code     text,
    trace_id       text CHECK (trace_id ~ '^[0-9a-f]{32}$'),
    started_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at    timestamptz,
    CHECK ((status = 'failed') = (error_code IS NOT NULL)),
    CHECK ((status = 'running') = (finished_at IS NULL)),
    CHECK (resumes_run_id IS NOT NULL OR subject = requested_by),
    UNIQUE (session_id, run_id),
    FOREIGN KEY (session_id, resumes_run_id) REFERENCES app.runs (session_id, run_id)
);

CREATE INDEX runs_by_session ON app.runs (session_id, started_at);

-- 세션 하나에 도는 실행은 하나다. 겹치면 이 제약이 막고 API는 409 run_in_progress를 낸다.
CREATE UNIQUE INDEX one_running_run_per_session ON app.runs (session_id) WHERE status = 'running';

-- 이벤트. 형식은 contracts/harness/event.schema.json. 고치거나 지우지 않는다.
CREATE TABLE app.events (
    session_id uuid NOT NULL REFERENCES app.sessions,
    seq        integer NOT NULL CHECK (seq >= 1),
    run_id     uuid NOT NULL,
    type       text NOT NULL,
    at         timestamptz NOT NULL DEFAULT clock_timestamp(),
    data       jsonb NOT NULL,
    PRIMARY KEY (session_id, seq),
    FOREIGN KEY (session_id, run_id) REFERENCES app.runs (session_id, run_id)
);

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
