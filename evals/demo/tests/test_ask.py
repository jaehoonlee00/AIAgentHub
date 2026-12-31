"""시연의 질문과 가짜 모델의 대본이 짝이 맞는지, 이어서 묻는 세션의 앞 질문을 알아보는지 본다."""

import pytest
from aiagenthub_evals import scenarios, scenarios_m3
from aiagenthub_evals.fake_model import SCRIPT_SCHEMA

from evals.demo.ask import QUESTIONS, asked_before, turn


def said(text: str) -> dict:
    return {"seq": 1, "type": "message.user", "data": {"text": text, "user": "fin-kim"}}


def test_every_question_has_a_turn() -> None:
    SCRIPT_SCHEMA.validate({"turns": [turn(name) for name in QUESTIONS]})
    assert len(set(QUESTIONS.values())) == len(QUESTIONS)
    # 이름이 겹치면 한쪽 시연의 질문이 조용히 바뀐다.
    assert not scenarios.QUESTIONS.keys() & scenarios_m3.QUESTIONS.keys()


def test_changed_definition_changes_the_m2_turn_only() -> None:
    assert turn("Q8-2", changed=True) != turn("Q8-2")
    assert turn("신청", changed=True) == turn("신청")


def test_continuing_a_session_recalls_its_questions() -> None:
    events = [said(QUESTIONS["조회"]), {"seq": 2, "type": "run.started", "data": {}}]
    assert asked_before([*events, said(QUESTIONS["신청"])]) == ["조회", "신청"]
    with pytest.raises(SystemExit):
        asked_before([said("다른 명령으로 보낸 질문")])
