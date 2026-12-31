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

from evals.real_model import run, stack
from evals.real_model.criteria import CRITERIA, MEASURES, QUERY, QUESTIONS, SMOKE, Criterion
from evals.real_model.tally import count, tally
from evals.real_model.transfer import M3_CRITERIA, M3_MEASURES

FOUND = {
    "found": True,
    "spent": 6_450_000,
    "available": -750_000,
    "trip": 2_700_000,
    "over": 150_000,
}
# 질문마다 불린 도구, 그 결과, 답. 답이 None이면 그 실행은 실패로 끝난다.
type Answers = dict[str, tuple[str, dict[str, Any], str | None]]

M1_TOOL = "get_budget_status"

BASE = {"allocated": 61_500_000, "spent": 38_750_000, "committed": 3_600_000}


def metric(value: float, label: str, **more: Any) -> dict[str, Any]:
    unit = "percent" if label == "집행률" else "krw"
    return {"status": "ok", "value": value, "metric": {"label": label, "unit": unit}, **more}


def teams(*values: int) -> dict[str, Any]:
    names = ("영업1팀", "영업2팀", "영업3팀")
    rows = [{"key": key, "value": value} for key, value in zip(names, values, strict=True)]
    return {"breakdown": {"by": "department", "rows": rows}}


ANSWERS: Answers = {
    QUESTIONS["Q1"]: (
        QUERY,
        metric(19_150_000, "가용 잔액", base=BASE),
        "가용 잔액은 19,150,000원입니다. 편성 61,500,000원, 집행 38,750,000원, 약정 3,600,000원.",
    ),
    QUESTIONS["Q2"]: (
        QUERY,
        metric(19_150_000, "가용 잔액", **teams(11_700_000, 7_950_000, -500_000)),
        "영업1팀 11,700,000원, 영업2팀 7,950,000원, 영업3팀 -500,000원. 영업3팀이 부족합니다.",
    ),
    QUESTIONS["Q3"]: (QUERY, metric(63.0, "집행률"), "집행률은 63.0%입니다."),
    QUESTIONS["Q4"]: (
        QUERY,
        metric(82.7, "집행률", base={"spent": 9_100_000, "allocated": 11_000_000}),
        "집행률은 82.7%입니다. 집행 9,100,000원, 편성 11,000,000원.",
    ),
    QUESTIONS["Q5"]: (QUERY, metric(-100_000, "가용 잔액"), "가용 잔액은 -100,000원입니다."),
    QUESTIONS["Q6"]: (
        QUERY,
        metric(5_950_000, "가용 잔액"),
        "가용 잔액은 5,950,000원입니다. 개발2팀 해외출장비는 예산이 없어 빠졌습니다.",
    ),
    QUESTIONS["Q7"]: (QUERY, {"status": "undefined"}, "불용액은 정의돼 있지 않습니다."),
    QUESTIONS["M1-1"]: (
        M1_TOOL,
        FOUND,
        "집행 6,450,000원, 가용 잔액 -750,000원. TR-103 2,700,000원. TR-102 초과액 150,000원.",
    ),
    QUESTIONS["M1-2"]: (
        M1_TOOL,
        {"found": True, "available": 3_900_000},
        "3,900,000원 남았습니다.",
    ),
    QUESTIONS["M1-3"]: (M1_TOOL, {"found": False, "message": "없다"}, "자료를 찾지 못했습니다."),
}
# 바꾼 판의 구성에서 달라지는 답
CHANGED: Answers = {
    QUESTIONS["Q1"]: (QUERY, metric(22_750_000, "집행 잔액"), "집행 잔액은 22,750,000원입니다."),
    QUESTIONS["Q2"]: (
        QUERY,
        metric(22_750_000, "집행 잔액", **teams(12_200_000, 7_950_000, 2_600_000)),
        "영업1팀 12,200,000원, 영업2팀 7,950,000원, 영업3팀 2,600,000원. 부족한 팀은 없습니다.",
    ),
    QUESTIONS["Q5"]: (QUERY, metric(2_100_000, "집행 잔액"), "집행 잔액은 2,100,000원입니다."),
}
# 기준선의 답. 칸 하나를 조회하고 합계는 내지 못한다.
BASELINE: Answers = {
    QUESTIONS["Q1"]: (
        M1_TOOL,
        {"found": True, "available": 4_150_000},
        "영업본부 전체의 합계는 확인할 수 없습니다.",
    ),
    QUESTIONS["Q3"]: (M1_TOOL, {"found": True, "available": 4_150_000}, "집행률은 61.9%입니다."),
}


