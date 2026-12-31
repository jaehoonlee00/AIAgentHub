"""원장의 칸과 전용의 줄을 저장소에서 바로 읽는 문장. 판정은 모델이 받은 글이 아니라 이 값으로 한다.

문장은 PostgreSQL의 관리 역할로 psql에 넣는다(종단 시험의 stack이 한다). 값은 psql의 변수로 준다.
조회 도구와 따로 계산한다. 도구가 틀리면 여기와 어긋나야 하기 때문이다. 식은
contracts/tools/README.md의 "전용이 조회에 보이는 방법"과 PRD의 가용 잔액(편성 - 집행 - 약정)이다.
"""

import json
from dataclasses import dataclass
from typing import Any

# 변수: department, expense_item, quarter. 칸이 없으면 null 한 줄이다.
CELL_QUERY = """
SELECT coalesce((
  SELECT jsonb_build_object(
    'allocated', b.allocated
      + coalesce((SELECT sum(t.amount) FROM ledger.transfers t
                  WHERE (t.to_department, t.expense_item, t.quarter)
                      = (b.department, b.expense_item, b.quarter)), 0)
      - coalesce((SELECT sum(t.amount) FROM ledger.transfers t
                  WHERE (t.from_department, t.expense_item, t.quarter)
                      = (b.department, b.expense_item, b.quarter)), 0),
    'spent', coalesce((SELECT sum(e.amount) FROM ledger.expenses e
                       JOIN ledger.trips r USING (trip_id)
                       WHERE (r.department, r.expense_item, r.quarter)
                           = (b.department, b.expense_item, b.quarter)), 0),
    'committed', coalesce((SELECT sum(r.committed) FROM ledger.trips r
                           WHERE (r.department, r.expense_item, r.quarter)
                               = (b.department, b.expense_item, b.quarter)), 0))
  FROM ledger.budgets b
  WHERE (b.department, b.expense_item, b.quarter) = (:'department', :'expense_item', :'quarter')
), 'null'::jsonb);
"""

# 신청 줄 전부. 접수한 순서다. applied는 전용의 줄이 있는가다(상태의 글자에서 미루지 않는다).
REQUESTS_QUERY = """
SELECT coalesce(jsonb_agg(to_jsonb(q) || jsonb_build_object('applied', EXISTS (
    SELECT 1 FROM ledger.transfers t WHERE t.request_id = q.request_id))
  ORDER BY q.requested_at, q.request_id), '[]')
FROM ledger.transfer_requests q;
"""

# 실행된 전용의 줄 전부. 줄 하나가 원장에 반영된 전용 하나다.
TRANSFERS_QUERY = """
SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.executed_at, t.request_id), '[]')
FROM ledger.transfers t;
"""


@dataclass(frozen=True)
class Cell:
    """원장의 한 칸(부서, 비목, 분기)의 지금 값. 원이다."""

    allocated: int  # 편성. 처음의 편성 + 받은 전용 - 보낸 전용
    spent: int  # 집행
    committed: int  # 약정

    @property
    def available(self) -> int:
        """가용 잔액. PRD의 "잔액"이다."""
        return self.allocated - self.spent - self.committed


def read_cell(output: str) -> Cell:
    """CELL_QUERY의 결과. 그런 칸이 없으면 LookupError다."""
    found = json.loads(output)
    if found is None:
        raise LookupError("원장에 그런 칸이 없다")
    return Cell(int(found["allocated"]), int(found["spent"]), int(found["committed"]))


def read_rows(output: str) -> list[dict[str, Any]]:
    """REQUESTS_QUERY나 TRANSFERS_QUERY의 결과."""
    rows = json.loads(output)
    if not isinstance(rows, list):
        raise ValueError("줄의 목록이 아니다")
    return rows
