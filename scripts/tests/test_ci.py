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
INTEGRATION = ("check-integration (1)", "check-integration (2)", "check-integration (3)")
E2E = ("e2e (1)", "e2e (2)", "e2e (3)", "e2e (4)", "e2e (5)")
ALL = ("check-basic", *INTEGRATION, *E2E, "check")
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
    # 통째로 건너뛰면 몫의 번호가 붙지 않는다
    for skipped in ("e2e", "check-integration", "e2e (2)"):
        assert ci.problems([*passed, record(skipped, "skipped", 9)], docs=False) == []
    assert ci.problems([*passed, record("e2e (2)", "failure", 3)], docs=False) == []
    assert ci.problems([*passed, record("e2e (2)", "failure", 9)], docs=False)
    assert ci.problems([*passed, record("e2e (2)", "cancelled", 9)], docs=False)


def test_checks_by_other_apps_do_not_count() -> None:
    runs = [record(name) for name in ALL]
    runs[-1]["app"] = {"slug": "someone-else"}
    assert ci.problems(runs, docs=False)


def test_docs_need_only_the_basic_check() -> None:
    passed = [record("check-basic"), record("check")]
    assert ci.problems(passed, docs=True) == []
    assert ci.problems(passed[:1], docs=True)
    assert ci.problems(passed[1:], docs=True)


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


FILES = [
    "db/tests/test_a.py",
    "infra/tests/test_b.py",
    "infra/tests/test_c.py",
    "services/api/tests/test_a.py",
    "services/new/tests/test_d.py",
    "services/new/tests/test_e.py",
]


@pytest.mark.parametrize("total", [1, 2, 3, 4])
def test_every_integration_file_is_in_exactly_one_part(total: int) -> None:
    parts = [ci.part_of(FILES * 2, f"{number}/{total}") for number in range(1, total + 1)]
    assert sorted(file for part in parts for file in part) == FILES
    if total > 1:
        assert parts[0] == FILES[1:3]  # 구성을 띄우는 시험은 한 몫에만 있다
        sizes = [len(part) for part in parts[1:]]
        assert max(sizes) - min(sizes) <= 1


@pytest.mark.parametrize("part", ["", "0/3", "4/3", "1", "1/0", "a/b", "1/3 ", "-1/3"])
def test_a_wrong_part_is_an_error(part: str) -> None:
    with pytest.raises(SystemExit, match="몫"):
        ci.part_of(FILES, part)


