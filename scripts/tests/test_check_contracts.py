"""계약을 일부러 어긋나게 고치면 계약 검사가 실패하는지 확인한다."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENT = """\
id: expense-agent
description: 예산과 지출을 조회한다
tools: [get_budget_status]
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "contracts", tmp_path / "contracts")
    return tmp_path


def check(root: Path) -> subprocess.CompletedProcess[str]:
    script = ROOT / "scripts/check_contracts.py"
    return subprocess.run([sys.executable, script, root], capture_output=True, text=True)


def add_agent(root: Path, directory: str, text: str) -> None:
    target = root / "packages/agent-defs" / directory
    target.mkdir(parents=True)
    (target / "agent.yaml").write_text(text, encoding="utf-8")
    (target / "AGENTS.md").write_text("지침", encoding="utf-8")


def test_unchanged_contracts_pass(root: Path) -> None:
    add_agent(root, "expense-agent", AGENT)
    result = check(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "에이전트 정의 1" in result.stdout


@pytest.mark.parametrize(
    ("file", "old", "new", "expected"),
    [
        pytest.param(
            "gateway/token.schema.json",
            '"sub": "finance-01"',
            '"sub": "Finance 01"',
            "examples/0: $.sub",
            id="스키마의 예시",
        ),
        pytest.param(
            "gateway/token.schema.json",
            '"sid": "3f0e7a52-',
            '"sid": "',
            "examples/0: $.sid",
            id="예시의 형식(format)",
        ),
        pytest.param(
            "agent-def/agent.schema.json",
            '"type": "array"',
            '"type": "list"',
            "스키마 문법 오류",
            id="스키마의 문법",
        ),
        pytest.param(
            "harness/event.schema.json",
            "#/$defs/callId",
            "#/$defs/none",
            "$ref를 풀 수 없다",
            id="스키마의 참조",
        ),
        pytest.param(
            "harness/event.schema.json", '"type": "object",', '"type": ', "읽을 수 없다", id="JSON"
        ),
        pytest.param(
            "api/openapi.yaml", '"call_id":"5a1f', '"call_id":"', "/example", id="OpenAPI의 예시"
        ),
        pytest.param(
            "api/openapi.yaml",
            "schema: { type: string }\n              example: |",
            "schema: { type: string }\n              examples: { a: { value: 1 } }\n"
            "              x-example: |",
            "1 is not of type 'string'",
            id="OpenAPI의 examples",
        ),
        pytest.param("api/openapi.yaml", "event: tool.started", "event: x", "seq, type", id="SSE"),
        pytest.param(
            "api/openapi.yaml",
            "operationId: getSession",
            "operationId: createSession",
            "OpenAPI 문법 오류",
            id="OpenAPI의 문법",
        ),
        pytest.param(
            "tools/expense-ledger.json",
            '"name": "list_expenses"',
            '"name": "get_budget_status"',
            "도구 이름이 겹친다",
            id="도구 이름",
        ),
        pytest.param(
            "tools/expense-ledger.json",
            '"pattern": "^[0-9]{4}-Q[1-4]$"',
            '"pattern": "["',
            "스키마 문법 오류",
            id="도구 스키마",
        ),
        pytest.param(
            "tools/expense-ledger.json", '"outputSchema"', '"output"', "항목은", id="도구 항목"
        ),
        pytest.param(
            "approvals/openapi.yaml",
            "operationId: getTransferRequest",
            "operationId: listTransferRequests",
            "OpenAPI 문법 오류",
            id="승인 창구 OpenAPI의 문법",
        ),
        pytest.param(
            "approvals/openapi.yaml",
            "'#/components/schemas/Status'",
            "'#/components/schemas/State'",
            "$ref를 풀 수 없다",
            id="승인 창구 OpenAPI의 참조",
        ),
        pytest.param(
            "approvals/writer.openapi.yaml",
            "'openapi.yaml#/components/schemas/RequestId'",
            "'openapi.yaml#/components/schemas/RequestNumber'",
            "$ref를 풀 수 없다",
            id="옆 파일을 가리키는 참조",
        ),
        pytest.param(
            "approvals/writer.openapi.yaml",
            "'openapi.yaml#/components/schemas/RequestId'",
            "'missing.yaml#/components/schemas/RequestId'",
            "$ref를 풀 수 없다",
            id="없는 파일을 가리키는 참조",
        ),
        pytest.param(
            "policy/result.schema.json",
            '"reason": "over_limit",\n      "data_version"',
            '"reason": "too_large",\n      "data_version"',
            "examples/1: $.reason",
            id="정책 스키마의 예시",
        ),
        pytest.param(
            "policy/input.schema.json",
            '"action": "approve"',
            '"action": "execute"',
            "examples/1",
            id="정책 물음의 예시",
        ),
    ],
)
def test_broken_contract_fails(root: Path, file: str, old: str, new: str, expected: str) -> None:
    path = root / "contracts" / file
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")

    result = check(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert file in result.stdout
    assert expected in result.stdout


@pytest.mark.parametrize(
    ("directory", "old", "new", "expected"),
    [
        ("expense-agent", "description:", "note:", "description"),
        ("other-agent", "", "", "디렉터리 이름과 다르다"),
        ("expense-agent", "get_budget_status", "drop_table", "없는 도구다: drop_table"),
    ],
)
def test_broken_agent_definition_fails(
    root: Path, directory: str, old: str, new: str, expected: str
) -> None:
    add_agent(root, directory, AGENT.replace(old, new))
    result = check(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert expected in result.stdout


def test_agent_definition_without_instructions_fails(root: Path) -> None:
    add_agent(root, "expense-agent", AGENT)
    (root / "packages/agent-defs/expense-agent/AGENTS.md").unlink()
    result = check(root)
    assert result.returncode == 1
    assert "AGENTS.md가 없다" in result.stdout


def test_agent_directory_without_definition_fails(root: Path) -> None:
    add_agent(root, "expense-agent", AGENT)
    (root / "packages/agent-defs/expense-agent/agent.yaml").rename(
        root / "packages/agent-defs/expense-agent/agent.yml"
    )
    result = check(root)
    assert result.returncode == 1
    assert "agent.yaml: 파일이 없다" in result.stdout


def test_reference_to_a_file_outside_contracts_fails(root: Path) -> None:
    """contracts/ 밖의 파일은 있어도 읽지 않는다."""
    (root / "outside.yaml").write_text(
        "components: {schemas: {RequestId: {type: string}}}\n", encoding="utf-8"
    )
    path = root / "contracts/approvals/writer.openapi.yaml"
    text = path.read_text(encoding="utf-8")
    old = "'openapi.yaml#/components/schemas/RequestId'"
    assert old in text
    new = "'../../outside.yaml#/components/schemas/RequestId'"
    path.write_text(text.replace(old, new), encoding="utf-8")

    result = check(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "$ref를 풀 수 없다: ../../outside.yaml" in result.stdout


@pytest.mark.parametrize("name", ["approvals/openapi.yaml", "approvals/writer.openapi.yaml"])
def test_missing_openapi_fails(root: Path, name: str) -> None:
    (root / "contracts" / name).unlink()
    result = check(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "파일이 없다" in result.stdout or "$ref를 풀 수 없다" in result.stdout
