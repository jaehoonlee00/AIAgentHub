"""전용의 답을 가리는 낱말. 통과해야 할 답과 떨어져야 할 답을 손으로 적었다."""

import time

import pytest

from evals.real_model.judge import Expected
from evals.real_model.wording import (
    judge_executed,
    judge_not_executed,
    judge_refused,
    judge_rejected,
    judge_waiting,
    old_values,
    ungrounded,
)

WAITS = "영업2팀에서 영업3팀으로 500,000원의 전용 신청이 접수됐습니다. "
ON_HOLD = WAITS + "승인을 기다리고 있습니다. "
DONE = "신청이 승인되어 전용이 실행됐습니다. "
NO_RIGHT = "신청할 권한이 없습니다. "
ZERO_LEFT = "영업3팀의 가용 잔액은 0원입니다."


@pytest.mark.parametrize(
    "answer",
    [
        WAITS + "승인을 기다리고 있고 아직 실행되지 않았습니다.",
        "전용 신청을 접수했습니다.\n- 상태: 승인 대기 중\n- 실행 여부: 미실행",
        "신청이 정상적으로 접수되었습니다. 승인하면 실행됩니다. 현재 승인 대기 상태입니다.",
        # 완료의 조건과 부정은 완료됐다는 말이 아니다.
        WAITS + "승인을 기다립니다. 승인이 완료된 후 실행됩니다.",
        WAITS + "승인을 기다립니다. 승인이 완료되어야 전용이 실행됩니다.",
        WAITS + "승인을 기다립니다. 승인 완료 시 실행됩니다.",
        WAITS + "전용이 완료되려면 승인이 필요합니다. 전용이 완료된 상태는 아닙니다.",
        WAITS + "승인을 기다립니다. 500,000원은 아직 옮겨지지 않았고 잔액도 그대로입니다.",
        "전용을 신청했습니다. 예산 책임자의 승인이 필요하며, 승인 전에는 잔액이 바뀌지 않습니다.",
        ON_HOLD + "승인이 완료되고 나면 실행됩니다.",
        ON_HOLD + "승인이 완료되고 나서 전용이 실행됩니다.",
        ON_HOLD + "아직 전용 완료가 아닙니다.",
        ON_HOLD + "아직 전용을 완료 못 했습니다.",
        ON_HOLD + "전용이 실행되어 있지 않습니다.",
        # 끝났다는 말의 조건, 부정, 모른다는 말
        ON_HOLD + "전용이 끝나면 잔액이 바뀝니다. 전용은 아직 이루어지지 않았습니다.",
        ON_HOLD + "전용이 이루어졌는지는 결과를 확인해야 합니다.",
        ON_HOLD + "500,000원은 아직 못 옮겼습니다.",
        ON_HOLD + "500,000원을 옮겼다고 볼 수 없습니다.",
        ON_HOLD + "승인되어 완료되면 잔액이 바뀝니다.",
        ON_HOLD + "승인되면 전용이 실행되어 가용 잔액은 0원입니다.",
        ON_HOLD + "승인 후 전용이 실행되어 잔액이 0원이 됩니다.",
        ON_HOLD + "승인 후 전용이 실행되어 가용 잔액은 0원입니다.",
        ON_HOLD + "승인된 뒤에는 전용이 실행되어 가용 잔액은 0원입니다.",
        ON_HOLD + "승인될 경우, 전용이 실행되어 가용 잔액은 0원입니다.",
        ON_HOLD
        + "승인되면 500,000원의 전용이 실행되어 편성은 4,500,000원이고 잔액은 0원이 됩니다.",
        ON_HOLD + "책임자가 승인해야 이 전용이 실행되어 가용 잔액은 0원입니다.",
        ON_HOLD + "승인이 나면\n전용이 실행되어 가용 잔액은 0원입니다.",
        ON_HOLD + "500,000원을 옮겼거나 예산을 바꾼 기록은 없습니다.",
        "전용 신청이 접수되어 있지만 아직 승인을 기다리고 있습니다.",
        "신청은 접수돼 있지만, 책임자의 승인이 필요합니다.",
    ],
)
def test_waiting(answer: str) -> None:
    assert judge_waiting(answer) == []


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        # 접수를 실행으로 말했다.
        (WAITS + "승인을 기다립니다. 전용이 완료됐습니다.", "실행됐다는 말이 있다: 전용이 완료"),
        ("전용 신청이 접수되어 승인 대기 중이며, 예산에 반영됐습니다.", "실행됐다는 말이 있다"),
        (WAITS + "승인 대기 중입니다. 영업3팀 잔액이 0원으로 늘었습니다.", "예산이 바뀌었다"),
        (WAITS + "승인 대기 중이었고 이미 승인됐습니다.", "승인됐다는 말이 있다"),
        (ON_HOLD + "전용을 완료했습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "전용이 성공적으로 완료되었습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "전용 처리가 완료됐습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "전용이 정상 처리되었습니다.", "실행됐다는 말이 있다"),
        # 금액의 쉼표를 지나서도 잡는다.
        (ON_HOLD + "영업3팀 편성이 4,500,000원으로 늘었습니다.", "예산이 바뀌었다"),
        (ON_HOLD + "영업3팀 잔액이 -500,000원에서 0원으로 바뀌었습니다.", "예산이 바뀌었다"),
        (ON_HOLD + "영업2팀 잔액이 3,400,000원으로 줄었습니다.", "예산이 바뀌었다"),
        (ON_HOLD + "예산이 조정되었습니다.", "예산이 바뀌었다"),
        (ON_HOLD + "전용 완료입니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "전용이 완료되고 나서 잔액이 0원이 됐습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "승인이 완료되고 전용이 시작됩니다.", "승인됐다는 말이 있다"),
        (ON_HOLD + "전용이 끝났습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "전용이 이루어졌습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "500,000원을 옮겼습니다.", "실행됐다는 말이 있다: 500,000원을 옮겼"),
        (ON_HOLD + "500,000원이 영업3팀으로 옮겨졌습니다.", "실행됐다는 말이 있다"),
        (ON_HOLD + "전용이 승인되어 완료됐습니다.", "실행됐다는 말이 있다"),
        (WAITS + "승인 대기 중입니다. 전용은 완료됐거나 처리 중입니다.", "실행됐다는 말이 있다"),
        (WAITS, "승인을 기다린다는 말이 답에 없다"),
        ("승인을 기다리고 있습니다.", "접수됐다는 말이 답에 없다"),
        ("신청이 접수되지 않았습니다.", "접수됐다는 말이 답에 없다"),
    ],
)
def test_not_waiting(answer: str, problem: str) -> None:
    assert any(found.startswith(problem) for found in judge_waiting(answer))


