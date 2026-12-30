-- 모의 지출 원장의 논리 모델. PostgreSQL 18. 합성 데이터만 넣는다.
-- 자료는 docs/prd/prd-v0.md 4.4절을 따른다. 금액은 원 단위 정수다.
-- M3에서 전용의 표 둘과 그 규칙을 더했다(ADR-T083-03). 설명은 contracts/db/README.md의 "전용"에 있다.

CREATE SCHEMA ledger;

CREATE TABLE ledger.budgets (
    department   text NOT NULL,             -- 영업1팀
    expense_item text NOT NULL,             -- 국내출장비
    quarter      text NOT NULL CHECK (quarter ~ '^[0-9]{4}-Q[1-4]$'),
    -- 처음의 편성. 전용이 실행돼도 이 값은 바뀌지 않는다.
    -- 지금의 편성은 이 값 + 받은 전용 - 보낸 전용이다(ledger.transfers).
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

-- 전용 신청. 줄 하나가 신청 하나다. 신청의 상태는 이 줄에서만 읽는다.
-- 접수의 열은 ledger_intake가 넣고 그 뒤로 바뀌지 않는다. 결정의 열은 ledger_writer만 바꾼다.
CREATE TABLE ledger.transfer_requests (
    request_id          text PRIMARY KEY CHECK (request_id ~ '^TRQ-[0-9A-HJKMNP-TV-Z]{8}$'),

    -- 접수. 신원의 넷은 도구 토큰에서, 두 id는 헤더에서 온다. 모델이 채운 값이 아니다.
    session_id          uuid NOT NULL,
    step_id             uuid NOT NULL,      -- 접수 키. 하네스가 도구 단계마다 정한다(X-Tool-Step-Id)
    run_id              uuid NOT NULL,
    call_id             uuid NOT NULL,      -- 감사 기록, 판정 기록, 스팬과 잇는 값
    requested_by        text NOT NULL CHECK (requested_by ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    agent               text NOT NULL CHECK (agent ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    from_department     text NOT NULL,
    to_department       text NOT NULL,
    expense_item        text NOT NULL,
    quarter             text NOT NULL,
    amount              bigint NOT NULL CHECK (amount >= 1),
    -- 접수할 때 보내는 칸에서 읽은 계약의 기준 지표(지금의 패키지에서는 가용 잔액)와 그때의 패키지.
    available_at_intake bigint NOT NULL,
    contract_package    text NOT NULL,
    contract_version    text NOT NULL CHECK (contract_version ~ '^[0-9a-f]{64}$'),
    requested_at        timestamptz NOT NULL DEFAULT now(),

    -- 결정과 실행
    status              text NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected', 'executed', 'failed')),
    decided_by          text CHECK (decided_by ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    decided_at          timestamptz,
    decision_id         uuid,               -- 승인 창구의 기록과 잇는 값
    rejection_reason    text CHECK (char_length(rejection_reason) BETWEEN 1 AND 200
                                    AND rejection_reason !~ '[\u0001-\u001f\u007f-\u009f\u2028\u2029]'),
    failure_reason      text CHECK (failure_reason IN ('insufficient_balance')),
    finished_at         timestamptz,        -- 실행했거나 실행에 실패한 때

    -- 같은 세션의 같은 단계는 신청 하나다(재개와 다시 보내기).
    UNIQUE (session_id, step_id),
    -- ledger.transfers가 신청과 같은 값을 갖게 하려고 둔다.
    UNIQUE (request_id, from_department, to_department, expense_item, quarter, amount),
    -- 두 칸은 있는 칸이고, 비목과 분기가 같고, 부서가 다르다.
    FOREIGN KEY (from_department, expense_item, quarter) REFERENCES ledger.budgets,
    FOREIGN KEY (to_department, expense_item, quarter) REFERENCES ledger.budgets,
    CHECK (from_department <> to_department),
    -- 자기가 낸 신청은 결정하지 못한다. 정책이 먼저 막고, 이것은 마지막 막이다.
    CHECK (decided_by <> requested_by),
    -- 상태와 열이 어긋나지 않는다.
    CHECK ((status = 'pending') = (decided_by IS NULL)),
    CHECK ((decided_by IS NULL) = (decided_at IS NULL)),
    CHECK ((decided_by IS NULL) = (decision_id IS NULL)),
    CHECK ((status = 'rejected') = (rejection_reason IS NOT NULL)),
    CHECK ((status = 'failed') = (failure_reason IS NOT NULL)),
    CHECK ((status IN ('executed', 'failed')) = (finished_at IS NOT NULL))
);

CREATE INDEX transfer_requests_by_sender ON ledger.transfer_requests (from_department, status, requested_at);
CREATE INDEX transfer_requests_by_session ON ledger.transfer_requests (session_id, requested_at);

-- 실행된 전용. 줄 하나가 원장에 반영된 전용 하나다. 넣기만 한다.
-- "원장에 반영됐는가"는 이 표에 그 신청의 줄이 있는가다. request_id가 기본 키라 신청 하나는 한 번만 반영된다.
CREATE TABLE ledger.transfers (
    request_id       text PRIMARY KEY,
    from_department  text NOT NULL,
    to_department    text NOT NULL,
    expense_item     text NOT NULL,
    quarter          text NOT NULL,
    amount           bigint NOT NULL CHECK (amount >= 1),
    -- 실행하기 직전에 보내는 칸에서 다시 계산한 계약의 기준 지표와 그때의 패키지.
    available_before bigint NOT NULL,
    contract_version text NOT NULL CHECK (contract_version ~ '^[0-9a-f]{64}$'),
    executed_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (available_before >= amount),
    FOREIGN KEY (request_id, from_department, to_department, expense_item, quarter, amount)
        REFERENCES ledger.transfer_requests (request_id, from_department, to_department, expense_item, quarter, amount)
);

CREATE INDEX transfers_out ON ledger.transfers (from_department, expense_item, quarter);
CREATE INDEX transfers_in ON ledger.transfers (to_department, expense_item, quarter);

-- 상태는 정해진 길로만 간다. 끝난 신청과 접수의 열은 어느 역할로도 바뀌지 않는다.
--   pending -> approved | rejected,  approved -> executed | failed
-- executed가 되려면 같은 트랜잭션에서 ledger.transfers에 줄이 들어가 있어야 한다.
-- 전용의 줄이 있는 신청은 failed가 되지 못한다.
CREATE FUNCTION ledger.guard_transfer_request() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (NEW.request_id, NEW.session_id, NEW.step_id, NEW.run_id, NEW.call_id, NEW.requested_by, NEW.agent,
        NEW.from_department, NEW.to_department, NEW.expense_item, NEW.quarter, NEW.amount,
        NEW.available_at_intake, NEW.contract_package, NEW.contract_version, NEW.requested_at)
       IS DISTINCT FROM
       (OLD.request_id, OLD.session_id, OLD.step_id, OLD.run_id, OLD.call_id, OLD.requested_by, OLD.agent,
        OLD.from_department, OLD.to_department, OLD.expense_item, OLD.quarter, OLD.amount,
        OLD.available_at_intake, OLD.contract_package, OLD.contract_version, OLD.requested_at) THEN
        RAISE EXCEPTION 'transfer request intake columns are immutable' USING ERRCODE = 'check_violation';
    END IF;
    IF NOT ((OLD.status = 'pending' AND NEW.status IN ('approved', 'rejected'))
         OR (OLD.status = 'approved' AND NEW.status IN ('executed', 'failed'))) THEN
        RAISE EXCEPTION 'transfer request status cannot change this way' USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.status = 'approved' AND (NEW.decided_by, NEW.decided_at, NEW.decision_id)
       IS DISTINCT FROM (OLD.decided_by, OLD.decided_at, OLD.decision_id) THEN
        RAISE EXCEPTION 'transfer request decision is immutable' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'executed' AND NOT EXISTS (SELECT 1 FROM ledger.transfers t WHERE t.request_id = NEW.request_id) THEN
        RAISE EXCEPTION 'executed transfer request needs its transfer row' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'failed' AND EXISTS (SELECT 1 FROM ledger.transfers t WHERE t.request_id = NEW.request_id) THEN
        RAISE EXCEPTION 'transfer request with a transfer row cannot fail' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER transfer_request_guard BEFORE UPDATE ON ledger.transfer_requests
    FOR EACH ROW EXECUTE FUNCTION ledger.guard_transfer_request();

-- 전용의 줄은 승인된 신청에만 들어간다.
-- 신청 줄을 잠그고 읽는다. 다른 접속이 그 신청을 바꾸는 중이면 그것이 끝난 뒤의 상태를 보고,
-- 이 트랜잭션이 끝날 때까지 다른 접속은 그 신청을 바꾸지 못한다.
CREATE FUNCTION ledger.guard_transfer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM ledger.transfer_requests r
        WHERE r.request_id = NEW.request_id AND r.status = 'approved' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'transfer needs an approved request' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER transfer_guard BEFORE INSERT ON ledger.transfers
    FOR EACH ROW EXECUTE FUNCTION ledger.guard_transfer();

-- 전용의 줄이 있으면 그 신청은 executed다. 커밋할 때 본다.
-- 줄을 넣은 트랜잭션이 신청을 executed로 바꾸지 않고 끝내려 하면 커밋이 거절되어 줄도 남지 않는다.
CREATE FUNCTION ledger.check_transfer_executed() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM ledger.transfer_requests r
                   WHERE r.request_id = NEW.request_id AND r.status = 'executed') THEN
        RAISE EXCEPTION 'transfer row needs an executed request' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER transfer_is_executed AFTER INSERT ON ledger.transfers
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION ledger.check_transfer_executed();
