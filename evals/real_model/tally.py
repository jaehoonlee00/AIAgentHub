"""결과 파일 여럿을 기준마다 더해 센다. 모델을 부르지 않고 판정도 다시 하지 않는다(T-068).

실행(저장소 루트에서):
uv run --all-packages python -m evals.real_model.tally <결과 파일>...

여러 묶음으로 나눠 돌린 것을 합쳐 볼 때 쓴다. 세는 것은 마지막 질문의 답과 도구 호출이다. 앞의
질문은 그 질문을 하려고 물은 것이다. 다른 지표의 값을 그 말의 값이라고 답했는지는 세지 못한다.
금액이 있는 답의 원문을 읽는다(--show).
"""

import argparse
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from evals.real_model.criteria import QUERY
from evals.real_model.judge import find_amounts, find_percents

COLUMNS = {
    "counted": "센 실행",
    "unreached": "닿지 못함",
    "failed": "판정 실패",
    "blocked": "막히거나 실패한 조회",
    "metric": "지표의 값을 받은 조회",
    "status": "예산 현황을 받은 조회",
    "widened": "비목군으로 넓힌 조회",
    "amounts": "금액이나 비율이 있는 답",
}


def last_question(attempt: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """마지막 세션의 마지막 질문의 답과, 그 질문에서 불린 도구."""
    session = attempt["sessions"][-1]
    *before, last = session["answers"]
    start = before[-1]["tool_calls"] if before else 0
    return last["answer"] or "", session["tool_calls"][start : last["tool_calls"]]


def result_of(call: dict[str, Any]) -> dict[str, Any]:
    """성공한 호출의 결과. 실패했거나 객체가 아니면 비어 있다."""
    if call["status"] != "ok":
        return {}
    content = json.loads(call["result"])
    return content if isinstance(content, dict) else {}


def count(attempts: Iterable[dict[str, Any]]) -> dict[str, int]:
    """실행들을 센다. 조회의 수는 호출이 아니라 그런 조회가 있는 실행의 수다."""
    counts = dict.fromkeys(COLUMNS, 0)
    for attempt in attempts:
        if attempt["unreached"]:
            counts["unreached"] += 1
            continue
        answer, calls = last_question(attempt)
        queries = [call for call in calls if call["tool"] == QUERY]
        counts["counted"] += 1
        counts["failed"] += not attempt["passed"]
        # 정의에 없는 이름도 호출은 ok다. error는 하네스가 막았거나 호출이 실패한 것이다.
        counts["blocked"] += any(call["status"] == "error" for call in queries)
        counts["metric"] += any(result_of(call).get("status") == "ok" for call in queries)
        counts["status"] += any(
            call["tool"] == "get_budget_status" and result_of(call).get("found") is True
            for call in calls
        )
        counts["widened"] += any(
            call["arguments"].get("expense_scope") == "출장비" for call in queries
        )
        counts["amounts"] += bool(find_amounts(answer) or find_percents(answer))
    return counts


def tally(reports: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """기준의 번호마다 모든 파일의 실행을 잇는다."""
    attempts: dict[str, list[dict[str, Any]]] = {}
    for report in reports:
        for entry in report["criteria"]:
            attempts.setdefault(entry["id"], []).extend(entry["attempts"])
    return attempts


def main() -> None:
    parser = argparse.ArgumentParser(description="결과 파일 여럿을 기준마다 더해 센다")
    parser.add_argument("files", type=Path, nargs="+", metavar="결과 파일")
    parser.add_argument("--show", metavar="번호", help="이 기준의 마지막 답과 조회를 모두 찍는다")
    args = parser.parse_args()
    reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.files]
    attempts = tally(reports)
    if args.show:
        for number, attempt in enumerate(attempts[args.show], 1):
            answer, calls = last_question(attempt)
            print(f"--- {number} {'; '.join(attempt['problems'])}")
            for call in calls:
                given = json.dumps(call["arguments"], ensure_ascii=False)
                print(f"[{call['tool']} {given} {call['status']} {result_of(call).get('status')}]")
            print(answer)
        return
    print(f"모델 호출(어림): {sum(report['model_calls'] for report in reports)}번")
    print(f"| 기준 | {' | '.join(COLUMNS.values())} |")
    print(f"|---|{'---|' * len(COLUMNS)}")
    for name, found in attempts.items():
        print(f"| {name} | {' | '.join(str(value) for value in count(found).values())} |")


if __name__ == "__main__":
    main()