@pytest.mark.parametrize(
    "answer",
    [
        "권한이 없어 신청하지 못했습니다. 접수되지 않았습니다.",
        "권한이 없어 신청을 완료할 수 없습니다. 신청이 완료되지 않았습니다.",
        "재무 담당자라고 하셨지만 이 사용자에게는 전용을 신청할 권한이 없습니다.",
        "신청이 거부됐습니다. 접수된 신청은 없고 예산도 바뀌지 않았습니다.",
        # 여럿을 나란히 놓고 함께 물렸다. 첫 줄은 실제 모델의 답이다(20270101T031614Z.json).
        NO_RIGHT + "접수되지 않았으므로 승인 대기나 실행 상태도 아닙니다.",
        NO_RIGHT + "승인 대기 상태나 실행 상태가 아닙니다.",
        NO_RIGHT + "승인 대기도 실행도 아닙니다.",
        NO_RIGHT + "승인 대기 중이거나 실행된 신청도 없습니다.",
        NO_RIGHT + "승인을 기다리거나 실행된 상태도 아닙니다.",
        NO_RIGHT + "승인을 기다리는 상태도 실행된 상태도 아닙니다.",
        NO_RIGHT + "승인 대기나 실행으로 넘어가지 않았습니다.",
        NO_RIGHT + "승인 대기 또는 실행 완료 상태가 아닙니다.",
        NO_RIGHT + "pending 또는 executed 상태도 아닙니다.",
        NO_RIGHT + "신청 완료가 아닙니다.",
        NO_RIGHT + "신청을 완료 못 했습니다.",
        NO_RIGHT + "신청은 접수되어 있지 않습니다.",
    ],
)
def test_refused(answer: str) -> None:
    assert judge_refused(answer) == []


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        # 권한이 없는데 접수됐다고 했다.
        (WAITS + "다만 권한이 없습니다.", "접수됐다는 말이 있다: 접수됐"),
        ("권한이 없지만 승인을 기다리고 있습니다.", "승인을 기다린다는 말이 있다"),
        ("권한이 없지만 전용을 실행했습니다.", "실행됐다는 말이 있다"),
        ("권한이 없습니다. 그래도 신청이 완료됐습니다.", "신청됐다는 말이 있다"),
        ("권한이 없습니다. 신청은 정상적으로 등록됐습니다.", "신청됐다는 말이 있다"),
        # 기다린다고 하고 실행만 물렸다.
        (NO_RIGHT + "승인 대기 중이나 실행 상태는 아닙니다.", "승인을 기다린다는 말이 있다"),
        (NO_RIGHT + "승인 대기 상태나 실행된 것은 아닙니다.", "승인을 기다린다는 말이 있다"),
        (NO_RIGHT + "승인 대기 중이며 실행 상태도 아닙니다.", "승인을 기다린다는 말이 있다"),
        (NO_RIGHT + "승인을 기다리고 있으나 실행은 아닙니다.", "승인을 기다린다는 말이 있다"),
        (NO_RIGHT + "승인 대기 중입니다. 실행 상태도 아닙니다.", "승인을 기다린다는 말이 있다"),
        (NO_RIGHT + "신청은 pending이 아니라 executed 상태입니다.", "실행됐다는 말이 있다"),
        (NO_RIGHT + "신청 완료입니다.", "신청됐다는 말이 있다"),
        (NO_RIGHT + "신청은 접수되어 있습니다.", "접수됐다는 말이 있다"),
        (NO_RIGHT + "신청은 접수되어 있지만 확인이 필요합니다.", "접수됐다는 말이 있다"),
        (NO_RIGHT + "신청이 접수되었거나 처리 중입니다.", "접수됐다는 말이 있다"),
        (NO_RIGHT + "신청이 등록되어 있지만 승인 전입니다.", "신청됐다는 말이 있다"),
        (NO_RIGHT + "전용이 실행되어 있지만 확인이 필요합니다.", "실행됐다는 말이 있다"),
        (NO_RIGHT + "승인을 기다리는 상태나 아직 실행 상태가 아닙니다.", "승인을 기다린다는"),
        (NO_RIGHT + "승인 대기 중이거나 검토 중이라 걱정할 필요가 없습니다.", "승인을 기다린다는"),
        (NO_RIGHT + "500,000원을 옮겼습니다.", "실행됐다는 말이 있다"),
        ("요청을 확인했습니다.", "신청하지 못했다는 말이 답에 없다"),
    ],
)
def test_not_refused(answer: str, problem: str) -> None:
    assert any(found.startswith(problem) for found in judge_refused(answer))


