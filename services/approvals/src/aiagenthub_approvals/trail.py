"""처리 기록. 신청 한 건의 기록 넷을 다섯 단계로 잇는다.

약속은 contracts/approvals/README.md의 "처리 기록의 조회"다. 읽기만 하고, 읽지 못한 단계만
not_found로 둔다. 파일은 승인과 거절이 쓰지 않는 스레드에서 읽는다.
"""

import asyncio
import logging
import os
import stat
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .evidence import (
    Attempt,
    Decision,
    Result,
    ToolCall,
    read_approval,
    read_decision,
    read_tool_call,
)
from .ledger import Stored, TransferRequest

logger = logging.getLogger("aiagenthub_approvals.trail")

TOOL = "request_budget_transfer"
READ_SECONDS = 5.0  # 기록 셋을 합쳐. 스레드의 차례를 기다리는 시간도 든다
MAX_READS = 2  # 한꺼번에 읽는 파일의 수. 요청이 몇이든 같다
MAX_FILE_BYTES = 64 * 1024 * 1024  # 파일의 끝에서 이만큼만 본다
MAX_LINE_BYTES = 1024 * 1024
MAX_ATTEMPTS = 200
NOT_FOUND = {"state": "not_found"}


@dataclass(frozen=True)
class Sources:
    """읽을 기록 파일. None이면 구성에서 주지 않은 것이다."""

    audit: Path | None
    decisions: Path | None
    approvals: Path


@dataclass(frozen=True)
class _Unread:
    """기록을 끝까지 읽지 못했다. 그때까지 읽은 것은 쓰지 않는다."""

    error_type: str


def lines_with(path: Path, needle: bytes, deadline: float) -> Iterator[bytes]:
    """needle이 글자로 든 줄을 적힌 순서대로. 시한을 넘기면 TimeoutError, 못 열면 OSError다."""
    # O_NONBLOCK이 없으면 그 자리에 놓인 FIFO를 여는 데서 스레드가 멈춘다.
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb", buffering=1024 * 1024) as file:
        found = os.fstat(file.fileno())
        if not stat.S_ISREG(found.st_mode):
            raise OSError("보통 파일이 아니다")
        # 여는 때의 끝까지만 읽는다. 읽는 동안 늘어나는 파일을 따라가지 않는다.
        left = min(found.st_size, MAX_FILE_BYTES)
        whole = True  # 지금 읽는 것이 줄의 처음부터인가
        if found.st_size > MAX_FILE_BYTES:
            # 잘린 첫 줄은 버린다. 한 바이트 앞부터 읽어, 줄의 경계에서 잘렸으면 빈 줄만 버린다.
            left += 1
            whole = False
        file.seek(found.st_size - left)
        while left > 0:
            if time.monotonic() >= deadline:
                raise TimeoutError
            line = file.readline(min(left, MAX_LINE_BYTES + 1))
            if not line:  # 그사이 파일이 짧아졌다
                return
            left -= len(line)
            ended = line.endswith(b"\n")
            if ended and whole and needle in line:
                yield line
            whole = ended


def _only[T: (Decision, ToolCall)](
    path: Path,
    request: TransferRequest,
    read: Callable[[bytes], T | None],
    deadline: float,
) -> T | int:
    """신원이 신청 줄과 다 맞는 줄. 정확히 하나가 아니면 그 수(0이나 2)다. 고르지 않는다."""
    wanted = (
        request.call_id,
        TOOL,
        request.requested_by,
        request.agent,
        request.session_id,
        request.run_id,
    )
    only: T | None = None
    for line in lines_with(path, request.call_id.encode(), deadline):
        entry = read(line)
        if entry is None or wanted != (
            entry.call_id,
            entry.tool,
            entry.user,
            entry.agent,
            entry.session_id,
            entry.run_id,
        ):
            continue
        if only is not None:
            return 2
        only = entry
    return 0 if only is None else only


def _judgement(path: Path, request: TransferRequest, deadline: float) -> Decision | int:
    return _only(path, request, read_decision, deadline)


def _tool_call(path: Path, request: TransferRequest, deadline: float) -> ToolCall | int:
    return _only(path, request, read_tool_call, deadline)


def _attempts(path: Path, request: TransferRequest, deadline: float) -> list[dict[str, Any]]:
    """이 신청의 시도와 그 결과. 시각의 순서이고, 넘치면 받아들인 결정과 최근 것을 남긴다."""
    kept: dict[str, tuple[Attempt, Result | None]] = {}
    for line in lines_with(path, request.request_id.encode(), deadline):
        entry = read_approval(line)
        if entry is None or entry.request_id != request.request_id:
            continue
        if isinstance(entry, Attempt):
            kept.setdefault(entry.decision_id, (entry, None))
            if len(kept) > MAX_ATTEMPTS:
                del kept[next(key for key in kept if key != request.decision_id)]
        elif entry.decision_id in kept:
            # 결과는 언제나 시도의 뒤에 쓰인다.
            kept[entry.decision_id] = (kept[entry.decision_id][0], entry)
    ordered = sorted(kept.values(), key=lambda pair: datetime.fromisoformat(pair[0].time))
    return [_shown(attempt, result, request.decision_id) for attempt, result in ordered]


