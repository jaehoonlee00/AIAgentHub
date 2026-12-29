"""AC-10: 완료된 세션에 후속 질문을 보내면 모델이 앞선 질문과 답을 함께 받는다."""

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."
FOLLOW_UP = "영업2팀은 얼마나 남았어?"


def conversation(body: dict) -> list[tuple[str, str]]:
    """지침, 도구 호출, 도구 결과를 뺀 질문과 답."""
    return [
        (message["role"], message["content"])
        for message in body["messages"]
        if message["role"] in {"user", "assistant"} and not message.get("tool_calls")
    ]


def test_ac10_follow_up_carries_the_earlier_question_and_answer(stack) -> None:
    api = stack.api()
    session_id = api.start(QUESTION)
    session = api.wait(session_id)
    assert session["status"] == "completed"
    answer = session["runs"][0]["answer"]
    before = len(stack.model.requests())

    # 다른 세션의 대화는 섞이지 않는다.
    other = api.start("다른 세션의 질문")
    api.wait(other)
    others = stack.model.requests()[before:]
    assert others
    for request in others:
        assert conversation(request["body"]) == [("user", "다른 세션의 질문")]
    before += len(others)

    api.send(session_id, FOLLOW_UP)
    session = api.wait(session_id)
    assert session["status"] == "completed"
    assert [run["message"] for run in session["runs"]] == [QUESTION, FOLLOW_UP]
    assert "3,900,000원" in session["runs"][1]["answer"]  # 가짜 모델의 각본에 있는 답

    requests = stack.model.requests()[before:]
    assert len(requests) == 2  # 영업2팀을 조회하는 응답과 답
    for request in requests:
        assert conversation(request["body"]) == [
            ("user", QUESTION),
            ("assistant", answer),
            ("user", FOLLOW_UP),
        ]
