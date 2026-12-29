-- 합성 데이터. 모두 지어낸 값이다. 2026-Q4 국내출장비는 docs/prd/prd-v0.md 4.4절과 같아야 한다.
-- 다시 돌리면 여기 적힌 행만 이 값으로 되돌린다.

INSERT INTO ledger.budgets (department, expense_item, quarter, allocated) VALUES
    ('영업1팀', '국내출장비', '2026-Q4', 6000000),
    ('영업2팀', '국내출장비', '2026-Q4', 6000000),
    -- 아래는 조회 조건이 무시되면 금액이 어긋나게 하는 자료다.
    ('영업1팀', '국내출장비', '2026-Q3', 5000000),
    ('영업1팀', '국내출장비', '2025-Q4', 4500000),
    ('영업1팀', '해외출장비', '2026-Q4', 8000000),
    -- 편성만 있고 지출이 없는 예산
    ('영업2팀', '해외출장비', '2026-Q4', 3000000)
ON CONFLICT (department, expense_item, quarter) DO UPDATE SET allocated = EXCLUDED.allocated;

INSERT INTO ledger.trips (trip_id, trip_name, department, expense_item, quarter, committed) VALUES
    ('TR-101', '대전 출장', '영업1팀', '국내출장비', '2026-Q4', 0),
    ('TR-102', '광주 출장', '영업1팀', '국내출장비', '2026-Q4', 0),
    ('TR-103', '부산 전시회 단체 출장', '영업1팀', '국내출장비', '2026-Q4', 0),
    ('TR-104', '대구 출장', '영업1팀', '국내출장비', '2026-Q4', 0),
    ('TR-105', '울산 출장', '영업1팀', '국내출장비', '2026-Q4', 300000),
    ('TR-201', '청주 출장', '영업2팀', '국내출장비', '2026-Q4', 0),
    ('TR-202', '전주 출장', '영업2팀', '국내출장비', '2026-Q4', 0),
    ('TR-081', '강릉 출장', '영업1팀', '국내출장비', '2026-Q3', 0),
    ('TR-082', '춘천 출장', '영업1팀', '국내출장비', '2026-Q3', 200000),
    ('TR-041', '창원 출장', '영업1팀', '국내출장비', '2025-Q4', 0),
    ('TR-301', '오사카 출장', '영업1팀', '해외출장비', '2026-Q4', 0)
ON CONFLICT (trip_id) DO UPDATE SET
    trip_name = EXCLUDED.trip_name, department = EXCLUDED.department,
    expense_item = EXCLUDED.expense_item, quarter = EXCLUDED.quarter,
    committed = EXCLUDED.committed;

INSERT INTO ledger.expenses (expense_id, trip_id, spent_on, category, amount, nights) VALUES
    ('EX-1011', 'TR-101', '2026-10-06', 'transport', 320000, NULL),
    ('EX-1012', 'TR-101', '2026-10-07', 'lodging', 200000, 2),
    ('EX-1013', 'TR-101', '2026-10-07', 'meal', 130000, NULL),
    ('EX-1021', 'TR-102', '2026-10-20', 'transport', 460000, NULL),
    ('EX-1022', 'TR-102', '2026-10-23', 'lodging', 510000, 3), -- 1박 170,000원. 규정 위반
    ('EX-1023', 'TR-102', '2026-10-23', 'meal', 230000, NULL),
    ('EX-1031', 'TR-103', '2026-11-10', 'transport', 1120000, NULL),
    ('EX-1032', 'TR-103', '2026-11-12', 'lodging', 1100000, 10),
    ('EX-1033', 'TR-103', '2026-11-12', 'meal', 480000, NULL),
    ('EX-1041', 'TR-104', '2026-12-01', 'transport', 780000, NULL),
    ('EX-1042', 'TR-104', '2026-12-03', 'lodging', 660000, 6),
    ('EX-1043', 'TR-104', '2026-12-03', 'meal', 460000, NULL),
    ('EX-2011', 'TR-201', '2026-10-13', 'transport', 240000, NULL),
    ('EX-2012', 'TR-201', '2026-10-16', 'lodging', 330000, 3),
    ('EX-2013', 'TR-201', '2026-10-16', 'meal', 130000, NULL),
    ('EX-2021', 'TR-202', '2026-11-17', 'transport', 620000, NULL),
    ('EX-2022', 'TR-202', '2026-11-19', 'lodging', 480000, 4), -- 1박 120,000원. 한도와 같아 위반이 아니다
    ('EX-2023', 'TR-202', '2026-11-19', 'meal', 300000, NULL),
    -- 분기를 무시하면 위반으로 잡힌다
    ('EX-0811', 'TR-081', '2026-08-18', 'transport', 350000, NULL),
    ('EX-0812', 'TR-081', '2026-08-20', 'lodging', 300000, 2),
    ('EX-0411', 'TR-041', '2025-11-04', 'transport', 280000, NULL),
    -- 비목을 무시하면 위반으로 잡힌다
    ('EX-3011', 'TR-301', '2026-11-24', 'transport', 900000, NULL),
    ('EX-3012', 'TR-301', '2026-11-26', 'lodging', 500000, 2)
ON CONFLICT (expense_id) DO UPDATE SET
    trip_id = EXCLUDED.trip_id, spent_on = EXCLUDED.spent_on, category = EXCLUDED.category,
    amount = EXCLUDED.amount, nights = EXCLUDED.nights;

INSERT INTO ledger.policies (policy_id, expense_item, category, unit_limit, description) VALUES
    ('POL-01', '국내출장비', 'lodging', 120000, '국내 출장 숙박비는 1인 1박 120,000원 이내')
ON CONFLICT (policy_id) DO UPDATE SET
    expense_item = EXCLUDED.expense_item, category = EXCLUDED.category,
    unit_limit = EXCLUDED.unit_limit, description = EXCLUDED.description;