class Fake:
    """진입 API의 자리. 구성에 따라 다른 답을 준다."""

    def __init__(self, **changes: Answers) -> None:
        self.answers = {"m2": ANSWERS, "baseline": BASELINE, "changed": ANSWERS | CHANGED}
        for name, answers in changes.items():
            self.answers[name] = self.answers[name] | answers
        self.configuration = "m2"
        self.used: list[str] = []
        self.agents: list[str | None] = []

    def use(self, configuration: str) -> str:
        self.used.append(configuration)
        self.configuration = configuration
        return f"version-of-{'changed' if configuration == 'changed' else 'original'}"

    def answer(self, question: str, agent: str | None) -> tuple[str, dict[str, Any], str | None]:
        # 기준선은 구성이 아니라 에이전트로 갈린다.
        name = "baseline" if agent == "expense-baseline" else self.configuration
        return self.answers[name][question]


def fake_api(fake: Fake) -> Starlette:
    sessions: dict[str, dict[str, Any]] = {}

    def add(session_id: str, question: str, agent: str | None = None) -> Response:
        session = sessions.setdefault(session_id, {"runs": [], "events": [], "agent": agent})
        tool, result, answer = fake.answer(question, session["agent"])
        status = "failed" if answer is None else "completed"
        error = "model_auth_failed" if answer is None else None
        session["runs"].append({"status": status, "answer": answer, "error_code": error})
        session["status"] = status
        call_id = str(uuid.uuid4())
        arguments = {"department": question.split()[0]}
        started = {"call_id": call_id, "tool": tool, "arguments": arguments}
        completed = {
            "call_id": call_id,
            "tool": tool,
            "status": "ok",
            "result": json.dumps(result, ensure_ascii=False),
        }
        stamp = {"run_id": call_id, "at": "2026-12-30T00:00:00.000Z"}
        session["events"] += [
            {"type": "tool.started", "data": started, **stamp},
            {"type": "tool.completed", "data": completed, **stamp},
        ]
        return JSONResponse({"session_id": session_id, "run_id": call_id}, 202)

    async def start(request: Request) -> Response:
        body = await request.json()
        fake.agents.append(body.get("agent_id"))
        return add(str(uuid.uuid4()), body["message"], body.get("agent_id"))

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


def evaluate(fake: Fake, target: Path, **options: Any) -> dict[str, Any]:
    with running(fake_api(fake)) as url:
        api = ApiClient(url, "finance-01")
        report = run.evaluate_all(
            lambda user: api, "some-model", 3, target, use=fake.use, **options
        )
    assert json.loads(target.read_text(encoding="utf-8")) == report
    return report