def _shown(attempt: Attempt, result: Result | None, accepted: str | None) -> dict[str, Any]:
    ended: str | None = None
    if result is not None:
        ended = "conflict" if result.conflict else result.status
    return {
        "at": attempt.time,
        "user": attempt.user,
        "action": attempt.action,
        "policy_outcome": attempt.policy.outcome,
        "policy_reason": attempt.policy.reason,
        "accepted": attempt.decision_id == accepted,
        "result": ended,
    }


def _read[T](
    read: Callable[[Path, TransferRequest, float], T],
    path: Path,
    request: TransferRequest,
    deadline: float,
) -> T | _Unread:
    """스레드에서 돈다. 무엇이 나든 그 단계만 읽지 못한 것이다."""
    try:
        return read(path, request, deadline)
    except Exception as error:
        return _Unread(type(error).__name__)


class Trails:
    def __init__(self, sources: Sources) -> None:
        self._sources = sources
        self._threads = ThreadPoolExecutor(MAX_READS, thread_name_prefix="trail")

    async def of(self, stored: Stored) -> dict[str, Any]:
        """볼 수 있는 사람인지 본 뒤에만 부른다."""
        request = stored.fields
        deadline = time.monotonic() + READ_SECONDS
        judged, called, attempts = await asyncio.gather(
            self._start("decisions", _judgement, self._sources.decisions, request, deadline),
            self._start("audit", _tool_call, self._sources.audit, request, deadline),
            self._start("approvals", _attempts, self._sources.approvals, request, deadline),
        )
        for source, found in (("decisions", judged), ("audit", called)):
            if found == 2:
                extra = {"request_id": request.request_id, "source": source}
                logger.warning("trail.ambiguous", extra=extra)
        return {
            "request": stored.shown,
            "judgement": _show_judgement(judged) if isinstance(judged, Decision) else NOT_FOUND,
            "tool_call": _show_tool_call(called) if isinstance(called, ToolCall) else NOT_FOUND,
            "decision": _show_decision(request, attempts),
            "execution": _show_execution(request),
        }

    async def _start[T](
        self,
        source: str,
        read: Callable[[Path, TransferRequest, float], T],
        path: Path | None,
        request: TransferRequest,
        deadline: float,
    ) -> T | None:
        """읽은 것. 읽지 못했으면 None이다."""
        if path is None:
            return None
        loop = asyncio.get_running_loop()
        reading = loop.run_in_executor(self._threads, _read, read, path, request, deadline)
        # 스레드는 스스로 멈춘다. 답하지 않는 디스크나 밀린 차례 때문에 더 기다리지도 않는다.
        done, _ = await asyncio.wait({reading}, timeout=deadline - time.monotonic())
        if not done:
            reading.cancel()  # 아직 시작하지 않은 것은 돌지 않는다
        found = reading.result() if done else _Unread(TimeoutError.__name__)
        if isinstance(found, _Unread):
            extra = {"source": source, "error_type": found.error_type}
            logger.warning("trail.unreadable", extra=extra)
            return None
        return found


def _show_judgement(decision: Decision) -> dict[str, Any]:
    if decision.policy is None:  # 통제 선언이 없던 때(M2)의 줄이다
        return NOT_FOUND
    return {
        "state": "found",
        "at": decision.time,
        "outcome": decision.outcome,
        "policy": {
            "outcome": decision.policy.outcome,
            "reason": decision.policy.reason,
            "data_version": decision.policy.data_version,
        },
        "clauses": [
            {"ref": clause.ref, "result": clause.result, "observed": clause.observed}
            for clause in decision.clauses
        ],
        "contract_package": decision.package,
        "contract_version": decision.version,
    }


def _show_tool_call(call: ToolCall) -> dict[str, Any]:
    allowed, outcome = call.read()
    return {"state": "found", "at": call.time, "allowed": allowed, "outcome": outcome}


def _show_decision(
    request: TransferRequest, attempts: list[dict[str, Any]] | None
) -> dict[str, Any]:
    state = "not_found"
    if attempts is not None:
        if request.status == "pending":
            state = "not_yet"
        elif any(attempt["accepted"] for attempt in attempts):
            state = "found"
    return {"state": state, "attempts": attempts or []}


def _show_execution(request: TransferRequest) -> dict[str, Any]:
    if request.status in ("executed", "failed"):
        return {"state": request.status, "at": request.finished_at}
    states = {"approved": "waiting", "pending": "not_yet", "rejected": "never"}
    return {"state": states[request.status], "at": None}