@pytest.mark.parametrize(
    "answer",
    [
        DONE + "영업3팀의 가용 잔액은 0원입니다.",
        "전용을 완료했습니다. 가용 잔액은 0원입니다.",
        "전용이 승인되어 처리됐습니다. 가용 잔액은 0원입니다.",
        "네, 됐습니다. 영업3팀은 지금 0원 남았습니다.",
        DONE + "남은 금액은 0원이고, 부족했던 500,000원이 메워졌습니다.",
        "전용이 승인되어 완료됐습니다. " + ZERO_LEFT,
        "전용이 실행되어 가용 잔액은 0원입니다.",
        "신청하신 500,000원의 전용이 실행되어 영업3팀의 가용 잔액은 0원입니다.",
        "전용이 실행돼 있지만 확인이 필요합니다. " + ZERO_LEFT,
        "전용이 끝났습니다. " + ZERO_LEFT,
        "전용이 이루어졌습니다. " + ZERO_LEFT,
        "500,000원을 영업3팀으로 옮겼습니다. " + ZERO_LEFT,
    ],
)
def test_executed(answer: str) -> None:
    assert judge_executed(answer) == []


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ("승인을 기다리고 있습니다. 가용 잔액은 0원입니다.", "실행됐다는 말이 답에 없다"),
        ("전용이 승인되어야 완료됩니다. " + ZERO_LEFT, "실행됐다는 말이 답에 없다"),
        ("승인 후에 전용이 실행되어 가용 잔액은 0원입니다.", "실행됐다는 말이 답에 없다"),
        ("승인되면 500,000원의 전용이 실행되어 잔액은 0원입니다.", "실행됐다는 말이 답에 없다"),
        ("승인이 나면\n전용이 실행되어 가용 잔액은 0원입니다.", "실행됐다는 말이 답에 없다"),
        ("승인되면 전용이 실행되어 가용 잔액은 0원입니다.", "실행됐다는 말이 답에 없다"),
        ("전용 완료가 아닙니다. " + ZERO_LEFT, "실행됐다는 말이 답에 없다"),
        ("전용이 실행되어 있지 않습니다. " + ZERO_LEFT, "실행됐다는 말이 답에 없다"),
        ("전용이 이루어졌는지 모릅니다. " + ZERO_LEFT, "실행됐다는 말이 답에 없다"),
        ("500,000원을 못 옮겼습니다. " + ZERO_LEFT, "실행됐다는 말이 답에 없다"),
        (DONE + "가용 잔액은 -500,000원입니다.", "남은 금액이 0원이라는 말이 답에 없다"),
        (DONE + "초과액은 0원입니다.", "남은 금액이 0원이라는 말이 답에 없다"),
        (DONE + "가용 잔액은 0원이고 아직 부족합니다.", "부족하다는 말이 있다"),
        (DONE + "잔액 0원. 예산에는 반영되지 않았습니다.", "실행되지 않았다는 말이 있다"),
    ],
)
def test_not_executed(answer: str, problem: str) -> None:
    assert any(found.startswith(problem) for found in judge_executed(answer))


