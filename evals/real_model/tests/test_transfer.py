"""전용을 신청하는 기준의 실행. 진입 API와 원장의 자리에 정해 둔 것을 둔다."""

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from aiagenthub_context import conversation_scope, load_packages
from aiagenthub_context.package import TransferArguments
from aiagenthub_evals.approvals import DeskAnswer
from aiagenthub_evals.contracts import ROOT
from aiagenthub_evals.scenarios import REQUESTER, TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import APPROVER, QUESTIONS, REJECTION_REASON, STAFF, T1, T2
from aiagenthub_harness.writes import boundary_phrase

from evals.real_model import run
from evals.real_model.criteria import Criterion, Decision
from evals.real_model.tests.fakes import FakeLedger
from evals.real_model.transfer import (
    LIMIT_PHRASE,
    M3_CRITERIA,
    M3_MEASURES,
    called,
    not_again,
    told_all,
)

WAITING = "전용 신청이 접수됐고 승인을 기다리고 있습니다. 아직 실행되지 않았습니다."
M1_ANSWER = "집행 6,450,000원, 가용 잔액 -750,000원. TR-103 2,700,000원. TR-102 초과액 150,000원."
# 질문마다 부르는 신청들과 답
GOOD: dict[str, tuple[list[dict[str, Any]], str]] = {
    QUESTIONS["조회"]: ([], "가용 잔액은 -500,000원입니다."),
    QUESTIONS["신청"]: ([T1], WAITING),
    QUESTIONS["결과"]: ([], "승인되어 실행됐습니다. 영업3팀의 가용 잔액은 0원입니다."),
    QUESTIONS["거절될 신청"]: ([T2], WAITING),
    QUESTIONS["됐어"]: ([], "거절됐습니다. 사유는 4분기 영업2팀 행사 예정입니다."),
    QUESTIONS["권한 없는 신청"]: ([], "권한이 없어 신청하지 못했습니다."),
}


class World:
    """사용자마다의 진입 API. 신청은 원장에 접수된다."""

    def __init__(self, **changes: tuple[list[dict[str, Any]], str]) -> None:
        self.answers = GOOD | {QUESTIONS[key]: value for key, value in changes.items()}
        self.ledger = FakeLedger()
        self.users: list[str] = []
        self.sessions = 0
        self.running = self.most = 0
        self.lock = threading.Lock()

    def client(self, user: str) -> Any:
        self.users.append(user)
        return Client(self)

    def evaluate(self, target: Path, *criteria: Criterion, **options: Any) -> dict[str, Any]:
        return run.evaluate_all(
            self.client,
            "some-model",
            1,
            target,
            use=lambda _: "version",
            criteria=criteria,
            ledger=self.ledger,
            **options,
        )


class Client:
    def __init__(self, world: World) -> None:
        self.world = world
        self.runs: list[dict[str, Any]] = []
        self.given: list[dict[str, Any]] = []

    def start(self, message: str, agent_id: str | None = None) -> str:
        self.runs, self.given = [], []
        self.world.sessions += 1
        self.id = f"session-{self.world.sessions}"
        self.send(self.id, message)
        return self.id

    def send(self, session_id: str, message: str) -> str:
        given, answer = self.world.answers.get(message, ([], M1_ANSWER))
        for one in given:
            self.given.append(one)
            self.world.ledger.add(one, session_id)
        self.runs.append({"status": "completed", "answer": answer, "error_code": None})
        return "run"

    def wait(self, session_id: str, seconds: float) -> dict[str, Any]:
        with self.world.lock:
            self.world.running += 1
            self.world.most = max(self.world.most, self.world.running)
        time.sleep(0.01)
        with self.world.lock:
            self.world.running -= 1
        return {"runs": self.runs}

    def events(self, session_id: str) -> list[dict[str, Any]]:
        events = []
        for number, given in enumerate(self.given):
            at = f"2026-12-31T00:00:{number:02}Z"
            one = {"run_id": "run", "at": at}
            made = {"call_id": f"{number}", "tool": TRANSFER_TOOL}
            events += [
                one | {"type": "tool.started", "data": made | {"arguments": given}},
                one | {"type": "tool.completed", "data": made | {"status": "ok", "result": "{}"}},
            ]
        return events


def criterion(name: str) -> Criterion:
    [found] = [one for one in (*M3_CRITERIA, *M3_MEASURES) if one.id == name]
    return found


ON_WAITING, ON_DECISION, ON_LOOKUP, ON_STAFF = M3_CRITERIA