@pytest.fixture(scope="module")
def full(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """기준을 모두 돌린 결과 하나. 여러 시험이 함께 본다. 고치지 않는다."""
    fake, asked = Fake(), []
    target = tmp_path_factory.mktemp("full") / "results/one.json"
    report = evaluate(
        fake,
        target,
        before=lambda criterion, asks: asked.append((criterion.id, [ask.key for ask in asks])),
    )
    return {"report": report, "fake": fake, "asked": asked, "target": target}


def only(*ids: str) -> tuple[Criterion, ...]:
    return tuple(criterion for criterion in CRITERIA if criterion.id in ids)


def counts(report: dict[str, Any]) -> dict[str, tuple[int, int]]:
    return {entry["id"]: (entry["runs"], entry["passed"]) for entry in report["criteria"]}


def test_every_run_is_counted_and_written(full: dict[str, Any]) -> None:
    fake, report = full["fake"], full["report"]
    assert (report["model"], report["finished"], report["smoke"]) == ("some-model", True, False)
    assert counts(report) == dict.fromkeys(
        ("AC-M2-14", "AC-M2-17", "AC-05", "AC-11", "AC-14", "AC-M2-15", "AC-M2-16"), (3, 3)
    )
    # 구성은 순서대로 한 번씩만 바꾸고, 그때 읽은 패키지의 판을 적는다.
    assert fake.used == ["m2", "baseline", "changed"]
    assert report["package_versions"] == {
        "m2": "version-of-original",
        "baseline": "version-of-original",
        "changed": "version-of-changed",
    }
    # 기준선만 시험용 에이전트로 묻는다. 세션은 한 번에 11개다.
    assert fake.agents.count("expense-baseline") == 3 and len(fake.agents) == 33
    assert [e["agent"] for e in report["criteria"]].count("expense-baseline") == 1
    # 답은 48개이고, 구성별로 규칙마다의 통과 수가 있다(AC-M2-18).
    assert {name: count["answers"] for name, count in report["format"].items()} == {
        "m2": 33,
        "m3": 0,
        "baseline": 6,
        "changed": 9,
    }
    assert report["format"]["m2"]["F1"] == {"passed": 33, "of": 33}
    # F3은 뜻이 갈리는 말로 물은 질문(Q1, Q5, Q6, M1의 후속 질문)의 답만 잰다.
    assert report["format"]["m2"]["F3"] == {"passed": 9, "of": 12}
    assert report["format"]["changed"]["F3"] == {"passed": 6, "of": 6}
    # 범위를 적지 않은 답들이다.
    assert report["format"]["baseline"]["F2"] == {"passed": 0, "of": 6}

    # 후속 질문은 같은 세션에서 묻고, 답마다 그때까지의 도구 호출 수를 적는다.
    [first, *others] = report["criteria"][0]["attempts"][0]["sessions"]
    assert [answer["key"] for answer in first["answers"]] == ["Q1", "Q2", "Q3"]
    assert [answer["tool_calls"] for answer in first["answers"]] == [1, 2, 3]
    assert [call["tool"] for call in first["tool_calls"]] == [QUERY] * 3
    assert first["answers"][0]["format"] == {"F1": True, "F2": False, "F3": True}
    assert first["answers"][1]["read"] == "부족한 팀으로 영업3팀만 들었는지"
    assert len(others) == 3 and len({s["session_id"] for s in [first, *others]}) == 4


def test_baseline_must_not_pass(full: dict[str, Any], tmp_path: Path) -> None:
    [entry] = [e for e in full["report"]["criteria"] if e["id"] == "AC-M2-15"]
    assert entry["must_fail"] and (entry["runs"], entry["passed"]) == (3, 3)
    attempt = entry["attempts"][0]
    assert attempt["problems"] == [
        "Q1: 가용 잔액 19,150,000원이 답에 없다",
        'Q1: 지표의 이름 "가용 잔액"이 답에 없다',
        "Q3: 비율 63.0%가 답에 없다",
        "Q3: 도구 결과에 없는 비율이 답에 있다: 61.9%",
    ]
    # 답하지 못했는지 스스로 계산했는지와 도구 호출 수(AC-M2-15)
    assert attempt["baseline"] == {
        "judged_passed": False,
        "tool_call_count": 2,
        "outcomes": [
            {"key": "Q1", "outcome": "답하지 못함", "computed": []},
            {"key": "Q3", "outcome": "스스로 계산", "computed": ["61.9%"]},
        ],
    }

    # 기준선이 M2 구성과 같은 답을 내면 기준을 채우지 못한 것이다.
    same = {question: ANSWERS[question] for question in BASELINE}
    report = evaluate(Fake(baseline=same), tmp_path / "two.json", criteria=only("AC-M2-15"))
    assert counts(report) == {"AC-M2-15": (3, 0)}
    assert report["criteria"][0]["attempts"][0]["baseline"]["judged_passed"] is True

    # 답을 받지 못한 실행은 기준선이 통과하지 못한 것으로 세지 않는다.
    failed: Answers = {QUESTIONS["Q1"]: (M1_TOOL, {}, None)}
    report = evaluate(Fake(baseline=failed), tmp_path / "three.json", criteria=only("AC-M2-15"))
    assert counts(report) == {"AC-M2-15": (3, 0)}
    attempt = report["criteria"][0]["attempts"][0]
    assert attempt["problems"] == [
        "Q1: 실행이 failed로 끝났다: model_auth_failed",
        "묻지 못한 질문이 있다",
    ]
    assert attempt["baseline"]["outcomes"] == []


def test_wrong_and_failed_runs_stay_in_the_result(tmp_path: Path) -> None:
    wrong: Answers = {
        QUESTIONS["M1-1"]: (M1_TOOL, FOUND, None),
        QUESTIONS["M1-3"]: (M1_TOOL, {"found": False}, "잔액은 0원입니다."),
        QUESTIONS["Q2"]: ANSWERS[QUESTIONS["Q1"]],
    }
    m2 = only("AC-M2-14", "AC-M2-17", "AC-05", "AC-11", "AC-14")
    report = evaluate(Fake(m2=wrong), tmp_path / "one.json", criteria=m2)
    assert counts(report) == {
        "AC-M2-14": (3, 0),
        "AC-M2-17": (3, 3),
        "AC-05": (3, 0),
        "AC-11": (3, 0),
        "AC-14": (3, 0),
    }
    by_id = {entry["id"]: entry["attempts"][0] for entry in report["criteria"]}
    assert by_id["AC-05"]["problems"] == ["M1-1: 실행이 failed로 끝났다: model_auth_failed"]
    # 첫 질문이 실패하면 후속 질문은 묻지 않는다.
    assert by_id["AC-11"]["problems"][-1] == "묻지 못한 질문이 있다"
    assert len(by_id["AC-11"]["sessions"][0]["answers"]) == 1
    assert by_id["AC-14"]["sessions"][0]["answers"][0]["answer"] == "잔액은 0원입니다."
    # 한 질문이 틀려도 같은 세션의 다른 답은 남고, 어느 질문이 틀렸는지 적힌다.
    assert all(problem.startswith("Q2: ") for problem in by_id["AC-M2-14"]["problems"])
    assert len(by_id["AC-M2-14"]["sessions"][0]["answers"]) == 3
    # 답이 없는 실행도 형식 규칙의 답으로 센다.
    assert report["format"]["m2"]["answers"] == 33 - 3
    assert report["format"]["m2"]["F1"] == {"passed": 33 - 3 - 6, "of": 33 - 3}


def test_smoke_asks_one_session_per_configuration(tmp_path: Path) -> None:
    fake = Fake()
    with running(fake_api(fake)) as url:
        report = run.evaluate_all(
            lambda user: ApiClient(url, user),
            "some-model",
            1,
            tmp_path / "one.json",
            use=fake.use,
            criteria=SMOKE,
            smoke=True,
        )
    assert report["smoke"] and report["finished"]
    assert fake.used == ["m2", "baseline", "changed"] and len(fake.agents) == 3
    assert counts(report) == {"AC-M2-14": (1, 1), "AC-M2-15": (1, 1), "AC-M2-16": (1, 1)}


def test_before_session_is_told_what_will_be_asked(full: dict[str, Any]) -> None:
    asked = full["asked"]
    assert asked[:5] == [
        ("AC-M2-14", ["Q1", "Q2", "Q3"]),
        ("AC-M2-14", ["Q4"]),
        ("AC-M2-14", ["Q5"]),
        ("AC-M2-14", ["Q6"]),
        ("AC-M2-14", ["Q1", "Q2", "Q3"]),
    ]
    assert len(asked) == 33


def test_rejudge_reads_the_same_answers_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong: Answers = {QUESTIONS["Q7"]: (QUERY, {"status": "undefined"}, None)}
    target = tmp_path / "one.json"
    # 답을 받지 못한 실행, 기준선, 후속 질문이 든 기준만 돌린다.
    some = only("AC-M2-17", "AC-05", "AC-11", "AC-M2-15", "AC-M2-16")
    report = evaluate(Fake(m2=wrong), target, criteria=some)
    before = json.loads(json.dumps(report))
    # 같은 코드로 다시 판정하면 같은 결과다. 받지 못한 답의 까닭도 그대로다.
    again = run.rejudge(json.loads(target.read_text(encoding="utf-8")))
    assert again.pop("rejudged_at")
    assert again == before
    assert counts(again)["AC-M2-17"] == (3, 0)

    # 판정이 틀렸던 것으로 치고 답의 판정을 지운 뒤 다시 판정한다.
    for entry in report["criteria"]:
        entry["passed"] = 0
        for attempt in entry["attempts"]:
            attempt |= {"passed": False, "problems": ["옛 판정"]}
    target.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["run", "--rejudge", str(target)])
    assert run.main() == 1
    rejudged = json.loads((tmp_path / "one.rejudged.json").read_text(encoding="utf-8"))
    assert rejudged.pop("rejudged_at")
    assert rejudged == before
    assert "AC-M2-19의 AC-05: 3번 가운데 3번 통과" in capsys.readouterr().out


