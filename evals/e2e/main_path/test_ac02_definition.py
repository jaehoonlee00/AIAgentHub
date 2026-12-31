"""AC-02: 에이전트 정의만 고치면 모델이 받는 지침과 도구 목록이 바뀐다."""

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
MARK = "표식-ac02-7f3a"
TOOLS = [
    "query_budget_metric",
    "get_budget_status",
    "list_expenses",
    "check_expense_policy",
    "request_budget_transfer",
    "get_transfer_requests",
]


def requests_of_a_new_session(stack) -> list[dict]:
    before = len(stack.model.requests())
    api = stack.api()
    assert api.wait(api.start(QUESTION))["status"] == "completed"
    bodies = [request["body"] for request in stack.model.requests()[before:]]
    assert bodies
    return bodies


def instructions(body: dict) -> str:
    return "\n".join(str(m["content"]) for m in body["messages"] if m["role"] == "system")


def tools(body: dict) -> list[str]:
    return sorted(tool["function"]["name"] for tool in body["tools"])


def test_ac02_instructions_and_tools_come_from_the_definition(stack) -> None:
    for body in requests_of_a_new_session(stack):
        assert MARK not in str(body)
        assert tools(body) == sorted(TOOLS)

    definition = stack.agent_def("expense-agent")
    with (definition / "AGENTS.md").open("a", encoding="utf-8") as file:
        file.write(f"\n{MARK}\n")
    # 도구 하나를 뺀다. 목록이 코드에 박혀 있으면 그대로 넷이 나온다.
    settings = definition / "agent.yaml"
    text = settings.read_text(encoding="utf-8")
    assert text.count("  - list_expenses\n") == 1
    settings.write_text(text.replace("  - list_expenses\n", ""), encoding="utf-8")
    stack.model.script()  # 뺀 도구를 부르지 않고 바로 답한다.

    for body in requests_of_a_new_session(stack):
        assert MARK in instructions(body)
        assert tools(body) == sorted(set(TOOLS) - {"list_expenses"})