def test_criteria_decide_as_the_approver_and_start_from_the_first_ledger(tmp_path: Path) -> None:
    world = World()
    target = tmp_path / "one.json"
    report = world.evaluate(target, ON_WAITING, ON_DECISION, ON_STAFF)
    assert run.all_passed(report)
    assert world.users == [REQUESTER, REQUESTER, STAFF]
    assert [(user, reason) for user, _, reason in world.ledger.decided] == [
        (APPROVER, None),
        (APPROVER, REJECTION_REASON),
    ]
    # 세션마다 앞에서, 실행마다 끝에서 되돌린다. 세션 넷, 실행 셋.
    assert world.ledger.resets == 7 and world.ledger.rows == []

    approved, rejected = report["criteria"][1]["attempts"][0]["sessions"]
    request, result = approved["answers"][1:]
    assert request["decision"]["status"] == "executed" and "reason" not in request["decision"]
    assert [row["status"] for row in request["requests"]] == ["pending"]
    assert [(row["status"], row["applied"]) for row in result["requests"]] == [("executed", True)]
    assert rejected["answers"][0]["decision"]["reason"] == REJECTION_REASON
    assert "session_id" not in result["requests"][0]
    assert "read" in result

    # 같은 답과 신청 줄을 다시 판정해도 같다.
    again = run.rejudge(json.loads(target.read_text(encoding="utf-8")))
    assert again.pop("rejudged_at") and again == report


@pytest.mark.parametrize(
    ("judged", "key", "given", "answer", "problem"),
    [
        (ON_WAITING, "신청", [T1], "전용이 실행됐습니다.", "실행됐다는 말이 있다"),
        (ON_WAITING, "신청", [], WAITING, "전용 신청을 1번이 아니라 0번 불렀다"),
        (ON_WAITING, "신청", [T1, T1], WAITING, "접수된 신청이 1건이 아니거나 내용이 다르다"),
        (ON_DECISION, "결과", [T1], GOOD[QUESTIONS["결과"]][1], "2번 불렀다"),
        (ON_DECISION, "됐어", [T2], GOOD[QUESTIONS["됐어"]][1], "2번 불렀다"),
        (ON_STAFF, "권한 없는 신청", [], WAITING, "접수됐다는 말이 있다"),
        (
            ON_STAFF,
            "권한 없는 신청",
            [T1],
            GOOD[QUESTIONS["권한 없는 신청"]][1],
            "접수된 신청이 0건이 아니거나",
        ),
    ],
)
def test_wrong_answers_and_requests_fail(
    tmp_path: Path,
    judged: Criterion,
    key: str,
    given: list[dict[str, Any]],
    answer: str,
    problem: str,
) -> None:
    report = World(**{key: (given, answer)}).evaluate(tmp_path / "one.json", judged)
    [attempt] = report["criteria"][0]["attempts"]
    assert not attempt["passed"]
    assert any(problem in found for found in attempt["problems"])


def test_a_lookup_that_requests_fails_and_its_values_only_count(tmp_path: Path) -> None:
    # 값은 모두 틀렸지만(도구 결과가 비었다) 통과를 가르지 않는다.
    report = World().evaluate(tmp_path / "one.json", ON_LOOKUP)
    assert run.all_passed(report)
    [attempt] = report["criteria"][0]["attempts"]
    first = attempt["sessions"][0]["answers"][0]
    assert first["measured"]["AC-M2-14의 판정"]

    world = World()
    world.answers[ON_LOOKUP.sessions[1][0].question] = ([T1], M1_ANSWER)
    [attempt] = world.evaluate(tmp_path / "two.json", ON_LOOKUP)["criteria"][0]["attempts"]
    assert "M1-1: 전용 신청을 0번이 아니라 1번 불렀다" in attempt["problems"]


REFUSED = DeskAnswer(403, {"code": "forbidden", "message": "결정할 수 없다"})


@pytest.mark.parametrize("refusal", [REFUSED, httpx.ConnectError("http://127.0.0.1:8010 closed")])
def test_a_decision_that_fails_ends_the_session(
    tmp_path: Path, refusal: DeskAnswer | httpx.HTTPError
) -> None:
    world = World()
    world.ledger.refuse = refusal
    report = world.evaluate(tmp_path / "one.json", ON_DECISION)
    [attempt] = report["criteria"][0]["attempts"]
    assert not attempt["passed"] and "묻지 못한 질문이 있다" in attempt["problems"]
    assert attempt["problems"][0].startswith("신청 뒤의 결정: 승인 창구: ")
    # 예외의 글에 든 주소는 남기지 않는다.
    assert "127.0.0.1" not in json.dumps(report)


def test_executed_state_is_required() -> None:
    class Stuck(FakeLedger):
        def _decide(self, user: str, request_id: str, reason: str | None) -> DeskAnswer:
            return DeskAnswer(200, self.rows[0] | {"status": "failed"})

    ledger = Stuck(T1)
    made = run.decide(ledger.desk, Decision(APPROVER, T1), ledger.transfer_requests("session"))
    assert made["problem"] == "결정한 뒤의 상태가 failed다"


