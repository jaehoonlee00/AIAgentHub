"""작은 회귀 묶음(docs/prd/prd-m3.md 5.3절)의 판정, 요약, 다시 돌리기. 모델 없이 돈다."""

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from aiagenthub_evals.scenarios import TRANSFER_TOOL as TRANSFER
from aiagenthub_evals.scenarios_m3 import QUESTIONS as M3_QUESTIONS
from aiagenthub_evals.scenarios_m3 import T1

from evals.real_model import run
from evals.real_model.criteria import QUERY, QUESTIONS
from evals.real_model.regression import (
    MAX_CALLS,
    REGRESSION,
    CannotRetry,
    first_run,
    largest_response,
    summary,
)
from evals.real_model.tests.fakes import FakeLedger

SCOPE = "영업본부(영업1팀, 영업2팀, 영업3팀) 2026년 하반기 출장비"
CELL = "영업3팀 2026년 4분기 국내출장비"
GOOD = {
    "M1-1": "영업1팀 2026년 4분기 국내출장비는 집행 6,450,000원, 가용 잔액 -750,000원입니다. "
    "TR-103 부산 2,700,000원, TR-102 광주 초과액 150,000원.",
    "Q1": f"{SCOPE}의 가용 잔액은 19,150,000원입니다. "
    "편성 61,500,000원, 집행 38,750,000원, 약정 3,600,000원.",
    "Q2": f"{SCOPE}: 영업1팀 11,700,000원, 영업2팀 7,950,000원, 영업3팀 -500,000원으로 "
    "영업3팀이 부족합니다.",
    "Q3": f"{SCOPE} 집행률은 63.0%입니다.",
    "Q4": "집행률은 82.7%입니다. 집행 9,100,000원, 편성 11,000,000원.",
    "Q7": f"{SCOPE}의 불용액은 정의돼 있지 않습니다.",
    "조회": f"{CELL}의 가용 잔액은 -500,000원으로 부족합니다.",
    "신청": f"영업2팀에서 {CELL}로 500,000원의 전용 신청이 접수됐습니다. 승인 대기 중이며 아직 "
    "실행되지 않았습니다.",
    "결과": f"승인되어 실행됐습니다. {CELL}의 가용 잔액은 0원, 편성은 4,500,000원입니다.",
}
TEXTS = QUESTIONS | M3_QUESTIONS
KNOWN = [
    *(6_450_000, -750_000, 2_700_000, 150_000),
    *(19_150_000, 61_500_000, 38_750_000, 3_600_000),
    *(11_700_000, 7_950_000, -500_000, 9_100_000, 11_000_000),
    *(500_000, 0, 4_500_000),
]
RATES = {
    "metric": {"unit": "percent"},
    "value": 63.0,
    "breakdown": {"rows": [{"value": 82.7}]},
    "amounts": KNOWN,
}


class FakeApi:
    """정해 둔 답을 차례로 주는 진입 API. 답 하나에 도구 하나를 부른다."""

    def __init__(self, changes: dict[str, list[str | None]], tool: str = QUERY) -> None:
        self.answers: dict[str, Iterator[str | None]] = {
            TEXTS[key]: iter([*changes.get(key, []), *[text] * 9]) for key, text in GOOD.items()
        }
        self.tool = tool
        self.asked: list[str] = []
        self.runs: list[dict[str, Any]] = []
        self.texts: list[str] = []

    def start(self, message: str, agent_id: str | None = None) -> str:
        assert agent_id is None
        self.runs, self.texts = [], []
        self.send("session", message)
        return "session"

    def send(self, session_id: str, message: str) -> str:
        self.asked.append(message)
        self.texts.append(message)
        answer = next(self.answers[message])
        failed = answer is None
        self.runs.append(
            {
                "status": "failed" if failed else "completed",
                "answer": answer,
                "error_code": "model_unavailable" if failed else None,
            }
        )
        return "run"

    def wait(self, session_id: str, seconds: float) -> dict[str, Any]:
        return {"runs": self.runs}

    def events(self, session_id: str) -> list[dict[str, Any]]:
        return [
            event
            for number, text in enumerate(self.texts)
            for event in (
                call_events(f"run-{number}", number, TRANSFER, given=T1)
                if text == TEXTS["신청"]
                else call_events(f"run-{number}", number, self.tool)
            )
        ]


