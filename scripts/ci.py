#!/usr/bin/env python3
"""CI를 병합 직전에 한 번 돌리고, 그 커밋에서 모두 통과했는지 확인한다(ADR-T070-01).

python3 scripts/ci.py run PR번호 커밋      라벨 ci를 붙여 CI를 시작한다
python3 scripts/ci.py verify PR번호 커밋   모두 통과했으면 0, 아니면 1로 끝난다
python3 scripts/ci.py scope                CI가 부른다. 문서만 바꿨는지 적는다
python3 scripts/ci.py part 2/3             check-integration.sh가 부른다. 그 몫의 시험 파일을 고른다

커밋은 검토받은 커밋의 전체 해시다. 표준 라이브러리와 gh만 쓴다.
"""

import json
import re
import subprocess
import sys
from collections.abc import Iterable
from typing import Any

LABEL = "ci"
# main의 규칙 세트가 요구하는 이름은 GATE 하나다. 앞의 작업들의 결과를 모은 것이다.
GATE = "check"
BASIC = "check-basic"
# 둘 다 나눠 함께 돈다. GitHub는 나눈 작업의 이름 뒤에 몫의 번호를 붙인다.
HEAVY = (
    *(f"check-integration ({part})" for part in (1, 2, 3)),
    *(f"e2e ({part})" for part in (1, 2, 3, 4, 5)),
)
# 전체 구성을 띄우는 통합 시험. 혼자 절반 가까이 걸리고 파일 하나가 구성을 함께 써서 따로 돌린다.
COMPOSE_TESTS = "infra/"
REPO = "repos/{owner}/{repo}"

# 통합 시험과 종단 시험이 읽지 않는 문서만 적는다. docs/prd/는 시험이 읽으므로 넣지 않는다.
# 여기에 없는 것은 모두 코드로 본다.
DOC_DIRS = ("docs/", ".claude/", "prompts/")
DOC_FILES = ("CLAUDE.md", "README.md")
READ_BY_TESTS = ("docs/prd/",)


def is_doc(path: str) -> bool:
    if path.startswith(READ_BY_TESTS):
        return False
    return path.startswith(DOC_DIRS) or path in DOC_FILES


def docs_only(paths: Iterable[str]) -> bool:
    """바뀐 파일을 모르면(빈 목록) 문서만 바꾼 것으로 보지 않는다."""
    paths = list(paths)
    return bool(paths) and all(map(is_doc, paths))


def part_of(files: Iterable[str], part: str) -> list[str]:
    """통합 시험의 한 몫. 첫 몫은 COMPOSE_TESTS이고, 나머지 파일은 남은 몫에 돌아가며 든다.

    새 파일도 따로 등록하지 않고 어느 한 몫에 든다. 파일 안에서는 나누지 않는다.
    """
    match = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", part, re.ASCII)
    if not match or int(match[1]) > int(match[2]):
        raise SystemExit(f"몫은 '몫/전체'다(예: 2/3). 받은 값: {part!r}")
    number, total = int(match[1]), int(match[2])
    files = sorted(set(files))
    if total == 1:
        return files
    compose = [file for file in files if file.startswith(COMPOSE_TESTS)]
    if number == 1:
        return compose
    return [file for file in files if file not in compose][number - 2 :: total - 1]


def problems(runs: list[dict[str, Any]], docs: bool) -> list[str]:
    """병합을 막는 것의 목록. 돌지 않은 것, 건너뛴 것, 취소된 것은 통과가 아니다."""
    found = []
    for name in (BASIC, GATE) if docs else (BASIC, *HEAVY, GATE):
        # 다른 라벨을 붙이면 건너뛴 기록이 더 생긴다. 그것이 진짜 결과를 가리지 않게 뺀다.
        ran = [
            run
            for run in runs
            if run["name"] == name
            and run["app"]["slug"] == "github-actions"
            and run["conclusion"] != "skipped"
        ]
        if not ran:
            found.append(f"{name}: 이 커밋에서 돌지 않았다")
            continue
        last = max(ran, key=lambda run: run["id"])
        if last["status"] != "completed":
            found.append(f"{name}: 아직 끝나지 않았다({last['status']})")
        elif last["conclusion"] != "success":
            found.append(f"{name}: {last['conclusion']}")
    return found