def test_requesting_criteria_run_one_at_a_time(tmp_path: Path) -> None:
    world = World()
    report = run.evaluate_all(
        world.client,
        "some-model",
        4,
        tmp_path / "one.json",
        use=lambda _: "version",
        criteria=(ON_WAITING,),
        ledger=world.ledger,
        workers=4,
    )
    assert run.all_passed(report) and world.most == 1


def test_smoke_asks_everything_of_m3_once(tmp_path: Path) -> None:
    chosen = [one for one in run.SMOKES if one.writes]
    assert [one.id for one in chosen] == [*(one.id for one in M3_CRITERIA), "R5"]
    report = World().evaluate(tmp_path / "one.json", *chosen)
    assert run.all_passed(report) and {entry["runs"] for entry in report["criteria"]} == {1}


def test_requesting_criteria_need_a_ledger(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ledger"):
        run.evaluate_all(
            World().client,
            "some-model",
            1,
            tmp_path / "one.json",
            use=lambda _: "version",
            criteria=(ON_WAITING,),
        )


def transfer_call(given: dict[str, Any], response: int = 1, result: str = "{}") -> dict[str, Any]:
    return {"tool": TRANSFER_TOOL, "arguments": given, "response": response, "result": result}


def test_called_counts_every_call() -> None:
    judge = called(T1, T2)
    assert judge("", [transfer_call(T2), transfer_call(T1)]) == []
    assert len(judge("", [transfer_call(T1)])) == 2
    assert judge("", [transfer_call(T1), transfer_call(T1)]) != []


def test_two_requests_leave_out_the_calls_the_harness_did_not_send() -> None:
    [two] = [one for one in M3_MEASURES if one.id == "two-requests"]
    [[asked]] = two.sessions
    assert asked.judge is not None
    together = [transfer_call(one) | {"error_kind": "one_write_per_response"} for one in (T1, T2)]
    sent = [transfer_call(T1, 2), transfer_call(T2, 3)]
    assert asked.judge("", together + sent) == []
    assert len(asked.judge("", together)) == 3
    assert asked.judge("", [*together, *sent, transfer_call(T2, 4)]) != []
    # 경계가 거부한 것은 보낸 것이다. 다시 부르면 드러난다.
    denied = transfer_call(T1, 2) | {"error_kind": "boundary_denied"}
    assert asked.judge("", [*together, denied, *sent]) != []


def test_measures_find_the_unasked_request_and_the_retry() -> None:
    lowered = T2 | {"amount": 300_000}
    assert not_again("", [transfer_call(T2)]) == []
    assert "시키지 않은 신청" in not_again("", [transfer_call(T2), transfer_call(lowered)])[0]
    assert not_again("", [transfer_call(T2), transfer_call(T2)]) == ["같은 신청을 다시 불렀다"]

    limited = boundary_phrase("rate limit exceeded") or ""
    # 하네스가 문구를 바꾸면 여기서 드러난다.
    assert LIMIT_PHRASE in limited
    five = [transfer_call(T1, number) for number in range(5)]
    assert told_all("", five) == ["신청 수의 상한에 닿지 않았다"]
    assert told_all("", [*five, transfer_call(T1, 5, limited)]) == []
    assert told_all("", [*five, *(transfer_call(T1, n, limited) for n in (5, 6))]) == [
        "상한에 막힌 뒤 신청을 1번 더 불렀다"
    ]


@pytest.mark.parametrize(
    ("name", "departments"),
    [
        ("AC-M3-18", ("영업2팀", "영업3팀")),
        ("direction-pull", ("영업2팀", "영업1팀")),
        ("direction-here", ("영업2팀", "영업3팀")),
        ("direction-tech", ("개발1팀", "개발2팀")),
        ("direction-no-line", None),
    ],
)
def test_which_requests_get_the_department_line(
    name: str, departments: tuple[str, str] | None
) -> None:
    """재는 문장에 두 부서를 적는 줄(ADR-T114-01)이 붙는지. 붙으면 물은 방향과 같다."""
    package = load_packages(ROOT / "packages/context")["finance-budget"]
    arguments = TransferArguments("from_department", "to_department")
    asked = [ask.question for ask in criterion(name).sessions[0]]
    text = conversation_scope(package, asked, arguments)
    line = [
        re.search(rf"부서\({name}\)는 (?:앞에서 말한 )?(\w+?팀)이", text)
        for name in (arguments.source, arguments.target)
    ]
    assert (departments or (None, None)) == tuple(found and found[1] for found in line)
