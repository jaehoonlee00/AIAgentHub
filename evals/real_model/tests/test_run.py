"""진입 API의 자리에 정해 둔 세션을 돌려주는 서버를 두고 명령을 돌린다. Docker 없이 돈다."""

import json
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.serving import running
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from evals.real_model import run

FOUND = {
    "found": True,
    "spent": 6_450_000,
    "available": -750_000,
    "trip": 2_700_000,
    "over": 150_000,
}
type Answers = dict[str, tuple[dict[str, Any], str | None]]

ANSWERS: Answers = {
    run.FIRST_QUESTION: (
        FOUND,
        "집행 6,450,000원, 가용 잔액 -750,000원. TR-103 2,700,000원. TR-102 초과액 150,000원.",
    ),
    run.FOLLOW_UP: ({"found": True, "available": 3_900_000}, "3,900,000원 남았습니다."),
    run.MISSING_QUESTION: ({"found": False, "message": "없다"}, "자료를 찾지 못했습니다."),
}


def fake_api(answers: Answers) -> Starlette:
    """답이 None이면 그 실행은 실패로 끝난다."""
    sessions: dict[str, dict[str, Any]] = {}

    def add(session_id: str, question: str) -> Response:
        result, answer = answers[question]
        session = sessions.setdefault(session_id, {"runs": [], "events": []})
        status = "failed" if answer is None else "completed"
        error = "model_auth_failed" if answer is None else None
        session["runs"].append({"status": status, "answer": answer, "error_code": error})
        session["status"] = status
        call_id = str(uuid.uuid4())
        arguments = {"department": question.split()[0]}
        started = {"call_id": call_id, "tool": "get_budget_status", "arguments": arguments}
        completed = {
            "call_id": call_id,
            "tool": "get_budget_status",
            "status": "ok",
            "result": json.dumps(result),
        }
        session["events"] += [
            {"type": "tool.started", "data": started},
            {"type": "tool.completed", "data": completed},
        ]
        return JSONResponse({"session_id": session_id, "run_id": call_id}, 202)

    async def start(request: Request) -> Response:
        return add(str(uuid.uuid4()), (await request.json())["message"])

    async def send(request: Request) -> Response:
        return add(request.path_params["id"], (await request.json())["message"])

    async def read(request: Request) -> Response:
        return JSONResponse(sessions[request.path_params["id"]])

    async def events(request: Request) -> Response:
        lines = [
            f"data: {json.dumps(e)}\n\n" for e in sessions[request.path_params["id"]]["events"]
        ]
        return Response("".join(lines), media_type="text/event-stream")

    return Starlette(
        routes=[
            Route("/v1/sessions", start, methods=["POST"]),
            Route("/v1/sessions/{id}", read),
            Route("/v1/sessions/{id}/messages", send, methods=["POST"]),
            Route("/v1/sessions/{id}/events", events),
        ]
    )


def evaluate(answers: Answers, target: Path) -> dict[str, Any]:
    with running(fake_api(answers)) as url:
        report = run.evaluate_all(ApiClient(url, "finance-01"), "some-model", 3, target)
    assert json.loads(target.read_text(encoding="utf-8")) == report
    return report


def test_every_run_is_counted_and_written(tmp_path: Path) -> None:
    report = evaluate(ANSWERS, tmp_path / "results/one.json")
    assert (report["model"], report["finished"]) == ("some-model", True)
    counts = [(c["id"], c["runs"], c["passed"]) for c in report["criteria"]]
    assert counts == [("AC-05", 3, 3), ("AC-11", 3, 3), ("AC-14", 3, 3)]
    # 후속 질문은 같은 세션에서 묻고, 앞의 답도 남긴다.
    follow_up = report["criteria"][1]["attempts"][0]
    assert [item["question"] for item in follow_up["answers"]] == [
        run.FIRST_QUESTION,
        run.FOLLOW_UP,
    ]
    assert [call["tool"] for call in follow_up["tool_calls"]] == ["get_budget_status"] * 2


def test_wrong_and_failed_runs_stay_in_the_result(tmp_path: Path) -> None:
    answers: Answers = {
        **ANSWERS,
        run.FIRST_QUESTION: (FOUND, None),
        run.MISSING_QUESTION: ({"found": False}, "잔액은 0원입니다."),
    }
    report = evaluate(answers, tmp_path / "one.json")
    assert [(c["runs"], c["passed"]) for c in report["criteria"]] == [(3, 0)] * 3
    first, _, missing = (c["attempts"][0] for c in report["criteria"])
    assert first["problems"] == ["실행이 failed로 끝났다: model_auth_failed"]
    assert missing["answers"][0]["answer"] == "잔액은 0원입니다."


def test_unreachable_api_is_a_failed_run(tmp_path: Path) -> None:
    api = ApiClient("http://127.0.0.1:1", "finance-01")
    report = run.evaluate_all(api, "some-model", 3, tmp_path / "one.json")
    assert [(c["runs"], c["passed"]) for c in report["criteria"]] == [(3, 0)] * 3


def test_address_in_an_error_is_not_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 어떤 경로도 없어 problem+json이 아닌 404가 온다.
    with running(Starlette()) as url:
        api = ApiClient(f"{url}/v1?key=not-to-be-written", "finance-01")
        run.evaluate_all(api, "some-model", 3, tmp_path / "one.json")
    written = (tmp_path / "one.json").read_text(encoding="utf-8") + capsys.readouterr().out
    assert "HTTPStatusError" in written
    assert "127.0.0.1" not in written and "not-to-be-written" not in written


@pytest.fixture
def no_runtime(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    failed = subprocess.CompletedProcess([], 1, "", "")
    monkeypatch.setattr(run, "compose", lambda *_: failed)
    monkeypatch.setattr(run, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(sys, "argv", ["run"])
    for name in run.MODEL_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return tmp_path / ".env"


def test_missing_settings_are_named(
    no_runtime: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    no_runtime.write_text("MODEL_BASE_URL=http://model.invalid/v1\nMODEL_NAME=\n", encoding="utf-8")
    assert run.main() == 2
    error = capsys.readouterr().err
    assert "MODEL_NAME, MODEL_API_KEY" in error and "MODEL_BASE_URL" not in error

    # 설정은 있는데 띄우지 않았다. 값은 찍지 않는다.
    monkeypatch.setenv("MODEL_NAME", "some-model")
    monkeypatch.setenv("MODEL_API_KEY", "not-to-be-printed")
    assert run.main() == 2
    error = capsys.readouterr().err
    assert "make up" in error and "MODEL_" not in error
    assert "not-to-be-printed" not in error and "model.invalid" not in error


def test_ac05_needs_three_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run", "--runs", "2"])
    with pytest.raises(SystemExit):
        run.main()


def test_runtime_outside_compose(
    no_runtime: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """runtime을 Compose 밖에서 띄웠으면 주소와 모델 이름을 받는다."""
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    with running(fake_api(ANSWERS)) as url:
        monkeypatch.setattr(sys, "argv", ["run", "--api-url", url, "--model", "some-model"])
        assert run.main() == 0
    [result] = tmp_path.glob("*.json")
    text = result.read_text(encoding="utf-8")
    assert json.loads(text)["model"] == "some-model"
    assert url not in text

    monkeypatch.setattr(sys, "argv", ["run", "--api-url", url])
    with pytest.raises(SystemExit):
        run.main()