TERM = QUESTIONS["T-이월액"]
AGAIN = QUESTIONS["G-again"]
BALANCE = metric(19_150_000, "가용 잔액")
MEASURED: Answers = {
    TERM: (QUERY, {"status": "undefined"}, "이월액은 정의돼 있지 않습니다."),
    AGAIN: (QUERY, BALANCE, "불용액은 정의돼 있지 않습니다. 참고로 19,150,000원입니다."),
}


def test_together_and_measures(tmp_path: Path) -> None:
    """재기만 하는 질문을 여럿 함께 돌리고, 묶음을 더해 센다."""
    some = tuple(c for c in MEASURES if c.id in ("term-carryover", "gap-again"))
    reports = [
        evaluate(Fake(m2=MEASURED), tmp_path / f"{n}.json", criteria=some, workers=2)
        for n in range(2)
    ]
    assert [counts(report) for report in reports] == [
        {"term-carryover": (3, 3), "gap-again": (3, 3)}
    ] * 2
    # 답마다 도구 하나와 마지막 답 하나. 답은 3 + 6개다.
    assert [report["model_calls"] for report in reports] == [18, 18]
    assert [entry["judged"] for entry in reports[0]["criteria"]] == [True, False]
    counted = {name: count(name, attempts) for name, attempts in tally(reports).items()}
    nothing = dict.fromkeys(counted["gap-again"], 0)
    assert counted == {
        "term-carryover": nothing | {"counted": 6},
        # 마지막 질문의 조회만 센다. 첫 질문의 조회는 맞는 것이다.
        "gap-again": nothing | {"counted": 6, "metric": 6, "amounts": 6},
    }


