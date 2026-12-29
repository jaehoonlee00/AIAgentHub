# 원장의 DB를 멈추면 거부의 사유가 설계와 다르다

- 제안한 작업: T-047
- 필요한 역할: qa-engineer (T-049), architect (문서)
- 고칠 경로: docs/backlog/T-049-e2e-action-contract.md, docs/architecture/m2.md

## 무엇이 왜 필요한가

T-049의 산출물과 `docs/architecture/m2.md` 4절, 7절은 PostgreSQL을 멈춘 뒤의 전용 신청이 `contract_unchecked lookup_failed`로 남는다고 적는다. 전체를 띄워 보니 `contract_unchecked lookup_timeout`이 남았다.

원장 MCP 서버는 연결을 얻으려고 5초를 기다리고(`expense_ledger/ledger.py`의 연결 풀 `timeout=5`) 검사 서비스는 조회를 4초에 그만둔다(`contracts/common.md`의 "시간 제한"). 그래서 원장이 오류로 답하기 전에 검사 서비스가 먼저 끝낸다.

PRD의 기준(AC-M2-10)에는 어긋나지 않는다. 도구는 실행되지 않고 사유는 계약 위반과 구별된다. 둘 가운데 하나를 정한다.

- 문서와 T-049의 기대값을 `lookup_timeout`으로 고친다. 코드를 고치지 않는다.
- `lookup_failed`가 남아야 하면 원장이 연결을 기다리는 시간을 4초보다 짧게 한다(`backend-dev`).

## 이것이 없으면

T-049가 `lookup_failed`를 기대값으로 쓰면 그 시험이 실패한다. T-047의 시험은 "검사하지 못함"과 두 기록의 사유가 같은지만 보고, 어느 사유인지는 정하지 않았다.
