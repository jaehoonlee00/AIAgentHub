"""원장과 승인 창구의 자리. EvalStack의 desk, reset_ledger, transfer_requests를 대신한다."""

from typing import Any

import httpx
from aiagenthub_evals.approvals import DeskAnswer


class FakeLedger:
    """신청을 담아 두고, 승인하면 실행됨으로, 거절하면 거절됨으로 바꾼다."""

    def __init__(self, *kept: dict[str, Any]) -> None:
        # 되돌려도 다시 있는 신청. 세션을 가리지 않는 시험에 쓴다.
        self.kept = kept
        self.rows: list[dict[str, Any]] = []
        self.resets = 0
        self.decided: list[tuple[str, str, str | None]] = []
        self.refuse: DeskAnswer | httpx.HTTPError | None = None
        self.reset_ledger()
        self.resets = 0

    @property
    def desk(self) -> Any:
        return self

    def reset_ledger(self) -> None:
        self.resets += 1
        self.rows = []
        for given in self.kept:
            self.add(given)

    def add(self, given: dict[str, Any], session_id: str = "session") -> None:
        self.rows.append(
            {
                "request_id": f"TRQ-0000000{len(self.rows)}",
                "session_id": session_id,
                "status": "pending",
                "applied": False,
                "requested_by": "fin-kim",
                "decided_by": None,
                **given,
            }
        )

    def transfer_requests(self, session_id: str) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows if row["session_id"] == session_id]

    def approve(self, user: str, request_id: str) -> DeskAnswer:
        return self._decide(user, request_id, None)

    def reject(self, user: str, request_id: str, reason: str) -> DeskAnswer:
        return self._decide(user, request_id, reason)

    def _decide(self, user: str, request_id: str, reason: str | None) -> DeskAnswer:
        if isinstance(self.refuse, httpx.HTTPError):
            raise self.refuse
        if self.refuse:
            return self.refuse
        self.decided.append((user, request_id, reason))
        [row] = [row for row in self.rows if row["request_id"] == request_id]
        row |= {"status": "rejected" if reason else "executed", "decided_by": user}
        row["applied"] = reason is None
        return DeskAnswer(200, dict(row))
