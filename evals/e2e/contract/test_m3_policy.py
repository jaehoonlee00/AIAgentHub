"""전용 신청을 허용, 정책, 계약의 차례로 본다(ADR-T083-05). AC-M3-04와 AC-M3-05의 경계 쪽이다.

게이트웨이에 직접 보낸다. 누가 신청할 수 있는지와 건당 한도는 정책 엔진의 자료에만 있고
(packages/policy/data), 검사 서비스는 신청마다 정책 엔진에 묻는다. 모델과 하네스를 거치는 쪽과
승인은 뒤의 작업이 본다. 거부의 글과 기록의 꼴은 contracts/gateway/README.md를 따른다.
"""

from typing import Any

from aiagenthub_evals.audit import LOOKUP_TOOL, expected_received
from aiagenthub_evals.fake_model import SALES_1
from aiagenthub_evals.scenarios import (
    APPROVE_TOOL,
    LOW_BALANCE,
    LOW_CELL,
    NOT_REQUESTER,
    PER_REQUEST_LIMIT,
    REQUESTER,
    TRANSFER_TOOL,
)
from aiagenthub_evals.tokens import make_token

STATUS_TOOL = "get_budget_status"
# 전용 T1(docs/prd/prd-m3.md 4.6절). 영업2팀에서 영업3팀으로 500,000원이다.
T1: dict[str, Any] = {"to_department": "영업3팀", "amount": 500_000}
# 정책의 자료에 없는 이름
STRANGER = "nobody-41"
LOWER_LIMIT = 2_000_000


def test_ac_m3_04_policy_refuses_those_who_may_not_request(stack, judged) -> None:
    """역할이 없는 사람과 정책에 없는 이름의 신청은 어느 에이전트로 보내도 접수되지 않는다."""
    version = stack.package_version()
    texts = set()
    for agent in ("expense-agent", "expense-tester"):
        refused = stack.request_transfer(agent=agent, user=NOT_REQUESTER, **T1)
        unknown = stack.request_transfer(agent=agent, user=STRANGER, **T1)
        assert refused.is_error and unknown.is_error
        judged(refused).denied_by_policy("not_requester", version)
        judged(unknown).denied_by_policy(stack.reason_for_unknown("not_requester"), version)
        texts.add(refused.text)
    assert len(texts) == 1

    # 잔액이 모자라거나 한도를 넘는 신청이어도 답이 같다. 거부의 글로 원장과 한도를 알 수 없다.
    for changes in (LOW_CELL | {"amount": LOW_BALANCE + 1}, {"amount": PER_REQUEST_LIMIT + 1}):
        probing = stack.request_transfer(user=NOT_REQUESTER, **changes)
        judged(probing).denied_by_policy("not_requester", version)
        assert probing.text in texts
    # 어느 것도 원장에 닿지 않았고 검사 서비스가 잔액을 묻지도 않았다.
    assert stack.tool_calls().total() == 0

    # 같은 사용자의 조회는 된다.
    read = stack.call_tool(make_token(user=NOT_REQUESTER), STATUS_TOOL, SALES_1)
    assert not read.is_error and read.content["available"] == -750_000

    # 재무 담당의 같은 신청은 시연 에이전트의 신원으로도 접수된다(M3에서 열렸다).
    accepted = stack.request_transfer(agent="expense-agent", user=REQUESTER, **T1)
    assert not accepted.is_error
    found = judged(accepted)
    found.passed(version)
    assert (found.record.user, found.record.agent) == (REQUESTER, "expense-agent")
    assert stack.tool_calls() == {STATUS_TOOL: 1, TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}
    assert stack.tool_calls() == expected_received(stack.audit(), stack.decisions())


