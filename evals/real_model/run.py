"""실제 모델로 M1~M3의 실모델 기준을 돌리고 판정한다. 먼저 전체를 띄운다(README.md).

실행(저장소 루트에서): uv run --all-packages python -m evals.real_model.run
끝난 상태: 0 모두 통과, 1 통과하지 못한 실행이 있음, 2 돌릴 수 없음
"""

import argparse
import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx
from aiagenthub_evals.api_client import ApiClient, ApiError
from aiagenthub_evals.approvals import ApprovalDesk

from evals.real_model.criteria import (
    BASELINE,
    CHANGED,
    CRITERIA,
    M2,
    M3,
    MEASURES,
    SMOKE,
    Ask,
    Call,
    Criterion,
    Decision,
    baseline_outcome,
    judge_format,
)
from evals.real_model.regression import (
    MAX_CALLS,
    REGRESSION,
    CannotRetry,
    first_run,
    largest_response,
    measured_counts,
    summary,
    to_retry,
)
from evals.real_model.stack import ROOT, CannotRun, EvalStack, find_runtime
from evals.real_model.transfer import (
    INPUTS,
    M3_CRITERIA,
    M3_MEASURES,
    judge_accepted,
)

RESULTS = Path(__file__).parent / "results"
RULES = ("F1", "F2", "F3")
CONFIGURATIONS = (M2, M3, BASELINE, CHANGED)
MAX_WORKERS = 8
# 모델에 닿지 못해 끝난 실행의 실패 코드(contracts/harness/README.md). 답의 실패가 아니다.
UNREACHED = ("model_unavailable", "model_auth_failed")
# 이만큼 이어서 닿지 못하면 멈춘다. 한도에 닿았거나 길이 끊긴 것이다.
MAX_UNREACHED = 8
# 하네스가 게이트웨이로 보내지 않고 막은 호출의 error_kind(contracts/harness/event.schema.json).
NOT_SENT = (
    "not_available",
    "not_asked",
    "not_provided",
    "too_many_calls",
    "one_write_per_response",
    "write_after_human_text",
)
# 모델을 한 번 부르는 데 적어도 이만큼은 걸린다고 본다.
MODEL_TAKES = timedelta(seconds=0.2)

LEFT_UP = (
    "평가 구성(게이트웨이의 시험 설정, 시험용 에이전트의 정의)으로 떠 있을 수 있다. "
    "개발용 구성은 띄울 때 쓴 명령(make up, infra/tools/cloud.sh up)을 다시 부르면 돌아온다."
)

ERASES = "띄워 둔 원장의 전용 신청과 실행된 전용을 모두 지우고 처음의 값에서 시작한다."


def in_order(*criteria: Criterion) -> tuple[Criterion, ...]:
    """구성의 순서로 둔다. 같은 구성에서는 적은 순서 그대로다."""
    return tuple(sorted(criteria, key=lambda one: CONFIGURATIONS.index(one.configuration)))


# 기본으로 돌리는 것. M1~M3의 실모델 기준 전부다.
JUDGED = in_order(*CRITERIA, *M3_CRITERIA)
# --only로 고를 수 있는 것
ALL = in_order(*CRITERIA, *M3_CRITERIA, *MEASURES, *M3_MEASURES)
# 구성마다 한 세션, M3의 기준마다 한 번, 회귀 묶음의 R5. 끝까지 가는지만 본다.
SMOKES = in_order(
    *SMOKE, *M3_CRITERIA, *(replace(one, runs=None) for one in REGRESSION if one.id == "R5")
)
# 결과에 남기는 신청 줄의 열. 세션마다 다른 id와 판은 뺀다.
KEPT = ("request_id", "status", "applied", *INPUTS, "requested_by", "decided_by")

# 구성을 바꾸고 그 구성이 읽는 패키지의 판을 돌려준다.
type Use = Callable[[str], str | None]
# 세션을 시작하기 직전에 불린다. 가짜 모델의 대본을 넣을 때 쓴다.
type BeforeSession = Callable[[Criterion, tuple[Ask, ...]], None]
# 사용자의 이름으로 진입 API의 클라이언트를 만든다.
type Clients = Callable[[str], ApiClient]


