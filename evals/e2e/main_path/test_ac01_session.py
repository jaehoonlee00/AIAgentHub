"""AC-01: 진입 API가 세션을 만들고, 그 ID로 질문과 상태를 조회할 수 있다."""

import uuid

QUESTION = (
    "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘. "
    "규정에 어긋난 지출이 있으면 같이 짚어 줘."
)


def test_ac01_session_id_finds_the_question_and_status(stack) -> None:
    api = stack.api("finance-01")
    session_id = api.start(QUESTION)
    assert str(uuid.UUID(session_id)) == session_id

    # 답을 기다리지 않고 조회해도 나온다. 이때 이미 끝났을 수도 있다.
    session = api.session(session_id)
    assert session["session_id"] == session_id
    assert session["status"] in {"running", "completed"}
    assert [run["message"] for run in session["runs"]] == [QUESTION]

    session = api.wait(session_id)
    assert session["status"] == "completed"
    assert (session["created_by"], session["agent_id"]) == ("finance-01", "expense-agent")
    [run] = session["runs"]
    assert (run["message"], run["status"]) == (QUESTION, "completed")


def test_ac01_each_session_keeps_its_own_question(stack) -> None:
    api = stack.api()
    questions = [QUESTION, "영업2팀 2026년 4분기 국내출장비는 얼마나 남았어?"]
    sessions = [api.start(question) for question in questions]
    assert len(set(sessions)) == 2
    found = [api.wait(session_id)["runs"][0]["message"] for session_id in sessions]
    assert found == questions
