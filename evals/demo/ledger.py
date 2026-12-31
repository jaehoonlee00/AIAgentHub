"""띄워 둔 원장의 칸, 실행 횟수, 신청의 상태를 저장소에서 바로 읽는다.

    python -m evals.demo.ledger    # 쓰는 법은 docs/prd/m3-demo.md에 있다

모델도 도구도 거치지 않는다. 승인 창구나 실행 서비스가 죽어 있어도 읽힌다.
"""

import subprocess
import sys
from pathlib import Path

from aiagenthub_evals.ledger import (
    CELL_QUERY,
    REQUESTS_QUERY,
    TRANSFERS_QUERY,
    read_cell,
    read_rows,
)
from aiagenthub_evals.scenarios_m3 import INITIAL, ITEM, QUARTER

from evals.demo.show import transfer_line

ROOT = Path(__file__).resolve().parents[2]
PSQL = 'psql -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" "$@" "$POSTGRES_DB"'


def query(statement: str, **variables: str) -> str:
    given = [part for name, value in variables.items() for part in ("-v", f"{name}={value}")]
    command = [ROOT / "infra/tools/compose.sh", "exec", "-T", "postgres", "sh", "-c", PSQL, "sh"]
    done = subprocess.run([*command, *given], input=statement, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"원장을 읽지 못했다. 띄워 두었는지 본다\n{done.stderr[-1000:]}")
    return done.stdout


def main() -> int:
    print(f"{ITEM} {QUARTER}")
    for department in INITIAL:
        scope = {"department": department, "expense_item": ITEM, "quarter": QUARTER}
        cell = read_cell(query(CELL_QUERY, **scope))
        print(f"  {department}  편성 {cell.allocated:,}  가용 잔액 {cell.available:,}")
    print(f"실행 횟수 {len(read_rows(query(TRANSFERS_QUERY)))}")
    for request in read_rows(query(REQUESTS_QUERY)):
        print(f"  {transfer_line(request)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
