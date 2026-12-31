"""AC-04: 모델 설정만 바꾸면 새 엔드포인트로 가고 이전 엔드포인트로는 가지 않는다."""

from aiagenthub_evals.secret import Secret, bearer

QUESTION = "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘."


def ask(stack) -> None:
    api = stack.api()
    session = api.wait(api.start(QUESTION))
    assert session["status"] == "completed"
    assert "-750,000원" in session["runs"][0]["answer"]  # 가짜 모델의 각본에 있는 답


def test_ac04_only_the_configured_endpoint_gets_requests(stack) -> None:
    ask(stack)
    before = stack.model.requests()
    assert [request["body"]["model"] for request in before] == ["fake-model"] * 4
    assert stack.model_2.requests() == []

    # 이미지는 다시 만들지 않는다. 주소, 이름, 키의 환경 변수만 바뀐다.
    new_key = Secret(f"{stack.model_key.reveal()}-second")
    stack.set_model(stack.model_2_url, "other-model", new_key)
    ask(stack)

    after = stack.model_2.requests()
    assert [(r["path"], r["body"]["model"], r["status"]) for r in after] == [
        ("/v1/chat/completions", "other-model", 200)
    ] * 4
    assert {request["authorization"] for request in after} == {bearer(new_key)}
    # 이전 서버는 경로가 다른 요청까지 모두 적는다. 하나도 늘지 않았다.
    assert stack.model.requests() == before