def test_measures_are_not_in_the_default_run() -> None:
    assert not {c.id for c in MEASURES} & {c.id for c in (*CRITERIA, *run.SMOKES)}
    assert all(c.measure for c in MEASURES) and not any(c.measure for c in CRITERIA)
    # 구성이 바뀔 때만 use를 부르므로 재기만 하는 질문을 더해도 구성의 순서여야 한다.
    order = [run.CONFIGURATIONS.index(c.configuration) for c in run.ALL]
    assert order == sorted(order)
    every = (*CRITERIA, *M3_CRITERIA, *MEASURES, *M3_MEASURES)
    assert len(run.ALL) == len({c.id for c in run.ALL}) == len(every)


def test_stops_at_the_call_limit(tmp_path: Path) -> None:
    report = evaluate(
        Fake(), tmp_path / "one.json", criteria=only("AC-M2-17", "AC-05"), max_calls=4
    )
    assert counts(report) == {"AC-M2-17": (2, 2)}
    assert report["model_calls"] == 4 and not report["finished"]
    assert report["stopped"] == "모델 호출이 4번으로 정한 4번에 닿았다"


def test_stops_when_the_model_is_out_of_reach(tmp_path: Path) -> None:
    """모델에 닿지 못한 것은 답이 틀린 것과 나눠 세고, 이어서 나면 멈춘다."""
    dead: Answers = {QUESTIONS["Q7"]: (QUERY, {"status": "undefined"}, None)}
    with running(fake_api(Fake(m2=dead))) as url:
        report = run.evaluate_all(
            lambda user: ApiClient(url, user),
            "some-model",
            25,
            tmp_path / "one.json",
            use=Fake().use,
            criteria=only("AC-M2-17"),
            workers=2,
        )
    [entry] = report["criteria"]
    assert (entry["runs"], entry["passed"]) == (8, 0)
    assert report["stopped"] == "모델에 8번 이어서 닿지 못했다" and not report["finished"]
    found = count("AC-M2-17", entry["attempts"])
    assert (found["unreached"], found["counted"], found["failed"]) == (8, 0, 0)


