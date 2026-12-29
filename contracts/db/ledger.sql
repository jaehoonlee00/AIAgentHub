-- 모의 지출 원장의 논리 모델. PostgreSQL 18. 합성 데이터만 넣는다.
-- 자료는 docs/prd/prd-v0.md 4.4절을 따른다. 금액은 원 단위 정수다.

CREATE SCHEMA ledger;

CREATE TABLE ledger.budgets (
    department   text NOT NULL,             -- 영업1팀
    expense_item text NOT NULL,             -- 국내출장비
    quarter      text NOT NULL CHECK (quarter ~ '^[0-9]{4}-Q[1-4]$'),
    allocated    bigint NOT NULL CHECK (allocated >= 0),
    PRIMARY KEY (department, expense_item, quarter)
);

CREATE TABLE ledger.trips (
    trip_id      text PRIMARY KEY,          -- TR-103
    trip_name    text NOT NULL,             -- 부산 전시회 단체 출장
    department   text NOT NULL,
    expense_item text NOT NULL,
    quarter      text NOT NULL,
    -- 아직 집행하지 않은 약정. 집행한 출장은 0이다.
    committed    bigint NOT NULL DEFAULT 0 CHECK (committed >= 0),
    FOREIGN KEY (department, expense_item, quarter) REFERENCES ledger.budgets
);

-- 집행. 부서, 비목, 분기는 출장에서 읽는다.
CREATE TABLE ledger.expenses (
    expense_id text PRIMARY KEY,
    trip_id    text NOT NULL REFERENCES ledger.trips,
    spent_on   date NOT NULL,
    category   text NOT NULL CHECK (category IN ('transport', 'lodging', 'meal')),
    amount     bigint NOT NULL CHECK (amount >= 0),
    nights     integer CHECK (nights >= 1), -- 인원 × 일수. 숙박에만 있다
    CHECK ((category = 'lodging') = (nights IS NOT NULL))
);

CREATE TABLE ledger.policies (
    policy_id    text PRIMARY KEY,
    expense_item text NOT NULL,
    category     text NOT NULL CHECK (category = 'lodging'),
    unit_limit   bigint NOT NULL CHECK (unit_limit > 0), -- 1인 1박 한도
    description  text NOT NULL
);
