"""쓰기 도구를 부를 때의 규칙과 고정 문구(contracts/harness/README.md의 "쓰기 도구를 부를 때").

모델에게 가는 글은 모두 여기의 고정 문구다. 사용자, 부서, 금액, 조항, 판을 넣지 않는다.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from mcp.types import Tool

STEP_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")

# "한 응답"이라고 적은 글로는 실제 모델이 이어 부르지 않았다. 사용자에게 보이는 답 하나로
# 읽은 것으로 보인다(T-123). 다시 부를 것은 방금 막힌 호출로 좁힌다. 앞에서 접수되거나 거부된
# 신청을 다시 내라는 말로 읽히면 하네스가 그 중복을 막지 않는다.
ONE_WRITE_PER_RESPONSE = (
    "신청 도구는 한 번에 한 건만 부를 수 있다. 방금 함께 부른 신청은 하나도 보내지 않았고 "
    "접수된 것이 없다. 거부된 것이 아니다. 답을 쓰지 말고, 방금 함께 부른 신청 가운데 "
    "사용자가 요청한 첫 건만 지금 다시 부른다. 그 결과를 받으면 이어서 다음 건을 부른다. "
    "그 앞에서 접수되거나 거부된 신청은 다시 부르지 않는다."
)
WRITE_AFTER_HUMAN_TEXT = (
    "신청의 상태를 읽은 뒤에는 같은 실행에서 새로 신청할 수 없다. 이 호출은 보내지 않았고 "
    "접수된 것이 없다. 사용자가 다시 요청하면 신청할 수 있다."
)
WRITE_UNKNOWN = (
    "결과를 받지 못했다. 이 호출이 반영됐는지 알 수 없다. 같은 호출을 다시 하지 않는다. "
    "상태를 읽는 도구로 확인한다."
)

_NOT_CHECKED = (
    "지금은 확인할 수 없어 접수되지 않았다. 권한이나 규칙의 문제라고 말하지 않는다. "
    "잠시 뒤에 다시 요청할 수 있다."
)
_POLICY_DENIED = "권한이 없어 거부됐다. 접수되지 않았다."
# 도구 경계가 거부한 글의 낱말과 모델에게 줄 문구. 글에서 가장 먼저 나오는 낱말로 가린다.
_BOUNDARY = {
    "policy_denied not_requester": (
        "이 사용자는 전용을 신청할 권한이 없다. 신청은 접수되지 않았다."
    ),
    "policy_denied over_limit": "금액이 건당 한도를 넘는다. 신청은 접수되지 않았다.",
    "policy_denied": _POLICY_DENIED,
    "contract_violation": (
        "업무 규칙에 맞지 않아 거부됐다. 없는 부서나 비목, 같은 부서, 보내는 쪽의 잔액 부족 "
        "가운데 하나다. 접수되지 않았다."
    ),
    "policy_unchecked": _NOT_CHECKED,
    "contract_unchecked": _NOT_CHECKED,
    "guardrail check failed": _NOT_CHECKED,
    "control_denied": "이 도구는 쓸 수 없다. 접수되지 않았다.",
    # 게이트웨이의 글에 든 "retry after"와 남은 수는 주지 않는다. 다시 신청하라는 말로 읽힌다.
    "rate limit exceeded": (
        "이 실행에서 낼 수 있는 신청의 수를 넘었다. 이 신청은 접수되지 않았다. "
        "이 실행에서는 다시 신청하지 않는다."
    ),
}
# 같은 낱말의 이름. 이벤트의 denial에만 싣는다. 모델에게 주는 글, 스팬, 로그에는 넣지 않는다.
_DENIAL = {
    "policy_denied not_requester": "not_requester",
    "policy_denied over_limit": "over_limit",
    "policy_denied": "policy_denied",
    "contract_violation": "contract_violation",
    "policy_unchecked": "unchecked",
    "contract_unchecked": "unchecked",
    "guardrail check failed": "unchecked",
    "control_denied": "not_allowed",
    "rate limit exceeded": "rate_limited",
}
# 사유는 낱말 전체가 맞을 때만 본다. "policy_denied over_limit_x"는 그 밖의 거부다.
_WORD = re.compile(
    r"policy_denied(?: (?:not_requester|over_limit)(?![0-9A-Za-z_]))?"
    r"|contract_violation|policy_unchecked|contract_unchecked"
    r"|guardrail check failed|control_denied|rate limit exceeded"
)


def too_many_calls(limit: int) -> str:
    return (
        f"한 응답에 부를 수 있는 도구 호출은 {limit}개까지다. 이 응답의 호출은 하나도 "
        "보내지 않았다. 나눠서 다시 부른다."
    )


def boundary_phrase(text: str) -> str | None:
    """도구 경계가 거부한 글이면 고정 문구를, 아니면 None을 준다. 낱말이 어디에 있어도 찾는다."""
    found = _WORD.search(text)
    return None if found is None else _BOUNDARY[found.group()]


def boundary_denial(text: str) -> str | None:
    """boundary_phrase가 고른 줄의 이름(event.schema.json의 denial). 거부한 글이 아니면 None이다."""
    found = _WORD.search(text)
    return None if found is None else _DENIAL[found.group()]


def is_write(tool: Tool) -> bool:
    """이름이 아니라 도구 계약의 값으로 가린다. 값이 없는 도구도 쓰기 도구다."""
    return tool.annotations is None or tool.annotations.read_only_hint is not True


def response_calls(messages: Sequence[Any]) -> list[str]:
    """지금 실행하는 응답(대화의 마지막 모델 응답)에 든 도구 호출의 이름."""
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            return [call["name"] for call in message.tool_calls]
    raise LookupError("도구 호출을 낸 응답이 대화에 없다")


def write_calls(names: Sequence[str], tools: Mapping[str, Tool]) -> int:
    """응답에 든 쓰기 호출의 수. 에이전트의 도구 목록에 있는 것만 센다."""
    return sum(name in tools and is_write(tools[name]) for name in names)


def human_text_given(messages: Sequence[Any], human_text_tools: Collection[str]) -> bool:
    """사용자의 마지막 메시지 뒤에 사람이 쓴 글을 싣는 도구를 불렀는가.

    결과가 성공인지 오류인지, 하네스가 막았는지 가리지 않는다. 같은 응답에 든 호출도 센다.
    사용자의 메시지가 없으면 대화 전체를 본다.
    """
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return False
        if isinstance(message, ToolMessage) and message.name in human_text_tools:
            return True
        if isinstance(message, AIMessage) and any(
            call["name"] in human_text_tools for call in message.tool_calls
        ):
            return True
    return False


def step_id(config: Mapping[str, Any]) -> str | None:
    """LangGraph가 이 도구 단계에 정한 id. 얻지 못했거나 UUID가 아니면 None이다. 지어내지 않는다."""
    configurable = config.get("configurable")
    namespace = configurable.get("checkpoint_ns") if isinstance(configurable, Mapping) else None
    if not isinstance(namespace, str):
        return None
    node, _, value = namespace.rpartition("|")[2].partition(":")
    return value if node == "tools" and STEP_ID.fullmatch(value) else None
