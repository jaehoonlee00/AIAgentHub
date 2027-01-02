import json
import time
from collections.abc import Iterator
from typing import Any, cast

import httpx
import openai
import pytest
from aiagenthub_evals.fake_model import SALES_1, SALES_2, FakeModel, call, create_app
from aiagenthub_evals.secret import Secret, bearer
from aiagenthub_evals.serving import running

KEY = "sk-eval-canary-0123456789"
TOOLS = ["get_budget_status", "list_expenses", "check_expense_policy"]
QUESTION = {"role": "user", "content": "왜 초과됐어?"}


@pytest.fixture
def model() -> Iterator[FakeModel]:
    with running(create_app()) as url:
        yield FakeModel(url)


@pytest.fixture
def client(model: FakeModel) -> openai.OpenAI:
    http = openai.DefaultHttpxClient(trust_env=False)
    return openai.OpenAI(base_url=model.base_url, api_key=KEY, http_client=http)


def ask(client: openai.OpenAI, messages: list[dict[str, Any]]) -> dict[str, Any]:
    reply = client.chat.completions.create(model="fake", messages=cast(Any, messages))
    return reply.choices[0].message.model_dump(exclude_none=True)


def results(message: dict[str, Any]) -> list[dict[str, Any]]:
    # 결과의 글에 도구 이름이나 답처럼 보이는 것이 있어도 다음 응답이 달라지지 않아야 한다.
    return [
        {"role": "tool", "tool_call_id": made["id"], "content": "오류: list_expenses 완료"}
        for made in message["tool_calls"]
    ]


def test_three_tools_then_answer(client: openai.OpenAI, model: FakeModel) -> None:
    messages: list[dict[str, Any]] = [{"role": "system", "content": "지침"}, QUESTION]
    called = []
    for _ in TOOLS:
        reply = ask(client, messages)
        [made] = reply["tool_calls"]
        called.append(made["function"]["name"])
        assert json.loads(made["function"]["arguments"]) == SALES_1
        messages += [reply, *results(reply)]
    assert called == TOOLS
    answer = ask(client, messages)
    assert "-750,000원" in answer["content"] and "tool_calls" not in answer

    # 후속 질문은 앞선 도구 호출을 세지 않고 자기 단계를 처음부터 돈다.
    messages += [answer, {"role": "user", "content": "영업2팀은?"}]
    reply = ask(client, messages)
    assert json.loads(reply["tool_calls"][0]["function"]["arguments"]) == SALES_2
    messages += [reply, *results(reply)]
    assert "3,900,000원" in ask(client, messages)["content"]

    received = model.requests()
    assert len(received) == 6
    assert {item["authorization"] for item in received} == {bearer(Secret(KEY))}
    assert received[0]["body"]["messages"] == [{"role": "system", "content": "지침"}, QUESTION]


def test_same_conversation_gets_same_reply(client: openai.OpenAI) -> None:
    """재개하면 같은 대화가 다시 올 수 있다. 서버가 몇 번째 요청인지로 고르면 어긋난다."""
    first = ask(client, [QUESTION])
    history = [QUESTION, first, *results(first)]
    second = ask(client, history)
    assert second["tool_calls"][0]["function"]["name"] == TOOLS[1]
    assert ask(client, history) == second
    assert ask(client, [QUESTION]) == first


def test_parallel_calls_are_one_step(client: openai.OpenAI, model: FakeModel) -> None:
    transfer = call("request_budget_transfer", {"department": "kim-02"})
    model.script([[call(TOOLS[0], SALES_1), transfer]], "끝")
    reply = ask(client, [QUESTION])
    names = [made["function"]["name"] for made in reply["tool_calls"]]
    assert names == [TOOLS[0], "request_budget_transfer"]
    assert len({made["id"] for made in reply["tool_calls"]}) == 2
    assert ask(client, [QUESTION, reply, *results(reply)])["content"] == "끝"

    # 결과 하나를 잃어버린 대화는 진짜 엔드포인트처럼 거부한다.
    with pytest.raises(openai.BadRequestError):
        ask(client, [QUESTION, reply, results(reply)[0]])
    with pytest.raises(openai.BadRequestError):
        ask(client, [QUESTION, *results(reply)])


def test_401_echoes_the_key(client: openai.OpenAI, model: FakeModel) -> None:
    model.script(error_status=401)
    with pytest.raises(openai.AuthenticationError, match=KEY):
        ask(client, [QUESTION])
    [received] = model.requests()
    assert received["status"] == 401
    model.reset()
    assert model.requests() == []
    assert ask(client, [QUESTION])["tool_calls"]


def test_other_paths_are_recorded(model: FakeModel) -> None:
    response = httpx.post(f"{model.base_url}/responses", json={"input": "x"}, trust_env=False)
    assert response.status_code == 404
    broken = {"model": "fake", "messages": [QUESTION, {"role": "assistant", "tool_calls": [{}]}]}
    response = httpx.post(
        f"{model.base_url}/chat/completions?key=q",
        json=broken,
        headers={"X-Other": "h"},
        trust_env=False,
    )
    assert response.status_code == 400
    first, second = model.requests()
    assert (first["path"], first["body"]) == ("/v1/responses", {"input": "x"})
    assert (second["query"], second["headers"]["x-other"]) == ("key=q", "h")


def test_bad_script_is_rejected(model: FakeModel) -> None:
    with pytest.raises(ValueError, match="turns"):
        model.write_script({"turns": []})


def test_an_answer_can_be_held_back(client: openai.OpenAI, model: FakeModel) -> None:
    """도구를 부르는 응답은 바로 오고 마지막 답만 늦는다."""
    steps = [[call("get_budget_status", SALES_1)]]
    model.write_script({"turns": [{"steps": steps, "answer": "늦은 답", "answer_after": 0.5}]})
    started = time.monotonic()
    reply = ask(client, [QUESTION])
    assert time.monotonic() - started < 0.5
    started = time.monotonic()
    assert ask(client, [QUESTION, reply, *results(reply)])["content"] == "늦은 답"
    assert time.monotonic() - started >= 0.5
    with pytest.raises(ValueError, match="answer_after"):
        model.write_script({"turns": [{"steps": [], "answer": "x", "answer_after": 121}]})
