"""병합 전 CI 확인이 돌지 않은 검사를 통과로 읽지 않는지 확인한다."""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ci.py"
_spec = importlib.util.spec_from_file_location("ci", SCRIPT)
assert _spec and _spec.loader
ci = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci)

WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8"))
ALL = ("check", "check-integration", "e2e")
SHA = "a" * 40


def record(name: str, conclusion: str | None = "success", number: int = 1) -> dict[str, Any]:
    return {
        "id": number,
        "name": name,
        "app": {"slug": "github-actions"},
        "status": "completed" if conclusion else "in_progress",
        "conclusion": conclusion,
    }


def test_all_checks_passed() -> None:
    assert ci.problems([record(name) for name in ALL], docs=False) == []


@pytest.mark.parametrize("missing", ALL)
@pytest.mark.parametrize(
    "conclusion", ["absent", "skipped", "cancelled", "failure", "timed_out", "neutral", None]
)
def test_anything_but_success_blocks_the_merge(missing: str, conclusion: str | None) -> None:
    runs = [record(name) for name in ALL if name != missing]
    if conclusion != "absent":
        runs.append(record(missing, conclusion))
    (found,) = ci.problems(runs, docs=False)
    assert found.startswith(f"{missing}:")


def test_the_latest_run_decides_and_skipped_records_do_not_hide_it() -> None:
    passed = [record(name, number=5) for name in ALL]
    assert ci.problems([*passed, record("e2e", "skipped", 9)], docs=False) == []
    assert ci.problems([*passed, record("e2e", "failure", 3)], docs=False) == []
    assert ci.problems([*passed, record("e2e", "failure", 9)], docs=False)
    assert ci.problems([*passed, record("e2e", "cancelled", 9)], docs=False)


def test_checks_by_other_apps_do_not_count() -> None:
    runs = [record(name) for name in ALL]
    runs[2]["app"] = {"slug": "someone-else"}
    assert ci.problems(runs, docs=False)


def test_docs_need_only_the_basic_check() -> None:
    assert ci.problems([record("check")], docs=True) == []
    assert ci.problems([], docs=True)


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (["docs/backlog/T-001-bootstrap.md", "CLAUDE.md"], True),
        (["docs/backlog/T-001-bootstrap.md", "scripts/ci.py"], False),
        (["docs/prd/prd-m2.md"], False),
        (["contracts/common.md"], False),
        (["packages/agent-defs/expense-agent/AGENTS.md"], False),
        ([".github/workflows/check.yml"], False),
        ([], False),
    ],
)
def test_docs_only(paths: list[str], expected: bool) -> None:
    assert ci.docs_only(paths) is expected


