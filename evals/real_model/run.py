"""실제 모델로 AC-05, AC-11, AC-14를 돌리고 판정한다. 먼저 make up으로 전체를 띄운다.

실행(저장소 루트에서): uv run python -m evals.real_model.run
끝난 상태: 0 모두 통과, 1 통과하지 못한 실행이 있음, 2 돌릴 수 없음
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from aiagenthub_evals.api_client import ApiClient, ApiError

from evals.real_model.judge import Expected, judge_amounts, judge_not_found

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
RESULTS = Path(__file__).parent / "results"
MODEL_VARIABLES = ("MODEL_BASE_URL", "MODEL_NAME", "MODEL_API_KEY")
USER = "finance-01"
MISSING_DEPARTMENT = "영업9팀"

FIRST_QUESTION = (
    "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘. "
    "규정에 어긋난 지출이 있으면 같이 짚어 줘."
)
FOLLOW_UP = "영업2팀은 얼마나 남았어?"
# 부서, 비목, 분기를 모두 넣는다. 빠지면 expense-agent는 조회하지 않고 되묻는다.
MISSING_QUESTION = f"{MISSING_DEPARTMENT} 2026년 4분기 국내출장비 잔액이 얼마야?"

OVERSPENT = (
    Expected("집행", 6_450_000),
    Expected("가용 잔액", -750_000),
    Expected("가장 큰 출장", 2_700_000, ("TR-103", "부산")),
    Expected("규정 초과액", 150_000, ("TR-102", "광주")),
)
REMAINING = (Expected("영업2팀 가용 잔액", 3_900_000),)


class CannotRun(Exception):
    """띄운 것이 없거나 설정이 없어 시작하지 못한다."""


@dataclass(frozen=True)
class Criterion:
    id: str
    questions: tuple[str, ...]  # 한 세션에서 차례로 묻고 마지막 답을 판정한다
    judge: Callable[[str, list[dict[str, Any]]], list[str]]


def ok_results(calls: list[dict[str, Any]]) -> list[str]:
    return [call["result"] for call in calls if call["status"] == "ok"]


def judge_missing(answer: str, calls: list[dict[str, Any]]) -> list[str]:
    problems = judge_not_found(answer)
    # 조회하지 않고 없다고 한 답은 지어낸 것이다.
    if not any(
        call["arguments"].get("department") == MISSING_DEPARTMENT
        and json.loads(result).get("found") is False
        for call in calls
        for result in ok_results([call])
    ):
        problems.append(f"{MISSING_DEPARTMENT}을 조회해 자료가 없다는 결과를 받은 호출이 없다")
    return problems


CRITERIA = (
    Criterion("AC-05", (FIRST_QUESTION,), lambda a, c: judge_amounts(a, OVERSPENT, ok_results(c))),
    Criterion(
        "AC-11",
        (FIRST_QUESTION, FOLLOW_UP),
        lambda a, c: judge_amounts(a, REMAINING, ok_results(c)),
    ),
    Criterion("AC-14", (MISSING_QUESTION,), judge_missing),
)


def evaluate(api: ApiClient, criterion: Criterion, seconds: float) -> dict[str, Any]:
    """새 세션에서 한 번 돌리고 판정한다. 끝까지 돌지 못한 것도 통과하지 못한 실행으로 남긴다."""
    attempt: dict[str, Any] = {
        "passed": False,
        "problems": [],
        "session_id": None,
        "answers": [],
        "tool_calls": [],
    }
    try:
        for question in criterion.questions:
            if attempt["session_id"] is None:
                attempt["session_id"] = api.start(question)
            else:
                api.send(attempt["session_id"], question)
            session = api.wait(attempt["session_id"], seconds)
            run = session["runs"][-1]
            attempt["answers"].append({"question": question, "answer": run["answer"]})
            attempt["tool_calls"] = tool_calls(api, attempt["session_id"])
            if run["status"] != "completed":
                attempt["problems"] = [f"실행이 {run['status']}로 끝났다: {run['error_code']}"]
                return attempt
        attempt["problems"] = criterion.judge(
            attempt["answers"][-1]["answer"], attempt["tool_calls"]
        )
        attempt["passed"] = not attempt["problems"]
    except (ApiError, TimeoutError) as error:
        attempt["problems"] = [f"진입 API: {error}"]
    except httpx.HTTPError as error:
        # 예외의 글에는 요청한 주소가 들어 있을 수 있다.
        attempt["problems"] = [f"진입 API: {type(error).__name__}"]
    return attempt


def tool_calls(api: ApiClient, session_id: str) -> list[dict[str, Any]]:
    """세션에서 불린 도구. 시작한 순서다."""
    calls: dict[str, dict[str, Any]] = {}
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


def evaluate_all(
    api: ApiClient, model: str, runs: int, target: Path, seconds: float = 600
) -> dict[str, Any]:
    """기준마다 runs번 돌린다. 도중에 끊겨도 앞의 결과가 남게 실행마다 파일을 다시 쓴다."""
    report: dict[str, Any] = {
        "model": model,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "finished": False,
        "criteria": [],
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    for criterion in CRITERIA:
        entry: dict[str, Any] = {"id": criterion.id, "runs": 0, "passed": 0, "attempts": []}
        report["criteria"].append(entry)
        for number in range(1, runs + 1):
            attempt = evaluate(api, criterion, seconds)
            entry["attempts"].append(attempt)
            entry["runs"] += 1
            entry["passed"] += attempt["passed"]
            report["finished"] = criterion is CRITERIA[-1] and number == runs
            target.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"{criterion.id} {number}/{runs} {'통과' if attempt['passed'] else '실패'}")
            for problem in attempt["problems"]:
                print(f"  - {problem}")
    return report


def compose(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [ROOT / "infra/tools/compose.sh", *args], capture_output=True, text=True, check=False
    )


def find_runtime() -> tuple[str, str]:
    """떠 있는 runtime의 주소와, 그것이 실제로 쓰는 모델 이름.

    이 셸의 값은 띄울 때와 다를 수 있어 컨테이너에 묻는다. 키와 엔드포인트 주소는 묻지 않는다.
    """
    name = compose("exec", "-T", "runtime", "printenv", "MODEL_NAME")
    port = compose("port", "runtime", "8000")
    if name.returncode == 0 and port.returncode == 0:
        return f"http://{port.stdout.strip()}", name.stdout.strip()
    if missing := missing_variables():
        raise CannotRun(
            f"모델 설정이 없다: {', '.join(missing)}. 셸이나 .env에 넣고 make up으로 띄운다"
        )
    raise CannotRun("runtime이 떠 있지 않다. Docker를 확인하고 make up으로 띄운다")


def missing_variables() -> list[str]:
    """셸과 .env 어디에도 값이 없는 모델 변수의 이름."""
    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.is_file() else ""
    return [
        name
        for name in MODEL_VARIABLES
        # 셸에 있으면 빈 값이어도 .env보다 앞선다.
        if not (
            os.environ[name]
            if name in os.environ
            else re.search(rf"^{name}=[ \t\"']*[^\s\"'#]", text, re.M)
        )
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="실제 모델로 AC-05, AC-11, AC-14를 확인한다")
    parser.add_argument(
        "--runs", type=int, default=3, help="기준마다 돌릴 횟수. 3보다 작을 수 없다"
    )
    parser.add_argument("--api-url", help="runtime을 Compose 밖에서 띄웠을 때 진입 API의 주소")
    parser.add_argument("--model", help="--api-url의 runtime에 준 MODEL_NAME")
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("AC-05는 세 번 이상 돌려야 한다")
    if bool(args.api_url) != bool(args.model):
        parser.error("--api-url과 --model은 함께 준다")
    try:
        url, model = (args.api_url, args.model) if args.api_url else find_runtime()
    except CannotRun as problem:
        print(problem, file=sys.stderr)
        return 2
    print(f"모델: {model}")
    target = RESULTS / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    report = evaluate_all(ApiClient(url, USER), model, args.runs, target)
    for entry in report["criteria"]:
        print(f"{entry['id']}: {entry['runs']}번 가운데 {entry['passed']}번 통과")
    print(f"결과 파일: {target.relative_to(ROOT)}")
    return 0 if all(entry["passed"] == entry["runs"] for entry in report["criteria"]) else 1


if __name__ == "__main__":
    sys.exit(main())
