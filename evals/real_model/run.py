"""실제 모델로 M2의 실모델 기준을 세 구성에서 돌리고 판정한다. 먼저 전체를 띄운다(README.md).

실행(저장소 루트에서): uv run --all-packages python -m evals.real_model.run
끝난 상태: 0 모두 통과, 1 통과하지 못한 실행이 있음, 2 돌릴 수 없음
"""

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from aiagenthub_evals.api_client import ApiClient, ApiError

from evals.real_model.criteria import (
    BASELINE,
    CHANGED,
    CRITERIA,
    M2,
    SMOKE,
    Ask,
    Call,
    Criterion,
    baseline_outcome,
    judge_format,
)
from evals.real_model.stack import ROOT, CannotRun, EvalStack, find_runtime

RESULTS = Path(__file__).parent / "results"
USER = "finance-01"
RULES = ("F1", "F2", "F3")
CONFIGURATIONS = (M2, BASELINE, CHANGED)

LEFT_UP = (
    "평가 구성(게이트웨이의 시험 설정, 시험용 에이전트의 정의)으로 떠 있을 수 있다. "
    "개발용 구성은 띄울 때 쓴 명령(make up, infra/tools/cloud.sh up)을 다시 부르면 돌아온다."
)

# 구성을 바꾸고 그 구성이 읽는 패키지의 판을 돌려준다.
type Use = Callable[[str], str | None]
# 세션을 시작하기 직전에 불린다. 가짜 모델의 대본을 넣을 때 쓴다.
type BeforeSession = Callable[[Criterion, tuple[Ask, ...]], None]


def ask_session(
    api: ApiClient, agent: str | None, asks: tuple[Ask, ...], seconds: float
) -> dict[str, Any]:
    """새 세션에서 차례로 묻고 답마다 판정한다. 끝까지 돌지 못한 것도 남긴다."""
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
        entry |= judge_answer(ask, entry["answer"], session["tool_calls"], problems)
        if problems:
            break
    return session


def judge_answer(
    ask: Ask, answer: str | None, calls: list[Call], failure: list[str] | None = None
) -> dict[str, Any]:
    """답 하나의 판정과 형식 규칙. failure는 답을 받지 못한 까닭이다."""
    if failure:
        problems = failure
    elif answer is None:
        problems = ["답이 없다"]
    else:
        problems = ask.judge(answer, calls) if ask.judge else []
    judged: dict[str, Any] = {"problems": problems, "format": judge_format(ask, answer)}
    if ask.read:
        judged["read"] = ask.read
    return judged


def evaluate(
    api: ApiClient, criterion: Criterion, seconds: float, before: BeforeSession | None = None
) -> dict[str, Any]:
    """기준을 한 번 돌린다. 세션마다 새로 시작한다."""
    sessions = []
    for asks in criterion.sessions:
        if before:
            before(criterion, asks)
        sessions.append(ask_session(api, criterion.agent, asks, seconds))
    return summarize(criterion, sessions)


def summarize(criterion: Criterion, sessions: list[dict[str, Any]]) -> dict[str, Any]:
    """세션들의 판정을 실행 하나의 판정으로 모은다."""
    problems = [
        f"{answer['key']}: {problem}"
        for session in sessions
        for answer in session["answers"]
        for problem in answer["problems"]
    ]
    answers = [answer for session in sessions for answer in session["answers"]]
    # 실행이 실패하면 그 세션의 남은 질문은 묻지 않는다.
    complete = len(answers) == sum(len(asks) for asks in criterion.sessions)
    if not complete:
        problems.append("묻지 못한 질문이 있다")
    attempt: dict[str, Any] = {"passed": not problems, "problems": problems, "sessions": sessions}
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


