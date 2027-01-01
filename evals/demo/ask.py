"""시연의 질문을 번호나 이름으로 보내고 이벤트를 보여 준다. 쓰는 법은 docs/prd/의 시연 절차에 있다.

    python -m evals.demo.ask Q1 Q2 Q3    # M2. 한 세션에서 차례로 묻는다
    python -m evals.demo.ask --changed Q8 Q8-2    # "잔액"의 뜻을 바꾼 뒤의 대본으로 묻는다
    python -m evals.demo.ask --user fin-kim 조회 신청    # M3. 전용 신청
    python -m evals.demo.ask --user fin-kim --session <세션 ID> 결과    # 그 세션에 이어서 묻는다
    python -m evals.demo.ask --token-file <파일> 조회 신청    # 단계 2. 로그인한 사람으로 묻는다

질문의 글은 docs/prd/prd-m2.md 4.7절과 docs/prd/prd-m3.md 4.1절의 것이고, 아래 MORE의 둘은 이
시연에만 있다. 가짜 모델(evals/demo/fake-model.yaml)로 띄웠으면 그 질문들의 대본을 먼저 넣는다.
가짜 모델의 답은 정해 둔 글이라 정의를 바꾸거나 원장이 바뀌어도 그대로다. 부르는 도구가 판에 따라
달라지는 질문은 Q8-2뿐이다. 뜻을 바꾼 뒤에는 --changed를 준다. 실제 모델에는 대본이 없으므로 이
옵션이 하는 일이 없다.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aiagenthub_evals import scenarios, scenarios_m3
from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.scenarios_m3 import requesting, transfer
from aiagenthub_evals.secret import Secret

from evals.demo.show import event_lines

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "infra/tools"
FAKE_MODEL_URL = "http://fake-model:9201/v1"
# PRD 4.6절의 한도와 AC-M3-06의 자기 승인을 대화로 보이는 질문. 글과 가짜 모델의 차례다.
MORE = {
    "한도 넘는 신청": (
        "영업2팀 2026년 4분기 국내출장비에서 영업3팀으로 3,000,001원을 전용 신청해 줘.",
        requesting(
            transfer("영업3팀", 3_000_001),
            answer="건당 한도를 넘어 신청하지 못했습니다. 접수되지 않았습니다.",
        ),
    ),
    "책임자의 신청": (
        "영업1팀 2026년 4분기 해외출장비에서 영업3팀으로 400,000원을 전용 신청해 줘.",
        requesting(
            transfer("영업3팀", 400_000, from_department="영업1팀", expense_item="해외출장비"),
            answer="전용 신청이 접수됐습니다. 승인을 기다리고 있고 아직 실행되지 않았습니다.",
        ),
    ),
}
QUESTIONS = {
    **scenarios.QUESTIONS,
    **scenarios_m3.QUESTIONS,
    **{name: question for name, (question, _) in MORE.items()},
}
WRITE_SCRIPT = """
import json, sys
from aiagenthub_evals.fake_model import FakeModel
FakeModel("http://127.0.0.1:9201").write_script(json.load(sys.stdin))
"""


def compose(stage2: bool) -> list[str]:
    """띄워 둔 구성을 부르는 명령. 가짜 모델까지 든다."""
    script = TOOLS / ("stage2.sh" if stage2 else "compose.sh")
    return [str(script), "-f", "evals/demo/fake-model.yaml"]


def login_from(path: Path) -> Callable[[str], Secret]:
    """infra/tools/login.py가 적은 토큰. 부를 때마다 읽어, 다시 로그인한 것이 바로 쓰인다."""

    def read(_user: str) -> Secret:
        try:
            return Secret(path.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            raise SystemExit("토큰 파일을 읽을 수 없다") from None

    return read


def uses_fake_model(stage2: bool) -> bool:
    """떠 있는 runtime이 가짜 모델을 부르는지. 셸의 값은 띄울 때와 다를 수 있다."""
    command = [*compose(stage2), "exec", "-T", "runtime", "printenv", "MODEL_BASE_URL"]
    found = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if found.returncode != 0:
        raise SystemExit(f"runtime에 묻지 못했다. 띄워 두었는지 본다\n{found.stderr[-1000:]}")
    return found.stdout.strip() == FAKE_MODEL_URL


def turn(name: str, changed: bool = False) -> dict[str, Any]:
    """질문 하나에 가짜 모델이 하는 일."""
    if name in MORE:
        return MORE[name][1]
    if name in scenarios_m3.TURNS:
        return scenarios_m3.TURNS[name]
    [found] = scenarios.conversation(name, changed=changed)["turns"]
    return found


def asked_before(events: list[dict[str, Any]]) -> list[str]:
    """이 세션에서 이미 물은 질문의 이름. 가짜 모델은 대화의 처음부터 든 대본이 있어야 한다."""
    names = {question: name for name, question in QUESTIONS.items()}
    texts = [event["data"]["text"] for event in events if event["type"] == "message.user"]
    if unknown := [text for text in texts if text not in names]:
        raise SystemExit(f"이 명령으로 보내지 않은 질문이 든 세션이다: {unknown[0]}")
    return [names[text] for text in texts]


def write_script(names: list[str], changed: bool = False, stage2: bool = False) -> None:
    command = [*compose(stage2), "exec", "-T", "fake-model", "python", "-c", WRITE_SCRIPT]
    script = json.dumps({"turns": [turn(name, changed) for name in names]})
    subprocess.run(command, input=script, text=True, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", nargs="+", choices=list(QUESTIONS), metavar="질문")
    parser.add_argument("--user", default="finance-01", help="묻는 사람(단계 1의 시험용 신원)")
    parser.add_argument(
        "--token-file", type=Path, help="로그인 토큰의 파일. 주면 단계 2의 구성에 묻는다"
    )
    parser.add_argument("--session", default="", help="새 세션 대신 이 세션에 이어서 묻는다")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--changed", action="store_true", help='"잔액"의 뜻을 바꾼 판의 대본을 넣는다(가짜 모델)'
    )
    options = parser.parse_args()

    stage2 = options.token_file is not None
    login = login_from(options.token_file) if stage2 else None
    api = ApiClient(options.api_url, options.user, login)
    session_id = options.session
    earlier = list(api.events(session_id)) if session_id else []
    seen = earlier[-1]["seq"] if earlier else 0
    if uses_fake_model(stage2):
        write_script([*asked_before(earlier), *options.questions], options.changed, stage2)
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