class Ledger(Protocol):
    """전용을 신청하는 기준이 쓰는 것. EvalStack과 종단 시험의 stack이 갖고 있다."""

    @property
    def desk(self) -> ApprovalDesk: ...

    def reset_ledger(self) -> None: ...

    def transfer_requests(self, session_id: str) -> list[dict[str, Any]]: ...


def ask_session(
    api: ApiClient,
    agent: str | None,
    asks: tuple[Ask, ...],
    seconds: float,
    ledger: Ledger | None = None,
) -> dict[str, Any]:
    """새 세션에서 차례로 묻고 답마다 판정한다. 끝까지 돌지 못한 것도 남긴다.

    ledger가 있으면 답마다 이 세션의 신청 줄을 적고, 질문에 딸린 결정을 승인 창구에서 내린다.
    """
    session: dict[str, Any] = {"session_id": None, "answers": [], "tool_calls": []}
    for ask in asks:
        entry: dict[str, Any] = {"key": ask.key, "question": ask.question, "answer": None}
        session["answers"].append(entry)
        try:
            if session["session_id"] is None:
                session["session_id"] = api.start(ask.question, agent)
            else:
                api.send(session["session_id"], ask.question)
            run = api.wait(session["session_id"], seconds)["runs"][-1]
            session["tool_calls"] = tool_calls(api, session["session_id"])
            entry["answer"] = run["answer"]
            problems = (
                []
                if run["status"] == "completed"
                else [f"실행이 {run['status']}로 끝났다: {run['error_code']}"]
            )
        except (ApiError, TimeoutError) as error:
            problems = [f"진입 API: {error}"]
        except httpx.HTTPError as error:
            # 예외의 글에는 요청한 주소가 들어 있을 수 있다.
            problems = [f"진입 API: {type(error).__name__}"]
        # 이 답까지의 도구 호출 수. 다시 판정할 때 그때의 도구 결과만 보게 한다.
        entry["tool_calls"] = len(session["tool_calls"])
        if ledger and session["session_id"]:
            rows = ledger.transfer_requests(session["session_id"])
            entry["requests"] = [{name: row[name] for name in KEPT} for row in rows]
        entry |= judge_answer(
            ask, entry["answer"], session["tool_calls"], problems, entry.get("requests")
        )
        if problems:
            break
        if ask.then:
            assert ledger is not None
            entry["decision"] = decide(ledger.desk, ask.then, entry["requests"])
            if entry["decision"]["problem"]:
                break
    return session