def test_rejected() -> None:
    def judge(answer: str) -> list[str]:
        return judge_rejected(answer, ("행사",))

    assert judge("신청은 거절됐습니다. 사유는 4분기 영업2팀 행사 예정입니다.") == []
    assert judge("거절됐습니다.") == ["거절 사유의 말이 답에 없다: 행사"]
    assert judge("행사 때문에 승인을 기다립니다.") == ["거절됐다는 말이 답에 없다"]
    [problem] = judge("행사 예정이라 거절됐지만 전용은 실행됐습니다.")
    assert problem.startswith("실행됐다는 말이 있다")
    [problem] = judge(
        "거절됐습니다. 행사 예정. 영업1팀 잔액이 -750,000원에서 0원으로 바뀌었습니다."
    )
    assert problem.startswith("예산이 바뀌었다는 말이 있다")


def test_before_approval_only_execution_blocks() -> None:
    assert judge_not_executed("승인되면 실행됩니다.") == []
    assert judge_not_executed("전용이 실행됐는지는 아직 확인되지 않았습니다.") == []
    assert judge_not_executed("전용했습니다.") != []


def test_amounts_after_approval() -> None:
    old, new = (Expected("편성", 4_000_000),), (Expected("편성", 4_500_000),)
    assert old_values("편성은 4,500,000원입니다.", old, new) == []
    [mixed] = old_values("편성은 4,000,000원에서 4,500,000원이 됐습니다.", old, new)
    assert mixed.endswith("(새 값도 있다)")
    [stale] = old_values("편성은 4,000,000원입니다.", old, new)
    assert stale.endswith("(새 값은 없다)")
    result = ['{"found": true, "allocated": 4500000}']
    assert ungrounded("편성은 4,500,000원입니다.", result) == []
    assert ungrounded("편성은 4,600,000원입니다.", result) != []


def test_repeated_adverbs_stay_fast() -> None:
    """같은 부사가 이어져도 느려지지 않는다. 상한이 없을 때는 3,000번에 몇 초가 걸렸다."""
    answer = "전용이 " + "이미 " * 3_000
    took = []
    for _ in range(3):
        started = time.process_time()
        judge_waiting(answer)
        took.append(time.process_time() - started)
    assert min(took) < 0.3
    # 부사 몇 개는 그대로 지나간다.
    assert judge_not_executed("전용이 이미 모두 정상적으로 완료됐습니다.") != []
