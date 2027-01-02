"""시험용 에이전트의 정의와 README의 대응표가 약속과 맞는지 본다."""

import json
import re
from pathlib import Path

import yaml
from aiagenthub_evals.contracts import ROOT, validator
from aiagenthub_harness.settings import load_settings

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


def contract_tools() -> dict[str, bool]:
    """도구 계약의 이름마다 쓰기 도구인지. 읽기 전용이라고 적지 않은 것은 쓰기로 본다."""
    files = sorted((ROOT / "contracts/tools").glob("*.json"))
    tools = [tool for file in files for tool in json.loads(file.read_text("utf-8"))["tools"]]
    return {
        tool["name"]: tool.get("annotations", {}).get("readOnlyHint") is not True for tool in tools
    }


def human_text_problems(names: set[str], tools: dict[str, bool], listed: list[str]) -> list[str]:
    """사람이 쓴 글을 싣는 도구의 이름 가운데 규칙을 조용히 끄는 것."""
    problems = [f"{name}: 도구 계약에 없다" for name in sorted(names - tools.keys())]
    if any(tools.get(name, True) for name in listed):
        problems += [f"{name}: 정의의 도구 목록에 없다" for name in sorted(names - set(listed))]
    return problems


def test_human_text_tools_name_real_tools_of_the_writing_agents() -> None:
    """AGENT_HUMAN_TEXT_TOOLS의 기본값이 없는 이름이면 하네스의 규칙이 조용히 꺼진다.

    하네스는 이름을 견주지 않는다(contracts/harness/README.md의 5번). 그래서 여기서 본다.
    운영 구성에 실리는 정의(packages/agent-defs)만 본다. 시험용 정의는 상태 도구가 없어도
    사람이 쓴 글이 들어올 길이 없다.
    """
    env = {
        "DATABASE_URL": "postgresql://runtime:x@db/app",
        "MODEL_BASE_URL": "http://model/v1",
        "MODEL_NAME": "m",
        "MODEL_API_KEY": "x",
        "MCP_GATEWAY_URL": "http://gateway:9102/mcp",
        "AGENT_DEFS_DIR": str(ROOT / "packages/agent-defs"),
        "TOOL_CONTRACTS_DIR": str(ROOT / "contracts/tools"),
        "CONTEXT_PACKAGES_DIR": str(ROOT / "packages/context"),
    }
    names = set(load_settings(env).human_text_tools)
    tools = contract_tools()
    writing = []
    for file in sorted((ROOT / "packages/agent-defs").glob("*/agent.yaml")):
        listed = yaml.safe_load(file.read_text(encoding="utf-8"))["tools"]
        assert human_text_problems(names, tools, listed) == [], file.parent.name
        if any(tools.get(name, True) for name in listed):
            writing.append(file.parent.name)
    # 쓰기 도구를 가진 정의가 하나도 없으면 위의 검사는 아무것도 보지 않은 것이다.
    assert "expense-agent" in writing


def test_a_human_text_tool_that_turns_the_rule_off_is_found() -> None:
    tools = {"read": False, "status": False, "write": True}
    assert human_text_problems({"status"}, tools, ["read", "write", "status"]) == []
    assert human_text_problems({"gone"}, tools, ["read"]) == ["gone: 도구 계약에 없다"]
    assert human_text_problems({"status"}, tools, ["read", "write"]) == [
        "status: 정의의 도구 목록에 없다"
    ]
    # 쓰기 도구가 없는 정의는 상태 도구가 없어도 된다.
    assert human_text_problems({"status"}, tools, ["read"]) == []
    # 계약에 없는 도구를 가진 정의는 쓰기 도구를 가진 것으로 본다.
    assert human_text_problems({"status"}, tools, ["unknown"]) == [
        "status: 정의의 도구 목록에 없다"
    ]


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


M3_ROW = re.compile(
    r"^\| (AC-M3-\d\d) \| (자동|실모델|시연|자동, 실모델) \| `(\S+)` \| (T-\d{3}) \|", re.MULTILINE
)


def test_every_m3_criterion_has_a_place() -> None:
    """기준(AC-M3-01~31)마다 자리가 있다. 끝난 작업의 자리에는 파일이 있다."""
    prd = (ROOT / "docs/prd/prd-m3.md").read_text(encoding="utf-8")
    kinds = dict(re.findall(r"^\| (AC-M3-\d\d) \|.*\| ([^|]+) \|$", prd, re.MULTILINE))
    assert len(kinds) == 31
    found = M3_ROW.findall((ROOT / "evals/README.md").read_text(encoding="utf-8"))
    rows = {criterion: (kind, place, task) for criterion, kind, place, task in found}
    assert len(rows) == len(found), "같은 기준의 줄이 둘이다"
    assert {criterion: kind for criterion, (kind, _, _) in rows.items()} == kinds
    assert unfilled(ROOT, rows) == []

    # 자동 기준의 자리는 만드는 작업이 맡은 디렉터리 안이다.
    owned = {
        "T-098": "evals/e2e/control/",
        "T-099": "evals/e2e/once/",
        "T-109": "evals/e2e/identity/",
        "T-110": "evals/e2e/vault/",
    }
    for criterion, (_, place, task) in rows.items():
        if task in owned:
            assert place == f"{owned[task]}test_ac_m3_{criterion[-2:]}_*.py", criterion
    # 기준의 이름을 단 시험은 그 기준의 자리에 있다. 표가 모르는 파일이 생기지 않는다.
    places = {path for _, place, _ in rows.values() for path in ROOT.glob(place)}
    assert set((ROOT / "evals").rglob("test_ac_m3_*.py")) <= places


M4_ROW = re.compile(
    r"^\| (AC-M4-\d\d) \| (브라우저|브라우저, 자동|자동|실모델|시연) \| `(\S+)` \| (T-\d{3}) \|",
    re.MULTILINE,
)


def test_every_m4_criterion_has_a_place() -> None:
    """기준(AC-M4-01~25)마다 자리가 있다. 끝난 작업의 자리에는 파일이 있다."""
    prd = (ROOT / "docs/prd/prd-m4.md").read_text(encoding="utf-8")
    kinds = dict(re.findall(r"^\| (AC-M4-\d\d) \|.*\| ([^|]+) \|$", prd, re.MULTILINE))
    assert len(kinds) == 25
    found = M4_ROW.findall((ROOT / "evals/README.md").read_text(encoding="utf-8"))
    rows = {criterion: (kind, place, task) for criterion, kind, place, task in found}
    assert len(rows) == len(found), "같은 기준의 줄이 둘이다"
    assert {criterion: kind for criterion, (kind, _, _) in rows.items()} == kinds
    assert unfilled(ROOT, rows) == []

    # 시험의 자리는 만드는 작업이 맡은 디렉터리 안이다.
    owned = {
        "T-143": "evals/e2e/console_chat/",
        "T-144": "evals/e2e/console_transfer/",
        "T-145": "evals/e2e/console_guard/",
    }
    for criterion, (_, place, task) in rows.items():
        if task in owned:
            assert place == f"{owned[task]}test_ac_m4_{criterion[-2:]}_*.py", criterion
    places = {path for _, place, _ in rows.values() for path in ROOT.glob(place)}
    assert set((ROOT / "evals").rglob("test_ac_m4_*.py")) <= places