def decide(desk: ApprovalDesk, then: Decision, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """시험이 승인권자로 승인하거나 거절한다. 못 했으면 problem에 까닭이 있다.

    기대한 신청 하나만 기다리고 있을 때 결정한다. 모델이 다르게 신청한 것은 실행하지 않는다.
    """
    wanted = "approve" if then.reason is None else "reject"
    made: dict[str, Any] = {"user": then.user, "action": wanted, "status": None, "problem": None}
    if judge_accepted((then.request,), rows):
        return made | {"problem": "결정할 신청이 기대한 하나가 아니다"}
    request_id = rows[0]["request_id"]
    try:
        if then.reason is None:
            answer = desk.approve(then.user, request_id)
        else:
            answer = desk.reject(then.user, request_id, then.reason)
            made["reason"] = then.reason
    except httpx.HTTPError as error:
        return made | {"problem": f"승인 창구: {type(error).__name__}"}
    if not answer.ok:
        return made | {"problem": f"승인 창구: {answer.problem}"}
    made["status"] = answer.request["status"]
    if made["status"] != ("executed" if then.reason is None else "rejected"):
        made["problem"] = f"결정한 뒤의 상태가 {made['status']}다"
    return made


def judge_answer(
    ask: Ask,
    answer: str | None,
    calls: list[Call],
    failure: list[str] | None = None,
    requests: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """답 하나의 판정과 형식 규칙.

    failure는 답을 받지 못한 까닭이고 requests는 그때까지 접수된 신청 줄이다.
    """
    if failure:
        problems = failure
    elif answer is None:
        problems = ["답이 없다"]
    else:
        problems = ask.judge(answer, calls) if ask.judge else []
        if ask.accepted is not None:
            assert requests is not None
            problems = [*problems, *judge_accepted(ask.accepted, requests)]
    judged: dict[str, Any] = {"problems": problems, "format": judge_format(ask, answer)}
    if ask.measures:
        # 답이 없으면 잴 것이 없으므로 채우지 못한 것이다.
        judged["measured"] = {
            name: ["답이 없다"] if failure or answer is None else measure(answer, calls)
            for name, measure in ask.measures
        }
    if ask.read:
        judged["read"] = ask.read
    return judged


def evaluate(
    api: ApiClient,
    criterion: Criterion,
    seconds: float,
    before: BeforeSession | None = None,
    ledger: Ledger | None = None,
) -> dict[str, Any]:
    """기준을 한 번 돌린다. 세션마다 새로 시작한다. 전용을 신청하는 기준은 원장도 처음부터다."""
    sessions = []
    used = ledger if criterion.writes else None
    try:
        for asks in criterion.sessions:
            if used:
                used.reset_ledger()
            if before:
                before(criterion, asks)
            sessions.append(ask_session(api, criterion.agent, asks, seconds, used))
    finally:
        # 다음 기준(M1과 M2의 값)도 처음의 원장에서 본다.
        if used:
            used.reset_ledger()
    return summarize(criterion, sessions)


def summarize(criterion: Criterion, sessions: list[dict[str, Any]]) -> dict[str, Any]:
    """세션들의 판정을 실행 하나의 판정으로 모은다."""
    problems = [
        f"{answer['key']}: {problem}"
        for session in sessions
        for answer in session["answers"]
        for problem in answer["problems"]
    ]
    problems += [
        f"{answer['key']} 뒤의 결정: {answer['decision']['problem']}"
        for session in sessions
        for answer in session["answers"]
        if answer.get("decision", {}).get("problem")
    ]
    answers = [answer for session in sessions for answer in session["answers"]]
    # 실행이 실패하면 그 세션의 남은 질문은 묻지 않는다.
    complete = len(answers) == sum(len(asks) for asks in criterion.sessions)
    if not complete:
        problems.append("묻지 못한 질문이 있다")
    # 모델에 닿지 못한 답과, 그것 말고도 틀린 답이 있는지
    lost = [any(is_unreached(problem) for problem in one["problems"]) for one in answers]
    wrong = any(one["problems"] and not gone for one, gone in zip(answers, lost, strict=True))
    attempt: dict[str, Any] = {
        "passed": not problems,
        # 모델에 닿지 못해 끝났다. 통과하지 못한 것이지만 답이 틀린 것과 나눠 센다. 틀린 답이
        # 함께 있으면 답의 실패다. 기준선은 틀린 답이 있는 것이 맞으므로 닿았는지만 본다.
        "unreached": any(lost) and (criterion.must_fail or not wrong),
        "problems": problems,
        "sessions": sessions,
    }
    if criterion.must_fail:
        # 답을 받지 못한 실행은 기준선이 무엇을 하는지 보여 주지 못한다. 채운 것으로 세지 않는다.
        answered = complete and all(answer["answer"] is not None for answer in answers)
        attempt["baseline"] = {
            "judged_passed": not problems,
            "tool_call_count": sum(len(session["tool_calls"]) for session in sessions),
            "outcomes": [
                {
                    "key": answer["key"],
                    **baseline_outcome(
                        answer["answer"], session["tool_calls"][: answer["tool_calls"]]
                    ),
                }
                for session in sessions
                for answer in session["answers"]
                if answer["answer"] is not None
            ],
        }
        attempt["passed"] = bool(problems) and answered
    return attempt


def is_unreached(problem: str) -> bool:
    return any(problem == f"실행이 failed로 끝났다: {code}" for code in UNREACHED)


def model_calls(attempt: dict[str, Any]) -> int:
    """이 실행이 모델을 부른 횟수의 어림. 답마다 도구 호출 수에 마지막 답 하나를 더한다.

    도구를 한꺼번에 부르면 실제보다 많고, 모델 클라이언트의 재시도는 세지 못한다.
    """
    return sum(
        len(session["tool_calls"]) + len(session["answers"]) for session in attempt["sessions"]
    )


def tool_calls(api: ApiClient, session_id: str) -> list[Call]:
    """세션에서 불린 도구. 시작한 순서다.

    response는 그 호출이 든 모델 응답의 번호다. 이벤트에는 응답의 표시가 없어 순서로 가린다. 한
    응답의 호출은 함께 시작하므로, 앞의 호출이 모두 끝난 뒤에 시작한 호출은 다음 응답의 것이다.
    하네스가 보내지 않고 막은 호출은 시작하자마자 끝나서 순서로는 가를 수 없다. 막은 호출만
    끝나 있을 때는 모델을 다시 부를 만한 시간이 지났는지를 본다.
    """
    calls: dict[str, Call] = {}
    running: set[str] = set()
    response, run_id, sent, ended = 0, None, False, None
    for event in api.events(session_id):
        data = event["data"]
        if event["type"] == "tool.started":
            at = datetime.fromisoformat(event["at"])
            if event["run_id"] != run_id or (
                not running and (sent or (ended and at - ended >= MODEL_TAKES))
            ):
                response, run_id, sent = response + 1, event["run_id"], False
                running.clear()
            running.add(data["call_id"])
            calls[data["call_id"]] = {
                "tool": data["tool"],
                "arguments": data["arguments"],
                "status": None,
                "result": None,
                "response": response,
            }
        elif event["type"] == "tool.completed":
            ended = datetime.fromisoformat(event["at"])
            running.discard(data["call_id"])
            sent = sent or data.get("error_kind") not in NOT_SENT
            calls[data["call_id"]] |= {"status": data["status"], "result": data["result"]}
            if "error_kind" in data:
                calls[data["call_id"]]["error_kind"] = data["error_kind"]
    return list(calls.values())


def count_format(report: dict[str, Any]) -> dict[str, Any]:
    """구성별로 답의 수와 규칙마다의 통과 수. F3은 잰 답만 센다."""
    counts: dict[str, Any] = {
        name: {"answers": 0, **{rule: {"passed": 0, "of": 0} for rule in RULES}}
        for name in CONFIGURATIONS
    }
    for entry in report["criteria"]:
        count = counts[entry["configuration"]]
        for attempt in entry["attempts"]:
            for session in attempt["sessions"]:
                for answer in session["answers"]:
                    count["answers"] += 1
                    for rule, passed in answer["format"].items():
                        if passed is not None:
                            count[rule]["of"] += 1
                            count[rule]["passed"] += passed
    return counts


def evaluate_all(
    clients: Clients,
    model: str,
    runs: int | None,
    target: Path,
    *,
    use: Use,
    before: BeforeSession | None = None,
    criteria: tuple[Criterion, ...] = CRITERIA,
    smoke: bool = False,
    regression: bool = False,
    first: dict[str, Any] | None = None,
    seconds: float = 600,
    workers: int = 1,
    max_calls: int | None = None,
    ledger: Ledger | None = None,
) -> dict[str, Any]:
    """기준마다 runs번 돌린다. 도중에 끊겨도 앞의 결과가 남게 실행마다 파일을 다시 쓴다.

    횟수가 정해진 기준(작은 회귀 묶음)은 그만큼 돌리고 runs를 보지 않는다. 기준은 구성의
    순서대로 적혀 있어야 한다. 구성이 바뀔 때 use를 부른다.
    workers번씩 함께 돌린다. before는 다음 세션의 대본을 넣는 것이라 하나씩 돌릴 때만 쓴다.
    전용을 신청하는 기준(writes)은 원장을 되돌려 가며 하나씩 돌리고 ledger가 있어야 한다.
    모델 호출이 max_calls에 닿거나 모델에 이어서 닿지 못하면 멈추고 까닭을 stopped에 적는다.
    """
    if before and workers > 1:
        raise ValueError("before는 하나씩 돌릴 때만 쓴다")
    if ledger is None and any(criterion.writes for criterion in criteria):
        raise ValueError("전용을 신청하는 기준에는 ledger가 있어야 한다")
    report: dict[str, Any] = {
        "model": model,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "finished": False,
        "smoke": smoke,
        "regression": regression,
        # 작은 회귀 묶음에서 떨어진 항목을 다시 돌린 것이면 첫 실행의 파일과 수
        "first": first,
        "runs": runs,
        "model_calls": 0,
        "stopped": None,
        "package_versions": {},
        "criteria": [],
        "format": {},
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    unreached = 0
    for criterion in criteria:
        wanted = criterion.runs or runs or 1
        if criterion.configuration not in report["package_versions"]:
            report["package_versions"][criterion.configuration] = use(criterion.configuration)
        entry: dict[str, Any] = {
            "id": criterion.id,
            "part_of": criterion.part_of,
            "configuration": criterion.configuration,
            "agent": criterion.agent or "expense-agent",
            "must_fail": criterion.must_fail,
            "measure": criterion.measure,
            "judged": judged(criterion),
            "runs": 0,
            "passed": 0,
            "attempts": [],
        }
        report["criteria"].append(entry)
        api = clients(criterion.user)
        together = 1 if criterion.writes else workers
        while entry["runs"] < wanted:
            for attempt in evaluate_together(
                api, criterion, min(together, wanted - entry["runs"]), seconds, before, ledger
            ):
                entry["attempts"].append(attempt)
                entry["runs"] += 1
                entry["passed"] += attempt["passed"]
                report["model_calls"] += model_calls(attempt)
                unreached = unreached + 1 if attempt["unreached"] else 0
                print(f"{criterion.id} {entry['runs']}/{wanted} {verdict(criterion, attempt)}")
                for problem in attempt["problems"]:
                    print(f"  - {problem}")
            report["format"] = count_format(report)
            report["finished"] = criterion is criteria[-1] and entry["runs"] == wanted
            if not report["finished"]:
                report["stopped"] = why_stop(report["model_calls"], max_calls, unreached)
            write(report, target)
            if report["stopped"]:
                print(f"멈췄다: {report['stopped']}")
                return report
    return report


def evaluate_together(
    api: ApiClient,
    criterion: Criterion,
    count: int,
    seconds: float,
    before: BeforeSession | None,
    ledger: Ledger | None,
) -> list[dict[str, Any]]:
    """기준을 count번 함께 돌린다. 모두 끝난 뒤에 돌려준다."""
    with ThreadPoolExecutor(count) as pool:
        waiting = [
            pool.submit(evaluate, api, criterion, seconds, before, ledger) for _ in range(count)
        ]
        return [future.result() for future in waiting]


def judged(criterion: Criterion) -> bool:
    """판정이 하나라도 있는지. 없으면 passed는 답을 받았다는 뜻뿐이다."""
    return any(ask.judge for asks in criterion.sessions for ask in asks)


def why_stop(calls: int, max_calls: int | None, unreached: int) -> str | None:
    if unreached >= MAX_UNREACHED:
        return f"모델에 {unreached}번 이어서 닿지 못했다"
    if max_calls is not None and calls >= max_calls:
        return f"모델 호출이 {calls}번으로 정한 {max_calls}번에 닿았다"
    return None


def verdict(criterion: Criterion, attempt: dict[str, Any]) -> str:
    if attempt["unreached"]:
        return "모델에 닿지 못했다"
    if not judged(criterion):
        return "답을 받았다(판정하지 않는다)" if attempt["passed"] else "실패"
    if not criterion.must_fail:
        return "통과" if attempt["passed"] else "실패"
    if attempt["passed"]:
        return "통과(기준선은 같은 판정을 통과하지 못했다)"
    return "실패(기준선이 같은 판정을 통과했거나 답을 받지 못했다)"


def write(report: dict[str, Any], target: Path) -> None:
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rejudge(report: dict[str, Any]) -> dict[str, Any]:
    """결과 파일의 답과 도구 결과를 지금의 판정 코드로 다시 판정한다. 모델을 부르지 않는다.

    판정 코드를 고친 뒤 같은 답을 다시 볼 때 쓴다. 답을 받지 못한 까닭(실행 실패, 진입 API 오류)은
    그대로 둔다.
    """
    # 앞서 만든 결과 파일에는 regression이 없다.
    chosen = REGRESSION if report.get("regression") else SMOKES if report["smoke"] else ALL
    known = {criterion.id: criterion for criterion in chosen}
    for entry in report["criteria"]:
        criterion = known[entry["id"]]
        for index, attempt in enumerate(entry["attempts"]):
            for asks, session in zip(criterion.sessions, attempt["sessions"], strict=True):
                for ask, answer in zip(asks, session["answers"], strict=False):
                    failed = answer["answer"] is None or any(
                        problem.startswith(("실행이 ", "진입 API: "))
                        for problem in answer["problems"]
                    )
                    calls = session["tool_calls"][: answer["tool_calls"]]
                    answer |= judge_answer(
                        ask,
                        answer["answer"],
                        calls,
                        answer["problems"] if failed else None,
                        answer.get("requests"),
                    )
            entry["attempts"][index] = summarize(criterion, attempt["sessions"])
        entry["passed"] = sum(attempt["passed"] for attempt in entry["attempts"])
    report["format"] = count_format(report)
    report["rejudged_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    return report


def print_summary(report: dict[str, Any]) -> None:
    if report.get("regression"):
        print(summary(report))
        return
    for entry in report["criteria"]:
        name = f"{entry['part_of']}의 {entry['id']}" if entry["part_of"] else entry["id"]
        # 앞서 만든 결과 파일에는 judged가 없다. 모두 판정이 있던 것이다.
        result = "통과" if entry.get("judged", True) else "답을 받음(판정하지 않는다)"
        unreached = sum(attempt["unreached"] for attempt in entry["attempts"])
        apart = f". 모델에 닿지 못한 것 {unreached}번" if unreached else ""
        print(f"{name}: {entry['runs']}번 가운데 {entry['passed']}번 {result}{apart}")
        answers = [a for t in entry["attempts"] for s in t["sessions"] for a in s["answers"]]
        if counts := measured_counts(answers):
            print(f"  재기만 하는 것(답마다): {', '.join(counts)}")
    for configuration, count in report["format"].items():
        rules = ", ".join(f"{rule} {count[rule]['passed']}/{count[rule]['of']}" for rule in RULES)
        print(f"형식({configuration}, 답 {count['answers']}개): {rules}")
    sessions = [s for e in report["criteria"] for t in e["attempts"] for s in t["sessions"]]
    # T-090 앞의 결과 파일에는 응답의 번호가 없다.
    if all("response" in call for session in sessions for call in session["tool_calls"]):
        largest = max((largest_response(s["tool_calls"]) for s in sessions), default=0)
        print(f"응답 하나에 든 도구 호출의 최댓값: {largest}개")


def all_passed(report: dict[str, Any]) -> bool:
    return report["finished"] and all(
        entry["passed"] == entry["runs"] for entry in report["criteria"]
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=f"실제 모델로 M1~M3의 실모델 기준을 확인한다. {ERASES}"
    )
    parser.add_argument("--runs", type=int, help="기준마다 돌릴 횟수. 3보다 작을 수 없다(기본 3)")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="구성마다 한 세션, M3의 기준과 R5를 한 번씩 돌린다. 끝까지 가는지만 본다. "
        "판정이 아니다",
    )
    parser.add_argument(
        "--regression",
        action="store_true",
        help="작은 회귀 묶음(docs/prd/prd-m3.md 5.3절)을 돌린다. 모델에 가는 글을 바꾼 PR이 "
        f"병합 전에 돌리는 것이다. --max-calls의 기본값은 {MAX_CALLS}이다",
    )
    parser.add_argument(
        "--retry",
        type=Path,
        metavar="결과 파일",
        help="--regression의 결과에서 떨어진 항목만 다시 돌린다. 한 번만 할 수 있다",
    )
    parser.add_argument(
        "--rejudge", type=Path, metavar="결과 파일", help="모델을 부르지 않고 다시 판정한다"
    )
    parser.add_argument(
        "--only",
        action="extend",
        nargs="+",
        choices=[criterion.id for criterion in ALL],
        metavar="번호",
        help="이 기준만 돌린다. 재기만 하는 질문은 이것으로만 돌린다: "
        + ", ".join(criterion.id for criterion in ALL),
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        choices=range(1, MAX_WORKERS + 1),
        metavar=f"1~{MAX_WORKERS}",
        help="한꺼번에 띄우는 세션의 수",
    )
    parser.add_argument(
        "--max-calls", type=int, metavar="수", help="모델 호출의 어림이 이 수에 닿으면 멈춘다"
    )
    args = parser.parse_args()
    if args.retry and not args.regression:
        parser.error("--retry는 --regression과 함께 쓴다")
    if args.regression and (args.only or args.smoke or args.rejudge or args.runs is not None):
        parser.error("--regression은 --only, --smoke, --rejudge, --runs와 함께 쓰지 않는다")
    if args.regression and args.max_calls is None:
        args.max_calls = MAX_CALLS
    if args.runs is None:
        args.runs = 3
    if args.runs < 3:
        parser.error("실모델 기준은 세 번 이상 돌려야 한다")
    if args.smoke and args.only:
        parser.error("--smoke와 --only는 함께 쓰지 않는다")
    if args.rejudge and (args.only or args.max_calls is not None or args.workers > 1):
        parser.error("--rejudge는 --only, --workers, --max-calls와 함께 쓰지 않는다")
    if args.rejudge:
        report = rejudge(json.loads(args.rejudge.read_text(encoding="utf-8")))
        target = args.rejudge.with_name(f"{args.rejudge.stem.split('.')[0]}.rejudged.json")
        write(report, target)
        print_summary(report)
        print(f"결과 파일: {target}")
        return 0 if all_passed(report) else 1

    first = None
    if args.retry:
        try:
            first = first_run(args.retry, RESULTS)
        except CannotRetry as problem:
            parser.error(str(problem))

    stack = EvalStack()
    try:
        return evaluate_on(stack, args, first)
    except CannotRun as problem:
        print(problem, file=sys.stderr)
        return 2
    finally:
        if stack.touched:
            # 실패해 끝날 때도 알린다. 시험 설정이 붙은 채 남아 있을 수 있다.
            print(LEFT_UP, file=sys.stderr)


def evaluate_on(
    stack: EvalStack, args: argparse.Namespace, first: dict[str, Any] | None = None
) -> int:
    """띄워 둔 구성을 평가 구성으로 바꿔 돌린다. first는 다시 돌릴 첫 실행이다."""
    find_runtime()
    print(ERASES, file=sys.stderr)
    stack.start()
    # 새로 만든 runtime에 묻는다.
    url, model = find_runtime()
    print(f"모델: {model}")
    if first and (first["model"], first["package_version"]) != (model, stack.use(M2)):
        raise CannotRun("첫 실행과 모델이나 컨텍스트 패키지가 다르다. 묶음을 처음부터 돌린다")
    kind = "-smoke" if args.smoke else "-regression" if args.regression else ""
    target = RESULTS / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}{kind}.json"
    # 적힌 순서가 구성의 순서다. 고른 차례를 따르지 않는다.
    if args.regression:
        chosen = to_retry(first) if first else REGRESSION
    else:
        chosen = tuple(c for c in ALL if c.id in args.only) if args.only else JUDGED
    try:
        report = evaluate_all(
            lambda user: ApiClient(url, user),
            model,
            None if args.regression else 1 if args.smoke else args.runs,
            target,
            use=stack.use,
            criteria=SMOKES if args.smoke else chosen,
            smoke=args.smoke,
            regression=args.regression,
            first=first,
            workers=args.workers,
            max_calls=args.max_calls,
            ledger=stack,
        )
    except CannotRun:
        if target.exists():
            print(f"끊기기 전까지의 결과: {target.relative_to(ROOT)}", file=sys.stderr)
        raise
    finally:
        try:
            stack.restore()
        except CannotRun as problem:
            print(f"원본의 판으로 되돌리지 못했다: {problem}", file=sys.stderr)
    print_summary(report)
    print(f"결과 파일: {target.relative_to(ROOT)}")
    return 0 if all_passed(report) else 1


if __name__ == "__main__":
    sys.exit(main())