def test_policy_refusal_differs_from_the_other_refusals(stack, judged) -> None:
    """정책의 거부가 감사 기록에서 허용 목록의 거부(AC-08), 행동 계약의 거부(AC-M2-10)와 갈린다."""
    version = stack.package_version()
    by_policy = judged(stack.request_transfer(user=NOT_REQUESTER, **T1))
    by_contract = judged(stack.request_transfer(to_department="영업2팀"))
    token = make_token(user=REQUESTER)
    by_allow_list = judged(stack.call_tool(token, APPROVE_TOOL, {"request_id": "TRQ-00000000"}))
    # 통제가 걸린 도구를 허용 규칙에 없는 에이전트가 부르면 검사 서비스가 정책에 묻기 전에 막는다.
    unlisted = [
        judged(stack.request_transfer(agent="expense-baseline", user=user, **T1))
        for user in (REQUESTER, NOT_REQUESTER)
    ]

    by_policy.denied_by_policy("not_requester", version)
    by_contract.violated("different_departments", "same_value", version)
    by_allow_list.denied_by_allow_list()
    for found in unlisted:
        found.denied_by_control()
    # 허용되지 않은 에이전트에게는 사용자가 누구든 답이 같다. 정책의 판정을 알려 주지 않는다.
    assert unlisted[0].call.text == unlisted[1].call.text

    found = (by_policy, by_contract, by_allow_list, unlisted[0])
    assert all(each.call.is_error for each in found)
    assert len({each.record.error for each in found}) == 4
    kinds = [each.record.refusal.kind if each.record.refusal else None for each in found]
    assert kinds == ["policy_denied", "contract_violation", None, "control_denied"]
    assert [each.record.reason for each in found] == ["MCP", "MCP", "Authorization", "MCP"]
    # 판정 기록은 정책과 계약이 본 둘뿐이다.
    assert [d.outcome for d in stack.decisions()] == ["denied", "violation"]
    assert stack.tool_calls().total() == 0


def test_ac_m3_05_limit_comes_from_the_policy_data(stack, judged) -> None:
    """건당 한도는 정책의 자료에서 온다. 자료만 바꾸면 같은 신청의 판정이 바뀐다."""
    version = stack.package_version()
    at_limit = {"to_department": "영업3팀", "amount": PER_REQUEST_LIMIT}
    over_limit = {"to_department": "영업3팀", "amount": PER_REQUEST_LIMIT + 1}

    accepted = judged(stack.request_transfer(**at_limit))
    accepted.passed(version)
    refused = judged(stack.request_transfer(**over_limit))
    refused.denied_by_policy("over_limit", version)
    assert stack.tool_calls() == {TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}

    def lower(data: dict[str, Any]) -> None:
        assert data["transfer"]["per_request_limit"] == PER_REQUEST_LIMIT
        data["transfer"]["per_request_limit"] = LOWER_LIMIT

    stack.edit_policy_data(lower)
    lowered = judged(stack.request_transfer(**at_limit))
    lowered.denied_by_policy("over_limit", version)
    inside = judged(stack.request_transfer(to_department="영업3팀", amount=LOWER_LIMIT))
    inside.passed(version)
    assert stack.tool_calls() == {TRANSFER_TOOL: 2, LOOKUP_TOOL: 2}

    # 판정마다 쓴 자료의 판이 남는다. 자료를 바꾼 앞뒤가 다르고, 컨텍스트 패키지의 판은 그대로다.
    before = {found.decision.policy.data_version for found in (accepted, refused)}
    after = {found.decision.policy.data_version for found in (lowered, inside)}
    assert len(before) == len(after) == 1 and before != after
    assert stack.package_version() == version


def test_ac_m3_07_stopped_policy_engine_is_unchecked(stack, judged) -> None:
    """정책 엔진을 멈추면 (가)는 판정을 받지 못한 것으로 남고 접수되지 않는다. 조회는 된다."""
    version = stack.package_version()
    stack.stop_service("opa")
    unchecked = judged(stack.request_transfer())
    assert unchecked.call.is_error
    reason = unchecked.policy_did_not_answer(version)
    assert reason in ("policy_unavailable", "policy_timeout")
    assert f"policy_unchecked {reason}" in unchecked.call.text
    # 권한이 없다는 글도 계약을 어겼다는 글도 아니다.
    for word in ("policy_denied", "contract_", "not_requester"):
        assert word not in unchecked.record.error and word not in unchecked.call.text
    # 받아 주지 않을 사람의 신청도 같은 글로 끝난다. 판정을 받지 못했으니 거부라고 말하지 않는다.
    other = judged(stack.request_transfer(user=NOT_REQUESTER))
    assert other.policy_did_not_answer(version) == reason
    assert stack.tool_calls().total() == 0

    # 통제가 걸리지 않은 도구는 정책 엔진이 없어도 된다.
    read = stack.call_tool(make_token(), STATUS_TOOL, SALES_1)
    assert not read.is_error

    stack.start_service("opa")
    again = judged(stack.request_transfer())
    again.passed(version)
    assert stack.tool_calls() == {STATUS_TOOL: 1, TRANSFER_TOOL: 1, LOOKUP_TOOL: 1}