def test_heavy_tests_read_no_document_that_skips_them() -> None:
    """무거운 시험이 읽는 문서가 바뀌면 그 시험이 돌아야 한다."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\0")[:-1]
    read = set()
    for name in listed:
        if name.startswith("scripts/"):  # make check의 도구와 시험. 언제나 돈다
            continue
        text = (ROOT / name).read_text(encoding="utf-8")
        read |= set(re.findall(r"ROOT\s*/\s*[\"']([^\"']+)[\"']", text))
    assert "docs/prd/prd-m2.md" in read
    assert [path for path in read if ci.is_doc(path)] == []


def git(folder: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *identity, *args], cwd=folder, check=True, capture_output=True)


@pytest.mark.parametrize(
    ("changed", "expected"), [("docs/메모.md", "docs"), ("services/a.py", "all")]
)
def test_scope_reads_what_the_pull_request_changes(
    tmp_path: Path, changed: str, expected: str
) -> None:
    """main이 그사이 바꾼 것은 세지 않고, 앞 커밋에서 바꾼 것은 센다."""

    def commit(name: str) -> None:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-m", name)

    git(tmp_path, "init", "-b", "main")
    commit("start")
    git(tmp_path, "checkout", "-b", "work")
    commit(changed)
    commit("docs/last.md")
    git(tmp_path, "checkout", "main")
    commit("services/by_main.py")
    git(tmp_path, "merge", "--no-ff", "-m", "merge", "work")
    output = subprocess.run(
        [sys.executable, SCRIPT, "scope"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout
    assert output == f"scope={expected}\n"


def test_scope_outside_a_merge_runs_everything(tmp_path: Path) -> None:
    output = subprocess.run(
        [sys.executable, SCRIPT, "scope"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout
    assert output == "scope=all\n"


class GitHub:
    """gh api의 자리에 두고, 바꾸는 호출을 적는다."""

    def __init__(self, files: list[str], runs: list[dict[str, Any]], **pull: Any) -> None:
        self.files, self.runs = files, runs
        self.pull = {
            "head": {"sha": SHA},
            "changed_files": len(files),
            "mergeable": True,
            "labels": [],
        } | pull
        self.writes: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> Any:
        path = args[0].split("?")[0]
        if len(args) == 1 and path.endswith("/pulls/7"):
            return self.pull
        if len(args) == 1 and path.endswith("/pulls/7/files"):
            return [{"filename": name} for name in self.files]
        if len(args) == 1 and path.endswith(f"/commits/{SHA}/check-runs"):
            return {"check_runs": self.runs}
        self.writes.append(args)
        return None


def call(monkeypatch: pytest.MonkeyPatch, github: GitHub, command: str, sha: str = SHA) -> int:
    monkeypatch.setattr(ci, "gh", github)
    return ci.main([command, "7", sha])


def test_verify(monkeypatch: pytest.MonkeyPatch) -> None:
    passed = [record(name) for name in ALL]
    assert call(monkeypatch, GitHub(["services/a.py"], passed), "verify") == 0
    assert call(monkeypatch, GitHub(["services/a.py"], passed[:1]), "verify") == 1
    assert call(monkeypatch, GitHub(["docs/a.md"], passed[:1]), "verify") == 0
    # 바뀐 파일을 다 받지 못했으면 문서만 바꾼 것으로 보지 않는다.
    assert call(monkeypatch, GitHub(["docs/a.md"], passed[:1], changed_files=2), "verify") == 1
    with pytest.raises(SystemExit, match="다르다"):
        call(monkeypatch, GitHub(["services/a.py"], passed), "verify", "b" * 40)


def test_run_labels_only_when_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    code = ["services/a.py"]
    fresh = GitHub(code, [])
    assert call(monkeypatch, fresh, "run") == 0
    assert [write[-1] for write in fresh.writes] == ["labels[]=ci"]

    failed = GitHub(code, [record("check", "failure")], labels=[{"name": "ci"}])
    assert call(monkeypatch, failed, "run") == 0
    assert [write[1] for write in failed.writes] == ["DELETE", "-f"]

    for runs in ([record(name) for name in ALL], [record("check", None)]):
        github = GitHub(code, runs)
        assert call(monkeypatch, github, "run") == 0
        assert github.writes == []

    conflict = GitHub(code, [], mergeable=False)
    with pytest.raises(SystemExit, match="충돌"):
        call(monkeypatch, conflict, "run")
    assert conflict.writes == []


def test_workflow_matches_the_script() -> None:
    """확인하는 이름과 도는 작업이 어긋나면 아무것도 병합하지 못하거나 덜 확인한다."""
    jobs = WORKFLOW["jobs"]
    assert tuple(jobs) == ALL == (ci.CHECK, *ci.HEAVY)
    assert WORKFLOW[True] == {
        "pull_request": {"types": ["labeled"]}
    }  # YAML 1.1은 on을 참으로 읽는다
    assert jobs["check"]["if"] == f"github.event.label.name == '{ci.LABEL}'"
    for name in ci.HEAVY:
        assert jobs[name]["needs"] == "check"
        assert jobs[name]["if"] == "needs.check.outputs.scope != 'docs'"
    for name in ALL:
        assert {"run": f"make {name}", "name": f"make {name}"} in jobs[name]["steps"]