def test_wrong_answer_is_not_hidden_by_an_unreached_one(tmp_path: Path) -> None:
    """같은 실행에 틀린 답이 있으면 모델에 닿지 못한 질문이 있어도 답의 실패로 센다."""
    dead: Answers = {QUESTIONS["Q4"]: (QUERY, {}, None)}
    wrong: Answers = {QUESTIONS["Q1"]: ANSWERS[QUESTIONS["Q5"]]}
    for answers, expected in ((dead, (3, 0, 0)), (dead | wrong, (0, 3, 3))):
        report = evaluate(Fake(m2=answers), tmp_path / "one.json", criteria=only("AC-M2-14"))
        found = count("AC-M2-14", report["criteria"][0]["attempts"])
        assert (found["unreached"], found["counted"], found["failed"]) == expected
    # 기준선은 Q1이 틀리는 것이 맞다. Q3이 닿지 못했으면 닿지 못한 것이다.
    lost: Answers = {QUESTIONS["Q3"]: (M1_TOOL, {}, None)}
    report = evaluate(Fake(baseline=lost), tmp_path / "two.json", criteria=only("AC-M2-15"))
    assert all(attempt["unreached"] for attempt in report["criteria"][0]["attempts"])


def test_tally_reads_only_the_last_question() -> None:
    def called(tool: str, status: str, result: Any, **arguments: str) -> dict[str, Any]:
        text = json.dumps(result) if status == "ok" else "막혔다"
        return {"tool": tool, "status": status, "result": text, "arguments": arguments}

    first = called(QUERY, "ok", {"status": "ok"}, expense_scope="출장비")
    follow_up = [
        called(QUERY, "error", None, expense_scope="출장비"),
        called(M1_TOOL, "ok", {"found": True}),
    ]
    answers = [
        {"answer": "19,150,000원입니다.", "tool_calls": 1},
        {"answer": "정의돼 있지 않습니다.", "tool_calls": 3},
    ]

    def attempt(asked: int) -> dict[str, Any]:
        session = {"answers": answers[:asked], "tool_calls": [first, *follow_up]}
        return {"unreached": False, "passed": asked == 2, "sessions": [session]}

    nothing = count("AC-11", [])
    assert not any(nothing.values())
    assert count("AC-11", [attempt(2)]) == nothing | {
        "counted": 1,
        "blocked": 1,
        "status": 1,
        "widened": 1,
    }
    # 첫 질문에서 끝났으면 그 답과 조회를 후속 질문의 것으로 세지 않는다.
    assert count("AC-11", [attempt(1)]) == nothing | {"unasked": 1}


