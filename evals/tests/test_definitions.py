"""시험용 에이전트의 정의와 README의 대응표가 약속과 맞는지 본다."""

import re
from pathlib import Path

import yaml
from aiagenthub_evals.contracts import ROOT, validator

ALL_TOOLS = [
    "get_budget_status",
    "list_expenses",
    "check_expense_policy",
    "request_budget_transfer",
]


def test_expense_tester_uses_four_tools() -> None:
    directory = ROOT / "evals/agent-defs/expense-tester"
    definition = yaml.safe_load((directory / "agent.yaml").read_text(encoding="utf-8"))
    validator("agent-def/agent.schema.json").validate(definition)
    assert definition["id"] == directory.name
    assert definition["tools"] == ALL_TOOLS
    assert (directory / "AGENTS.md").read_text(encoding="utf-8").strip()
    # 업무 에이전트의 자리에 있으면 운영 구성에 함께 실린다.
    assert not (ROOT / "packages/agent-defs/expense-tester").exists()


def test_every_criterion_has_a_test_file() -> None:
    prd = (ROOT / "docs/prd/prd-v0.md").read_text(encoding="utf-8")
    kinds = dict(re.findall(r"^\| (AC-\d\d) \|.*\| (자동|실모델) \|$", prd, re.MULTILINE))
    assert len(kinds) == 16
    readme = (ROOT / "evals/README.md").read_text(encoding="utf-8")
    rows = re.findall(
        r"^\| (AC-\d\d) \| (자동|실모델) \| `(evals/\S+)` \| T-", readme, re.MULTILINE
    )
    assert {criterion: kind for criterion, kind, _ in rows} == kinds
    assert len(rows) == 16
    owned = {"자동": ("evals/e2e/main_path/", "evals/e2e/failure_boundary/")}
    for criterion, kind, path in rows:
        assert path.startswith(owned.get(kind, ("evals/real_model/",))), criterion


M2_ROW = re.compile(
    r"^\| (AC-M2-\d\d) \| (자동|실모델|시연|자동, 실모델) \| `(\S+)` \| (T-\d{3}) \|", re.MULTILINE
)


def m2_rows(readme: str) -> dict[str, tuple[str, str, str]]:
    """기준마다 확인, 파일의 자리, 만드는 작업."""
    found = M2_ROW.findall(readme)
    rows = {criterion: (kind, place, task) for criterion, kind, place, task in found}
    assert len(rows) == len(found), "같은 기준의 줄이 둘이다"
    return rows


def unfilled(root: Path, rows: dict[str, tuple[str, str, str]]) -> list[str]:
    """만드는 작업이 끝났는데 자리에 파일이 없는 기준.

    작업은 자기 PR에서 status를 done으로 바꾸므로, 파일을 빠뜨리면 그 PR에서 걸린다.
    """
    missing = []
    for criterion, (_, place, task) in rows.items():
        [file] = (root / "docs/backlog").glob(f"{task}-*.md")
        done = re.search(r"^status: done$", file.read_text(encoding="utf-8"), re.MULTILINE)
        if done and not list(root.glob(place)):
            missing.append(criterion)
    return missing


def test_every_m2_criterion_has_a_place() -> None:
    prd = (ROOT / "docs/prd/prd-m2.md").read_text(encoding="utf-8")
    kinds = dict(re.findall(r"^\| (AC-M2-\d\d) \|.*\| ([^|]+) \|$", prd, re.MULTILINE))
    assert len(kinds) == 19
    rows = m2_rows((ROOT / "evals/README.md").read_text(encoding="utf-8"))
    assert {criterion: kind for criterion, (kind, _, _) in rows.items()} == kinds
    assert unfilled(ROOT, rows) == []

    # 기준의 이름을 단 시험은 그 기준의 자리에 있다. 표가 모르는 파일이 생기지 않는다.
    places = {path for _, place, _ in rows.values() for path in ROOT.glob(place)}
    assert set((ROOT / "evals").rglob("test_ac_m2_*.py")) <= places


def test_a_finished_task_without_its_file_is_found(tmp_path: Path) -> None:
    backlog = tmp_path / "docs/backlog"
    backlog.mkdir(parents=True)
    (backlog / "T-048-x.md").write_text("---\nstatus: todo\n---\n", encoding="utf-8")
    rows = {"AC-M2-02": ("자동", "evals/e2e/context/test_ac_m2_02_*.py", "T-048")}
    assert unfilled(tmp_path, rows) == []
    (backlog / "T-048-x.md").write_text("---\nstatus: done\n---\n", encoding="utf-8")
    assert unfilled(tmp_path, rows) == ["AC-M2-02"]
    file = tmp_path / "evals/e2e/context/test_ac_m2_02_marker.py"
    file.parent.mkdir(parents=True)
    file.touch()
    assert unfilled(tmp_path, rows) == []