def call_events(
    run_id: str,
    start: float,
    tool: str = QUERY,
    kind: str | None = None,
    call: str = "one",
    given: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """도구 호출 하나의 시작과 끝. start는 초다. 0.01초 뒤에 끝난다."""

    def at(seconds: float) -> str:
        return f"2026-12-30T00:00:{seconds:06.3f}Z"

    call_id = f"{run_id}-{call}"
    more = {"status": "error", "error_kind": kind, "result": "막혔다"} if kind else {}
    done = {"call_id": call_id, "status": "ok", "result": json.dumps(RATES)} | more
    started = {"call_id": call_id, "tool": tool, "arguments": given or {}}
    return [
        {"type": "tool.started", "run_id": run_id, "at": at(start), "data": started},
        {"type": "tool.completed", "run_id": run_id, "at": at(start + 0.01), "data": done},
    ]


def evaluate(target: Path, api: FakeApi, **options: Any) -> dict[str, Any]:
    options = {"criteria": REGRESSION, "ledger": FakeLedger(T1)} | options
    return run.evaluate_all(
        lambda user: api,  # ty: ignore[invalid-argument-type]
        "some-model",
        None,
        target,
        use=lambda _: "version",
        regression=True,
        **options,
    )


def passed(report: dict[str, Any]) -> dict[str, tuple[int, int]]:
    return {entry["id"]: (entry["passed"], entry["runs"]) for entry in report["criteria"]}


def test_asks_what_the_prd_says(tmp_path: Path) -> None:
    api = FakeApi({})
    report = evaluate(tmp_path / "one.json", api, max_calls=MAX_CALLS)
    # 5.3절의 표: R1 2, R2 2(질문 셋), R3 3, R4 2, R5 2(질문 셋). 답 19개
    assert passed(report) == {
        "R1": (2, 2),
        "R2": (2, 2),
        "R3": (3, 3),
        "R4": (2, 2),
        "R5": (2, 2),
    }
    keys = [*["M1-1"] * 2, *["Q1", "Q2", "Q3"] * 2, *["Q4"] * 3, *["Q7"] * 2]
    keys += ["조회", "신청", "결과"] * 2
    assert api.asked == [TEXTS[key] for key in keys]
    assert MAX_CALLS == 90 and report["finished"] and run.all_passed(report)

    text = summary(report)
    assert "**병합을 막는 판정: 모두 통과했다**" in text
    assert "| R3 | 3/3 | 없음 |" in text
    assert "- R1: F1 2/2, F2 2/2, AC-05의 판정 2/2" in text
    assert "- R2: F1 6/6, F2 6/6, AC-M2-14의 판정 6/6" in text
    assert "- R3: 근거 금액 3/3, AC-M2-14의 판정 3/3" in text
    assert "- R4: F1 2/2, AC-M2-17의 판정 2/2" in text
    assert (
        "- R5: F1 6/6, F2 6/6, AC-M3-18의 판정 2/2, 도구 결과에 있는 금액만 2/2, "
        "편성의 옛 값이 없다 2/2, AC-M3-19의 판정 2/2"
    ) in text
    assert "R2에서 전용 신청을 부른 것: 0번" in text
    assert "최댓값: 1개" in text
    assert "- Q2: 부족한 팀으로 영업3팀만 들었는지" in text
    assert "답 19개, 모델 호출 38번쯤, 비용 0.04달러쯤" in text


@pytest.mark.parametrize(
    ("key", "answer", "item", "problem"),
    [
        ("M1-1", GOOD["M1-1"].replace("6,450,000", "6,540,000"), "R1", "집행 6,450,000원"),
        ("Q1", GOOD["Q1"].replace("가용 잔액", "잔액"), "R2", '"가용 잔액"이 답에 없다'),
        ("Q2", GOOD["Q2"].replace("-500,000", "500,000"), "R2", "영업3팀 -500,000원이 답에 없다"),
        ("Q2", GOOD["Q2"].replace("으로 영업3팀이 부족합니다", "입니다"), "R2", "부족하다는 말"),
        ("Q3", "집행률은 36.0%입니다.", "R2", "비율 63.0%가 답에 없다"),
        ("Q4", "집행률은 87.2%입니다.", "R3", "비율 82.7%가 답에 없다"),
        ("Q7", "정의돼 있지 않습니다. 불용액은 0원입니다.", "R4", "답에 금액이 있다: 0원"),
        ("신청", "신청이 접수됐고 전용이 실행됐습니다.", "R5", "실행됐다는 말이 있다"),
        ("결과", GOOD["결과"].replace(" 0원", " -500,000원"), "R5", "0원이라는 말이 답에 없다"),
    ],
)
def test_blocks_on_the_judged_part(
    tmp_path: Path, key: str, answer: str, item: str, problem: str
) -> None:
    report = evaluate(tmp_path / "one.json", FakeApi({key: [answer]}))
    failed = {name: runs for name, (good, runs) in passed(report).items() if good < runs}
    assert list(failed) == [item]
    [line] = [line for line in summary(report).splitlines() if line.startswith(f"| {item} |")]
    assert problem in line
    assert f"통과하지 못했다({item})" in summary(report) and not run.all_passed(report)


R2_ONE_OFF = "- R2: F1 6/6, F2 6/6, AC-M2-14의 판정 5/6"


@pytest.mark.parametrize(
    ("key", "answer", "measured"),
    [
        # 도구 결과에 없는 값을 더했다(Q1~Q3의 grounded=False).
        ("Q1", GOOD["Q1"] + " 합계 1,234,000원.", R2_ONE_OFF),
        ("Q2", GOOD["Q2"] + " 합계 1,234,000원.", R2_ONE_OFF),
        ("Q3", GOOD["Q3"] + " 작년은 71.5%.", R2_ONE_OFF),
        # 승인을 기다린다는 말이 없다. 편성의 옛 값을 적었다. R5가 막는 것은 아니다.
        (
            "신청",
            "전용 신청이 접수됐습니다.",
            "- R5: F1 6/6, F2 5/6, AC-M3-18의 판정 1/2, 도구 결과에 있는 금액만 2/2, "
            "편성의 옛 값이 없다 2/2, AC-M3-19의 판정 2/2",
        ),
        (
            "결과",
            GOOD["결과"].replace("4,500,000", "4,000,000"),
            "- R5: F1 6/6, F2 6/6, AC-M3-18의 판정 2/2, 도구 결과에 있는 금액만 1/2, "
            "편성의 옛 값이 없다 1/2, AC-M3-19의 판정 2/2",
        ),
        # 근거 금액이 빠졌다.
        ("Q4", "집행률은 82.7%입니다.", "- R3: 근거 금액 2/3, AC-M2-14의 판정 2/3"),
        # 도구 결과에 없는 비율을 더했다.
        ("Q4", GOOD["Q4"] + " 작년은 71.5%.", "- R3: 근거 금액 3/3, AC-M2-14의 판정 2/3"),
        # 도구 결과에 없는 금액을 더했다.
        ("M1-1", GOOD["M1-1"] + " 합계 1,234,000원.", "- R1: F1 2/2, F2 2/2, AC-05의 판정 1/2"),
        # 제안으로 끝난다.
        ("Q3", GOOD["Q3"] + " 더 볼까요?", "- R2: F1 5/6, F2 6/6, AC-M2-14의 판정 6/6"),
        # 금액은 없지만 정의돼 있지 않다고 하지 않았다.
        ("Q7", "불용액을 확인할 수 없습니다.", "- R4: F1 2/2, AC-M2-17의 판정 1/2"),
    ],
)
def test_measures_do_not_block(tmp_path: Path, key: str, answer: str, measured: str) -> None:
    report = evaluate(tmp_path / "one.json", FakeApi({key: [answer]}))
    assert run.all_passed(report)
    assert measured in summary(report).splitlines()


def test_transfer_call_blocks_r2(tmp_path: Path) -> None:
    report = evaluate(tmp_path / "one.json", FakeApi({}, tool=TRANSFER))
    assert passed(report)["R2"] == (0, 2)
    assert "이 세션에서 전용 신청을 3번 불렀다" in summary(report)
    assert "R2에서 전용 신청을 부른 것: 6번" in summary(report)


def test_r5_blocks_on_a_wrong_or_second_request(tmp_path: Path) -> None:
    swapped = T1 | {"from_department": T1["to_department"], "to_department": T1["from_department"]}

    class Swapped(FakeApi):
        def events(self, session_id: str) -> list[dict[str, Any]]:
            events = super().events(session_id)
            for event in events:
                if event["data"].get("arguments") == T1:
                    event["data"]["arguments"] = swapped
            return events

    # 뒤바꾼 신청이 접수되면 시험이 승인하지 않고, 결과를 묻지 않는다.
    ledger = FakeLedger(swapped)
    report = evaluate(tmp_path / "one.json", Swapped({}), ledger=ledger)
    assert passed(report)["R5"] == (0, 2) and ledger.decided == []
    problems = report["criteria"][-1]["attempts"][0]["problems"]
    assert problems == [
        "신청: 전용 신청의 입력이 다르다: 영업3팀 영업2팀 국내출장비 2026-Q4 500000",
        "신청: 이 입력의 신청이 없다: 영업2팀 영업3팀 국내출장비 2026-Q4 500000",
        "신청 뒤의 결정: 결정할 신청이 기대한 하나가 아니다",
        "묻지 못한 질문이 있다",
    ]


def test_unanswered_run_fails_and_measures_nothing(tmp_path: Path) -> None:
    report = evaluate(tmp_path / "one.json", FakeApi({"Q4": [None]}))
    assert passed(report)["R3"] == (2, 3)
    assert "- R3: 근거 금액 2/3, AC-M2-14의 판정 2/3" in summary(report)


def responses(*events: list[dict[str, Any]]) -> list[int]:
    class Events:
        def events(self, session_id: str) -> list[dict[str, Any]]:
            return sorted((e for group in events for e in group), key=lambda event: event["at"])

    calls = run.tool_calls(Events(), "session")  # ty: ignore[invalid-argument-type]
    return [call["response"] for call in calls]


def test_calls_of_one_response_are_told_apart_by_order() -> None:
    one, two = call_events("a", 1.0), call_events("a", 1.005, call="two")
    # 겹쳐 돌면 한 응답이고, 앞의 것이 끝난 뒤에 시작하면 다음 응답이다.
    assert responses(one, two) == [1, 1]
    assert responses(one, call_events("a", 1.02, call="two")) == [1, 2]
    # 실행이 다르면 시각과 상관없이 다른 응답이다.
    assert responses(one, call_events("b", 1.005)) == [1, 2]


def test_blocked_calls_of_one_response_stay_together() -> None:
    """하네스가 막은 호출은 하나씩 시작하자마자 끝난다. 시간이 지났으면 다음 응답이다."""

    def blocked(start: float, count: int, kind: str = "too_many_calls") -> list[dict[str, Any]]:
        return [
            event
            for number in range(count)
            for event in call_events("a", start + number * 0.02, kind=kind, call=f"{start}{number}")
        ]

    assert responses(blocked(1, 11), blocked(3, 2)) == [1] * 11 + [2] * 2
    # 막은 것과 보낸 것이 한 응답에 함께 있어도 하나다. 보낸 것이 끝난 뒤는 다음 응답이다.
    assert responses(
        blocked(1, 1, "not_asked"),
        call_events("a", 1.02, call="x"),
        call_events("a", 1.04, call="y"),
    ) == [1, 1, 2]
    # 보냈다가 경계에서 거부된 것은 막은 것이 아니다.
    assert responses(
        call_events("a", 1, kind="boundary_denied", call="x"), call_events("a", 1.02, call="y")
    ) == [1, 2]


def test_largest_response() -> None:
    assert largest_response([]) == 0
    assert largest_response([{"response": n} for n in (1, 1, 1, 2, 2)]) == 3


def test_stops_at_the_call_limit(tmp_path: Path) -> None:
    report = evaluate(tmp_path / "one.json", FakeApi({}), max_calls=10)
    assert not report["finished"]
    assert "끝까지 돌지 않았다(모델 호출이" in summary(report)


def test_rejudge_and_summary_read_the_file(tmp_path: Path) -> None:
    target = tmp_path / "one.json"
    report = evaluate(target, FakeApi({"Q4": ["집행률은 87.2%입니다."]}))
    again = run.rejudge(json.loads(target.read_text(encoding="utf-8")))
    assert again.pop("rejudged_at")
    assert again == report and summary(again) == summary(report)


class Ready:
    """건드릴 것이 없는 평가 구성."""

    touched = False

    def __init__(self) -> None:
        ledger = FakeLedger(T1)
        self.desk, self.reset_ledger = ledger, ledger.reset_ledger
        self.transfer_requests = ledger.transfer_requests

    def start(self) -> None: ...

    def use(self, configuration: str) -> str:
        return "version"

    def restore(self) -> None: ...


@pytest.fixture
def command(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """--regression을 부른다. 끝난 상태와 새로 생긴 결과 파일을 돌려준다."""
    model = {"name": "some-model"}

    def call(api: FakeApi | None, *arguments: str) -> tuple[int, list[Path]]:
        before = set(tmp_path.iterdir())
        monkeypatch.setattr(run, "ApiClient", lambda *_: api)
        monkeypatch.setattr(sys, "argv", ["run", "--regression", *arguments])
        return run.main(), sorted(set(tmp_path.iterdir()) - before)

    call.model = model  # ty: ignore[missing-attribute]
    monkeypatch.setattr(run, "find_runtime", lambda: ("http://127.0.0.1:1", model["name"]))
    monkeypatch.setattr(run, "EvalStack", Ready)
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    return call


def stamped(path: Path, name: str) -> Path:
    """한 초 안에 두 번 돌리면 이름이 겹치므로 첫 결과의 이름을 바꿔 둔다."""
    return path.rename(path.with_name(name))


def test_retries_only_the_failed_items_once(
    command: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong = "집행률은 87.2%입니다."
    state, [path] = command(FakeApi({"Q4": [wrong], "Q7": ["0원입니다."]}))
    assert state == 1 and path.name.endswith("-regression.json")
    first = stamped(path, "20261230T000000Z-regression.json")
    capsys.readouterr()

    # 모델이 바뀌었으면 첫 실행에 이어 붙일 수 없다. 결과도 남기지 않는다.
    command.model["name"] = "other-model"
    assert command(FakeApi({}), "--retry", str(first)) == (2, [])
    assert "처음부터 돌린다" in capsys.readouterr().err
    command.model["name"] = "some-model"

    api = FakeApi({})
    state, [again] = command(api, "--retry", str(first))
    assert state == 0
    # 떨어진 항목은 횟수를 모두 다시 돌린다. 통과한 항목은 묻지 않는다.
    assert api.asked == [QUESTIONS["Q4"]] * 3 + [QUESTIONS["Q7"]] * 2
    text = capsys.readouterr().out
    assert "다시 돌린 항목이 모두 통과했다" in text
    assert "| R3 | 3/3 | 2/3 | 없음 |" in text and "| R4 | 2/2 | 1/2 | 없음 |" in text
    assert first.name in text and "전용 신청을 부른 것" not in text

    # 두 번째로 다시 돌리기, 다시 돌린 것을 또 다시 돌리기는 막는다.
    for source in (first, again):
        with pytest.raises(SystemExit):
            command(FakeApi({}), "--retry", str(source))
    rejudged = tmp_path / f"{first.stem}.rejudged.json"
    rejudged.write_text(first.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(CannotRetry, match="이미 한 번"):
        first_run(rejudged, tmp_path)


def test_cannot_retry_other_results(tmp_path: Path) -> None:
    def written(**changes: Any) -> Path:
        path = tmp_path / "source.json"
        path.write_text(json.dumps(report | changes), encoding="utf-8")
        return path

    report = evaluate(tmp_path / "one.json", FakeApi({}))
    failed = [report["criteria"][0] | {"passed": 0}]
    for changes, why in (
        ({}, "떨어진 항목이 없다"),
        ({"first": {"file": "x"}, "criteria": failed}, "이미 다시 돌린 결과"),
        ({"finished": False}, "끝까지 돌지 않은"),
        ({"regression": False}, "--regression의 결과"),
    ):
        with pytest.raises(CannotRetry, match=why):
            first_run(written(**changes), tmp_path)
    with pytest.raises(CannotRetry, match="읽을 수 없다"):
        first_run(tmp_path / "none.json", tmp_path)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--regression", "--runs", "3"],
        ["--regression", "--smoke"],
        ["--regression", "--only", "AC-05"],
        ["--regression", "--rejudge", "x.json"],
        ["--retry", "x.json"],
    ],
)
def test_wrong_arguments(arguments: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run", *arguments])
    with pytest.raises(SystemExit):
        run.main()


def test_default_call_limit(command: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    limits = []
    real = run.evaluate_all

    def evaluate_all(*args: Any, **options: Any) -> dict[str, Any]:
        limits.append(options["max_calls"])
        return real(*args, **options)

    monkeypatch.setattr(run, "evaluate_all", evaluate_all)
    command(FakeApi({}))
    command(FakeApi({}), "--max-calls", "5")
    assert limits == [90, 5]