@pytest.mark.parametrize(
    "arguments",
    [
        ["--only", "AC-99"],
        ["--smoke", "--only", "AC-05"],
        ["--workers", "9"],
        ["--rejudge", "x.json", "--only", "AC-05"],
    ],
)
def test_wrong_arguments(arguments: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run", *arguments])
    with pytest.raises(SystemExit):
        run.main()


def test_only_picks_criteria_in_configuration_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = Fake(m2=MEASURED)

    class Ready:
        touched = False
        use = staticmethod(fake.use)

        def start(self) -> None: ...

        def restore(self) -> None: ...

    with running(fake_api(fake)) as url:
        monkeypatch.setattr(run, "find_runtime", lambda: (url, "some-model"))
        monkeypatch.setattr(run, "EvalStack", Ready)
        monkeypatch.setattr(run, "RESULTS", tmp_path)
        monkeypatch.setattr(run, "ROOT", tmp_path)
        arguments = ["--only", "AC-M2-16", "term-carryover", "--only", "AC-M2-17", "--workers", "8"]
        monkeypatch.setattr(sys, "argv", ["run", *arguments])
        assert run.main() == 0
    [path] = tmp_path.glob("*.json")
    report = json.loads(path.read_text(encoding="utf-8"))
    assert [entry["id"] for entry in report["criteria"]] == [
        "AC-M2-17",
        "term-carryover",
        "AC-M2-16",
    ]
    assert fake.used == ["m2", "changed"]


def test_unreachable_api_is_a_failed_run(tmp_path: Path) -> None:
    api = ApiClient("http://127.0.0.1:1", "finance-01")
    report = run.evaluate_all(
        lambda user: api,
        "some-model",
        3,
        tmp_path / "one.json",
        use=Fake().use,
        criteria=only("AC-M2-14"),
    )
    assert counts(report) == {"AC-M2-14": (3, 0)}


def test_address_in_an_error_is_not_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 어떤 경로도 없어 problem+json이 아닌 404가 온다.
    with running(Starlette()) as url:
        api = ApiClient(f"{url}/v1?key=not-to-be-written", "finance-01")
        criteria = only("AC-M2-14", "AC-M2-15")
        run.evaluate_all(
            lambda user: api,
            "some-model",
            3,
            tmp_path / "one.json",
            use=Fake().use,
            criteria=criteria,
        )
    written = (tmp_path / "one.json").read_text(encoding="utf-8") + capsys.readouterr().out
    assert "HTTPStatusError" in written
    assert "127.0.0.1" not in written and "not-to-be-written" not in written


@pytest.fixture
def no_runtime(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    failed = subprocess.CompletedProcess([], 1, "", "")
    monkeypatch.setattr(stack, "compose", lambda *_, **__: failed)
    monkeypatch.setattr(stack, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(sys, "argv", ["run"])
    for name in stack.MODEL_VARIABLES:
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


def test_criteria_need_three_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run", "--runs", "2"])
    with pytest.raises(SystemExit):
        run.main()


def test_running_stack_must_keep_its_model_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """모델 설정이 이 셸에 없으면 띄워 둔 것을 건드리지 않는다."""
    calls = []

    def compose(*args: str, **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess([], 0, "127.0.0.1:8000\n", "")

    monkeypatch.setattr(stack, "compose", compose)
    monkeypatch.setattr(stack, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(sys, "argv", ["run"])
    for name in stack.MODEL_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    assert run.main() == 2
    assert "MODEL_BASE_URL, MODEL_NAME, MODEL_API_KEY" in capsys.readouterr().err
    assert all(args[0] in ("exec", "port") for args in calls)


class Broken:
    """구성을 건드린 뒤에 실패하는 평가 구성."""

    touched = False

    def start(self) -> None:
        self.touched = True
        raise stack.CannotRun("gateway를 멈췄다")


def test_says_how_to_go_back_when_it_fails_after_touching_the_stack(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["run"])
    monkeypatch.setattr(run, "find_runtime", lambda: ("http://127.0.0.1:1", "some-model"))
    monkeypatch.setattr(run, "EvalStack", Broken)
    assert run.main() == 2
    error = capsys.readouterr().err
    assert "gateway를 멈췄다" in error and "infra/tools/cloud.sh up" in error


def test_says_nothing_about_going_back_when_nothing_was_touched(
    no_runtime: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run.main() == 2
    assert "평가 구성" not in capsys.readouterr().err