def test_an_empty_part_is_an_error_instead_of_running_everything() -> None:
    command = [sys.executable, SCRIPT, "part", "1/3"]
    done = subprocess.run(command, input="db/tests/test_a.py\n", capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (1, "")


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

    def __init__(
        self, files: list[str], runs: list[dict[str, Any]], active: bool = False, **pull: Any
    ) -> None:
        self.files, self.runs, self.active = files, runs, active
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
        if len(args) == 1 and path.endswith("/actions/workflows/check.yml/runs"):
            status = "in_progress" if self.active else "completed"
            return {"workflow_runs": [{"status": status}]}
        self.writes.append(args)
        return None


def call(monkeypatch: pytest.MonkeyPatch, github: GitHub, command: str, sha: str = SHA) -> int:
    monkeypatch.setattr(ci, "gh", github)
    return ci.main([command, "7", sha])


def test_verify(monkeypatch: pytest.MonkeyPatch) -> None:
    passed = [record(name) for name in ALL]
    docs = [record("check-basic"), record("check")]
    assert call(monkeypatch, GitHub(["services/a.py"], passed), "verify") == 0
    assert call(monkeypatch, GitHub(["services/a.py"], passed[:1]), "verify") == 1
    assert call(monkeypatch, GitHub(["docs/a.md"], docs), "verify") == 0
    # 바뀐 파일을 다 받지 못했으면 문서만 바꾼 것으로 보지 않는다.
    assert call(monkeypatch, GitHub(["docs/a.md"], docs, changed_files=2), "verify") == 1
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

    # 둘째는 앞 작업만 끝나고 다음 작업의 기록이 아직 없는 때다.
    for runs, active in (([record(name) for name in ALL], False), ([record("check-basic")], True)):
        github = GitHub(code, runs, active)
        assert call(monkeypatch, github, "run") == 0
        assert github.writes == []

    conflict = GitHub(code, [], mergeable=False)
    with pytest.raises(SystemExit, match="충돌"):
        call(monkeypatch, conflict, "run")
    assert conflict.writes == []


def test_workflow_matches_the_script() -> None:
    """확인하는 이름과 도는 작업이 어긋나면 아무것도 병합하지 못하거나 덜 확인한다."""
    jobs = WORKFLOW["jobs"]
    assert tuple(jobs) == ("check-basic", "check-integration", "e2e", "check")
    assert ALL == (ci.BASIC, *ci.HEAVY, ci.GATE)
    # 전체의 수를 GitHub가 세게 해서 몫의 수와 어긋나지 않게 한다.
    share = "${{ matrix.part }}/${{ strategy.job-total }}"
    for name, records, variable in (
        ("check-integration", INTEGRATION, "INTEGRATION_PART"),
        ("e2e", E2E, "E2E_PART"),
    ):
        job = jobs[name]
        # 나눈 작업에는 name을 두지 않는다. GitHub가 "작업 (몫)"으로 짓는 이름을 확인에 쓴다.
        assert "name" not in job
        assert job["strategy"].keys() == {"fail-fast", "matrix"}
        assert job["strategy"]["matrix"].keys() == {"part"}
        parts = job["strategy"]["matrix"]["part"]
        assert parts == list(range(1, len(parts) + 1))  # 빠진 몫의 시험은 아무도 돌리지 않는다
        assert records == tuple(f"{name} ({part})" for part in parts)
        assert "continue-on-error" not in job
        assert job["needs"] == "check-basic"
        assert job["if"] == "needs.check-basic.outputs.scope != 'docs'"
        command = f"make {name}"
        assert {"run": command, "name": command, "env": {variable: share}} in job["steps"]
    assert WORKFLOW[True] == {
        "pull_request": {"types": ["labeled"]}
    }  # YAML 1.1은 on을 참으로 읽는다
    assert jobs["check-basic"]["if"] == f"github.event.label.name == '{ci.LABEL}'"
    assert {"run": "make check", "name": "make check"} in jobs["check-basic"]["steps"]


def test_other_labels_leave_no_record_under_the_required_name() -> None:
    """GitHub는 건너뛴 작업을 통과로 센다. 필수 검사의 이름으로 건너뛴 기록이 남으면 안 된다."""
    gate = WORKFLOW["jobs"]["check"]
    assert gate["name"] == "${{ github.event.label.name == 'ci' && 'check' || 'not-ci-label' }}"
    assert gate["if"] == "always() && github.event.label.name == 'ci'"
    assert set(gate["needs"]) == {"check-basic", "check-integration", "e2e"}


@pytest.mark.parametrize("scope", ["docs", "all", ""])
@pytest.mark.parametrize("basic", ["success", "failure", "cancelled", "skipped"])
@pytest.mark.parametrize("integration", ["success", "failure", "cancelled", "skipped"])
@pytest.mark.parametrize("e2e", ["success", "failure", "cancelled", "skipped"])
def test_gate_passes_only_when_everything_needed_passed(
    scope: str, basic: str, integration: str, e2e: str
) -> None:
    (step,) = WORKFLOW["jobs"]["check"]["steps"]
    values = {"SCOPE": scope, "BASIC": basic, "INTEGRATION": integration, "E2E": e2e}
    assert values.keys() == step["env"].keys()
    code = subprocess.run(["bash", "-e", "-c", step["run"]], env=values, capture_output=True)
    heavy = "skipped" if scope == "docs" else "success"
    assert (code.returncode == 0) is ((basic, integration, e2e) == ("success", heavy, heavy))


def test_workflow_gives_fork_pull_requests_nothing() -> None:
    """공개 저장소다. 포크의 PR도 이 워크플로를 돌리므로 비밀과 쓰기 권한을 쓰지 않는다."""
    folder = ROOT / ".github/workflows"
    assert [path.name for path in folder.iterdir()] == ["check.yml"]
    assert "secrets" not in (folder / "check.yml").read_text(encoding="utf-8")
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for job in WORKFLOW["jobs"].values())