def gh(*args: str) -> Any:
    output = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
    if output.returncode:
        raise SystemExit(f"gh api {' '.join(args)} 실패: {output.stderr.strip()}")
    return json.loads(output.stdout) if output.stdout.strip() else None


def pages(path: str, key: str | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for page in range(1, 100):
        body = gh(f"{path}?per_page=100&page={page}")
        batch = body[key] if key else body
        items += batch
        if len(batch) < 100:
            break
    return items


def state(number: str, commit: str) -> tuple[dict[str, Any], list[str]]:
    pull = gh(f"{REPO}/pulls/{number}")
    if pull["head"]["sha"] != commit:
        raise SystemExit(f"PR의 마지막 커밋은 {pull['head']['sha']}이다. 준 커밋과 다르다")
    files = pages(f"{REPO}/pulls/{number}/files")
    paths = [f[key] for f in files for key in ("filename", "previous_filename") if key in f]
    # GitHub는 파일을 3,000개까지만 알려 준다. 다 받지 못했으면 코드로 본다.
    docs = len(files) == pull["changed_files"] and docs_only(paths)
    runs = pages(f"{REPO}/commits/{commit}/check-runs", "check_runs")
    return pull, problems(runs, docs)


def run(number: str, commit: str) -> int:
    pull, found = state(number, commit)
    if not found:
        print("이 커밋에서 이미 모두 통과했다. 다시 돌리지 않는다")
        return 0
    # 앞 작업이 끝나고 다음 작업의 기록이 생기기 전일 수 있어 작업이 아니라 실행을 본다.
    path = f"{REPO}/actions/workflows/check.yml/runs?head_sha={commit}&per_page=100"
    if any(item["status"] != "completed" for item in gh(path)["workflow_runs"]):
        print("이미 돌고 있다. 끝난 뒤 verify로 본다")
        return 0
    if pull["mergeable"] is False:
        raise SystemExit("main과 충돌한다. 충돌이 있으면 CI가 시작되지 않는다")
    # 이미 붙은 라벨을 다시 붙이면 아무 일도 일어나지 않아 떼고 붙인다.
    if any(label["name"] == LABEL for label in pull["labels"]):
        gh("-X", "DELETE", f"{REPO}/issues/{number}/labels/{LABEL}")
    gh(f"{REPO}/issues/{number}/labels", "-f", f"labels[]={LABEL}")
    print("CI를 시작했다. 끝난 뒤 verify로 본다")
    return 0


def verify(number: str, commit: str) -> int:
    _, found = state(number, commit)
    print("\n".join(["병합하지 않는다", *found]) if found else "CI 통과")
    return 1 if found else 0


def scope() -> int:
    """PR을 main에 합친 커밋에서 부른다. 알아내지 못하면 전부 돌린다."""
    diff = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"],
        capture_output=True,
        text=True,
    )
    paths = diff.stdout.split("\0")[:-1] if diff.returncode == 0 else []
    print(f"scope={'docs' if docs_only(paths) else 'all'}")
    return 0


def part(value: str) -> int:
    chosen = part_of(sys.stdin.read().split("\n")[:-1], value)
    if not chosen:  # 인자 없이 부른 pytest는 전부 돌린다
        raise SystemExit(f"{value} 몫에 든 시험이 없다")
    print("\n".join(chosen))
    return 0


def main(args: list[str]) -> int:
    match args:
        case ["part", value]:
            return part(value)
        case ["scope"]:
            return scope()
        case ["run", number, commit]:
            return run(number, commit)
        case ["verify", number, commit]:
            return verify(number, commit)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
