#!/usr/bin/env python3
"""키트 구조 검사.

에이전트 정의, 작업 파일, ADR, 설정 파일의 형식을 확인한다.
표준 라이브러리만 쓴다.
"""

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors = []
notes = []

STATUSES = {"todo", "doing", "blocked", "done"}
ADR_STATES = ("확정", "임시", "대체됨")
PROJECT_INSTRUCTIONS_LIMIT = 16000


def rel(path):
    return str(Path(path).relative_to(ROOT))


def err(path, msg):
    errors.append(f"{rel(path)}: {msg}")


def read_frontmatter(path):
    """맨 위의 --- 블록을 읽는다. 값은 문자열이거나 [a, b] 형태의 목록이다."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end == -1:
        return None
    data = {}
    for line in text[4:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            err(path, f"frontmatter 줄을 읽을 수 없다: {line!r}")
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if value.startswith("[") and value.endswith("]"):
            data[key.strip()] = [v.strip() for v in value[1:-1].split(",") if v.strip()]
        else:
            data[key.strip()] = value
    return data


def check_required_docs():
    for name in [
        "CLAUDE.md",
        "docs/00-charter.md",
        "docs/01-architecture-baseline.md",
        "docs/02-decision-policy.md",
        "docs/03-workflow.md",
        "docs/04-module-map.md",
    ]:
        if not (ROOT / name).is_file():
            errors.append(f"{name}: 파일이 없다")


def check_agents():
    names = set()
    for path in sorted((ROOT / ".claude" / "agents").glob("*.md")):
        fm = read_frontmatter(path)
        if fm is None:
            err(path, "frontmatter가 없다")
            continue
        name = fm.get("name", "")
        if not isinstance(name, str) or not name:
            err(path, "name이 없다")
            continue
        if name != path.stem:
            err(path, f"name({name})이 파일 이름과 다르다")
        if len(name) > 256 or ":" in name or name.startswith("-"):
            err(path, "name 형식이 맞지 않다")
        if not fm.get("description"):
            err(path, "description이 없다")
        names.add(name)
    if not names:
        errors.append(".claude/agents: 에이전트 정의가 없다")
    return names


def paths_overlap(a, b):
    a, b = a.removeprefix("./"), b.removeprefix("./")
    if a == b:
        return True
    if a.endswith("/") and b.startswith(a):
        return True
    if b.endswith("/") and a.startswith(b):
        return True
    return False


def check_backlog(agent_names):
    tasks = {}
    backlog = ROOT / "docs" / "backlog"
    for path in sorted(backlog.glob("T-*.md")):
        fm = read_frontmatter(path)
        if fm is None:
            err(path, "frontmatter가 없다")
            continue
        missing = [
            k for k in ("id", "title", "role", "status", "depends_on", "owns") if k not in fm
        ]
        if missing:
            err(path, f"빠진 필드: {', '.join(missing)}")
            continue
        tid = fm["id"]
        if not re.fullmatch(r"T-\d{3}", str(tid)):
            err(path, f"id 형식이 맞지 않다: {tid}")
            continue
        if not path.name.startswith(tid + "-"):
            err(path, "파일 이름이 id로 시작하지 않는다")
        if tid in tasks:
            err(path, f"id가 겹친다: {tid}")
            continue
        if fm["role"] not in agent_names:
            err(path, f"role이 .claude/agents에 없다: {fm['role']}")
        if fm["status"] not in STATUSES:
            err(path, f"status 값이 맞지 않다: {fm['status']}")
        if not isinstance(fm["depends_on"], list):
            err(path, "depends_on은 [a, b] 형태의 목록이어야 한다")
            fm["depends_on"] = []
        if not isinstance(fm["owns"], list) or not fm["owns"]:
            err(path, "owns는 비어 있지 않은 [a, b] 형태의 목록이어야 한다")
            fm["owns"] = []
        fm["_path"] = path
        tasks[tid] = fm

    for fm in tasks.values():
        for dep in fm["depends_on"]:
            if dep not in tasks:
                err(fm["_path"], f"depends_on에 없는 작업이 있다: {dep}")

    def ancestors(tid, seen=None):
        seen = set() if seen is None else seen
        for dep in tasks.get(tid, {}).get("depends_on", []):
            if dep in tasks and dep not in seen:
                seen.add(dep)
                ancestors(dep, seen)
        return seen

    for tid, fm in tasks.items():
        if tid in ancestors(tid):
            err(fm["_path"], "depends_on이 순환한다")

    # 끝나지 않은 작업끼리 owns가 겹치면 둘 사이에 순서가 있어야 한다.
    open_ids = [t for t, fm in tasks.items() if fm["status"] != "done"]
    for i, a in enumerate(open_ids):
        for b in open_ids[i + 1 :]:
            clash = [
                (pa, pb)
                for pa in tasks[a]["owns"]
                for pb in tasks[b]["owns"]
                if paths_overlap(pa, pb)
            ]
            if clash and a not in ancestors(b) and b not in ancestors(a):
                pa, pb = clash[0]
                err(
                    tasks[b]["_path"],
                    f"{a}와 owns가 겹친다({pa}, {pb}). depends_on으로 순서를 정해야 한다",
                )
    return tasks


def check_adrs():
    count = 0
    for path in sorted((ROOT / "docs" / "decisions").glob("ADR-*.md")):
        count += 1
        if not re.fullmatch(r"ADR-(\d{4}|T\d{3}-\d{2})-[a-z0-9-]+\.md", path.name):
            err(path, "파일 이름 형식이 맞지 않다")
        match = re.search(r"^- 상태:\s*(.+)$", path.read_text(encoding="utf-8"), flags=re.M)
        if not match:
            err(path, "'- 상태:' 줄이 없다")
            continue
        state = match.group(1).strip()
        if not state.startswith(ADR_STATES):
            err(path, f"상태 값이 맞지 않다: {state}")
        elif state.startswith("임시"):
            notes.append(f"사람 확인 대기(임시): {rel(path)}")
    return count


def check_settings():
    path = ROOT / ".claude" / "settings.json"
    if path.is_file():
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            err(path, f"JSON 형식 오류: {exc}")


def check_prompts():
    path = ROOT / "prompts" / "project-instructions.md"
    if path.is_file():
        size = len(path.read_text(encoding="utf-8"))
        if size > PROJECT_INSTRUCTIONS_LIMIT:
            err(path, f"{size}자다. 프로젝트 지침 한도는 {PROJECT_INSTRUCTIONS_LIMIT}자다")


def check_executables():
    for name in [
        "scripts/check.sh",
        "scripts/team.sh",
        "scripts/code-checks.sh",
        "scripts/check-integration.sh",
        "scripts/fetch-agentgateway.sh",
        ".claude/hooks/task-completed.sh",
    ]:
        path = ROOT / name
        if path.is_file() and not os.access(path, os.X_OK):
            err(path, "실행 권한이 없다")


def main():
    check_required_docs()
    agent_names = check_agents()
    tasks = check_backlog(agent_names)
    adr_count = check_adrs()
    check_settings()
    check_prompts()
    check_executables()

    for note in notes:
        print(note)
    if errors:
        print(f"키트 구조 검사 실패: {len(errors)}건")
        for line in errors:
            print(f"  - {line}")
        return 1
    print(f"키트 구조 검사 통과 (에이전트 {len(agent_names)}, 작업 {len(tasks)}, ADR {adr_count})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
