"""시험용 에이전트의 정의와 README의 대응표가 약속과 맞는지 본다."""

import re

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