def tool_calls(api: ApiClient, session_id: str) -> list[Call]:
    """세션에서 불린 도구. 시작한 순서다."""
    calls: dict[str, Call] = {}
    for event in api.events(session_id):
        data = event["data"]
        if event["type"] == "tool.started":
            calls[data["call_id"]] = {
                "tool": data["tool"],
                "arguments": data["arguments"],
                "status": None,
                "result": None,
            }
        elif event["type"] == "tool.completed":
            calls[data["call_id"]] |= {"status": data["status"], "result": data["result"]}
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
    api: ApiClient,
    model: str,
    runs: int,
    target: Path,
    *,
    use: Use,
    before: BeforeSession | None = None,
    criteria: tuple[Criterion, ...] = CRITERIA,
    smoke: bool = False,
    seconds: float = 600,
) -> dict[str, Any]:
    """기준마다 runs번 돌린다. 도중에 끊겨도 앞의 결과가 남게 실행마다 파일을 다시 쓴다.

    기준은 구성의 순서대로 적혀 있어야 한다. 구성이 바뀔 때 use를 부른다.
    """
    report: dict[str, Any] = {
        "model": model,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "finished": False,
        "smoke": smoke,
        "runs": runs,
        "package_versions": {},
        "criteria": [],
        "format": {},
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    for criterion in criteria:
        if criterion.configuration not in report["package_versions"]:
            report["package_versions"][criterion.configuration] = use(criterion.configuration)
        entry: dict[str, Any] = {
            "id": criterion.id,
            "part_of": criterion.part_of,
            "configuration": criterion.configuration,
            "agent": criterion.agent or "expense-agent",
            "must_fail": criterion.must_fail,
            "runs": 0,
            "passed": 0,
            "attempts": [],
        }
        report["criteria"].append(entry)
        for number in range(1, runs + 1):
            attempt = evaluate(api, criterion, seconds, before)
            entry["attempts"].append(attempt)
            entry["runs"] += 1
            entry["passed"] += attempt["passed"]
            report["format"] = count_format(report)
            report["finished"] = criterion is criteria[-1] and number == runs
            write(report, target)
            print(f"{criterion.id} {number}/{runs} {verdict(criterion, attempt)}")
            for problem in attempt["problems"]:
                print(f"  - {problem}")
    return report


def verdict(criterion: Criterion, attempt: dict[str, Any]) -> str:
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
    known = {criterion.id: criterion for criterion in (SMOKE if report["smoke"] else CRITERIA)}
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
                        ask, answer["answer"], calls, answer["problems"] if failed else None
                    )
            entry["attempts"][index] = summarize(criterion, attempt["sessions"])
        entry["passed"] = sum(attempt["passed"] for attempt in entry["attempts"])
    report["format"] = count_format(report)
    report["rejudged_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    return report


def print_summary(report: dict[str, Any]) -> None:
    for entry in report["criteria"]:
        name = f"{entry['part_of']}의 {entry['id']}" if entry["part_of"] else entry["id"]
        print(f"{name}: {entry['runs']}번 가운데 {entry['passed']}번 통과")
    for configuration, count in report["format"].items():
        rules = ", ".join(f"{rule} {count[rule]['passed']}/{count[rule]['of']}" for rule in RULES)
        print(f"형식({configuration}, 답 {count['answers']}개): {rules}")


def all_passed(report: dict[str, Any]) -> bool:
    return report["finished"] and all(
        entry["passed"] == entry["runs"] for entry in report["criteria"]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="실제 모델로 M2의 실모델 기준을 확인한다")
    parser.add_argument(
        "--runs", type=int, default=3, help="기준마다 돌릴 횟수. 3보다 작을 수 없다"
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="구성마다 한 세션만 한 번 돌린다. 끝까지 가는지만 본다. 판정이 아니다",
    )
    parser.add_argument(
        "--rejudge", type=Path, metavar="결과 파일", help="모델을 부르지 않고 다시 판정한다"
    )
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("실모델 기준은 세 번 이상 돌려야 한다")
    if args.rejudge:
        report = rejudge(json.loads(args.rejudge.read_text(encoding="utf-8")))
        target = args.rejudge.with_name(f"{args.rejudge.stem.split('.')[0]}.rejudged.json")
        write(report, target)
        print_summary(report)
        print(f"결과 파일: {target}")
        return 0 if all_passed(report) else 1

    stack = EvalStack()
    try:
        return evaluate_on(stack, args.smoke, args.runs)
    except CannotRun as problem:
        print(problem, file=sys.stderr)
        return 2
    finally:
        if stack.touched:
            # 실패해 끝날 때도 알린다. 시험 설정이 붙은 채 남아 있을 수 있다.
            print(LEFT_UP, file=sys.stderr)


def evaluate_on(stack: EvalStack, smoke: bool, runs: int) -> int:
    """띄워 둔 구성을 평가 구성으로 바꿔 돌린다."""
    find_runtime()
    stack.start()
    # 새로 만든 runtime에 묻는다.
    url, model = find_runtime()
    print(f"모델: {model}")
    target = RESULTS / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}{'-smoke' if smoke else ''}.json"
    try:
        report = evaluate_all(
            ApiClient(url, USER),
            model,
            1 if smoke else runs,
            target,
            use=stack.use,
            criteria=SMOKE if smoke else CRITERIA,
            smoke=smoke,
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
