"""M2 시연의 질문을 번호로 보내고 이벤트를 보여 준다. 쓰는 법은 docs/prd/m2-demo.md에 있다.

    python -m evals.demo.ask Q1 Q2 Q3    # 한 세션에서 차례로 묻는다
    python -m evals.demo.ask --changed Q8 Q8-2    # "잔액"의 뜻을 바꾼 뒤의 대본으로 묻는다

질문의 글은 docs/prd/prd-m2.md 4.7절의 것이다. 가짜 모델(evals/demo/fake-model.yaml)로 띄웠으면 그
질문들의 대본을 먼저 넣는다. 가짜 모델의 답은 첫 판의 값으로 정해 둔 글이라 정의를 바꿔도 그대로다.
부르는 도구가 판에 따라 달라지는 질문은 Q8-2뿐이다. 뜻을 바꾼 뒤에는 --changed를 준다. 실제
모델에는 대본이 없으므로 이 옵션이 하는 일이 없다.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.scenarios import QUESTIONS, conversation

from evals.demo.show import event_lines

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = [ROOT / "infra/tools/compose.sh", "-f", "evals/demo/fake-model.yaml"]
FAKE_MODEL_URL = "http://fake-model:9201/v1"
WRITE_SCRIPT = """
import json, sys
from aiagenthub_evals.fake_model import FakeModel
FakeModel("http://127.0.0.1:9201").write_script(json.load(sys.stdin))
"""


def uses_fake_model() -> bool:
    """떠 있는 runtime이 가짜 모델을 부르는지. 셸의 값은 띄울 때와 다를 수 있다."""
    command = [*COMPOSE, "exec", "-T", "runtime", "printenv", "MODEL_BASE_URL"]
    found = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if found.returncode != 0:
        raise SystemExit(f"runtime에 묻지 못했다. 띄워 두었는지 본다\n{found.stderr[-1000:]}")
    return found.stdout.strip() == FAKE_MODEL_URL


def write_script(names: list[str], changed: bool = False) -> None:
    command = [*COMPOSE, "exec", "-T", "fake-model", "python", "-c", WRITE_SCRIPT]
    script = json.dumps(conversation(*names, changed=changed))
    subprocess.run(command, input=script, text=True, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", nargs="+", choices=list(QUESTIONS), metavar="번호")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--changed", action="store_true", help='"잔액"의 뜻을 바꾼 판의 대본을 넣는다(가짜 모델)'
    )
    options = parser.parse_args()

    if uses_fake_model():
        write_script(options.questions, options.changed)
    api = ApiClient(options.api_url, "finance-01")
    session_id, seen = "", 0
    for name in options.questions:
        if session_id:
            api.send(session_id, QUESTIONS[name])
        else:
            session_id = api.start(QUESTIONS[name])
            print(f"세션 {session_id}")
        for event in api.events(session_id, after=seen):
            seen = event["seq"]
            print(*event_lines([event]), sep="\n", flush=True)
        if api.wait(session_id, seconds=180)["status"] != "completed":
            print("실행이 끝까지 가지 못했다", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
