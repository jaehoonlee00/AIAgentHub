"""전용 신청의 결과를 부르는 말. 통제가 빠진 것을 거부로 부르지 않는지 본다."""

from types import SimpleNamespace
from typing import Any

import pytest
from aiagenthub_evals.audit import Refusal

from evals.demo.transfer import NOT_ALLOWED, PASSED, SHORT, verdict

BELOW = SimpleNamespace(id="contract.budget_transfer.sufficient_balance", reason="below")


UNLISTED = Refusal("control_denied", "not_allowed")
NAMELESS = Refusal("control_denied", "identity")


def record(allowed: bool, reason: str | None = None, refusal: Refusal | None = None) -> Any:
    return SimpleNamespace(allowed=allowed, reason=reason, refusal=refusal)


def decision(*clauses: Any) -> Any:
    return SimpleNamespace(version="a" * 64, clauses=list(clauses))


def test_known_results() -> None:
    assert verdict(record(True), [decision(BELOW)])[0] == PASSED
    assert verdict(record(False, "MCP"), [decision(BELOW)])[0] == SHORT
    assert verdict(record(False, "MCP", UNLISTED), [])[0] == NOT_ALLOWED


@pytest.mark.parametrize(
    "found",
    [
        record(True),
        record(False, "MCP"),
        record(False, "MCP", NAMELESS),
        # 검사 서비스가 먼저 거부해야 하는데 allow까지 갔다. 검사가 빠진 것이다
        record(False, "Authorization"),
    ],
)
def test_missing_decision_is_not_called_a_denial(found: Any) -> None:
    assert verdict(found, [])[0].startswith("판정 기록이 없다")
