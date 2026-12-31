"""정책 패키지를 일부러 어긋나게 고치면 정책 검사가 실패하는지 확인한다.

contracts/policy/README.md의 "검사" 일곱을 하나씩 어긴 사본을 만든다.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = "packages/policy/data/aiagenthub/org/data.json"
TOKEN_DATA = "packages/policy/data-token/aiagenthub/org/data.json"
CONTROLS = "packages/policy/controls.yaml"
CONFIG = "services/gateway/config.yaml"
TEST_CONFIG = "services/gateway/config.test.yaml"
COPIED = ("contracts", "packages/policy", "packages/context")


@pytest.fixture(scope="session")
def opa() -> str:
    """make check가 넘겨준 OPA. 없으면 받는다. 받지 못하면 건너뛰지 않고 실패한다."""
    if binary := os.environ.get("OPA_BIN"):
        return binary
    script = ROOT / "scripts/fetch-opa.sh"
    return subprocess.run([script], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name in COPIED:
        shutil.copytree(ROOT / name, tmp_path / name)
    for name in (CONFIG, TEST_CONFIG):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    return tmp_path


def check(root: Path, opa: str) -> subprocess.CompletedProcess[str]:
    script = ROOT / "scripts/check_policy.py"
    return subprocess.run(
        [sys.executable, script, root, "--opa", opa], capture_output=True, text=True
    )


def replace(root: Path, file: str, old: str, new: str) -> None:
    path = root / file
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{file}에 {old!r}이(가) 없다"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def edit_data(root: Path, file: str = DATA, **changes: object) -> None:
    path = root / file
    org = json.loads(path.read_text(encoding="utf-8"))
    org.update(changes)
    path.write_text(json.dumps(org, ensure_ascii=False), encoding="utf-8")


def fails_with(result: subprocess.CompletedProcess[str], *expected: str) -> None:
    assert result.returncode == 1, result.stdout + result.stderr
    for text in expected:
        assert text in result.stdout, result.stdout


def test_unchanged_policy_passes(root: Path, opa: str) -> None:
    result = check(root, opa)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "정책 검사 통과 (사용자 7, Rego 시험 PASS:" in result.stdout


# --- 1. 자료와 통제 선언의 형식


@pytest.mark.parametrize(
    ("file", "old", "new", "expected"),
    [
        pytest.param(
            DATA,
            '"per_request_limit": 3000000',
            '"per_request_limit": "3000000"',
            "org.schema.json",
            id="한도가 글",
        ),
        pytest.param(
            DATA,
            '"per_request_limit": 3000000',
            '"per_request_limit": 0',
            "org.schema.json",
            id="한도가 0",
        ),
        pytest.param(
            DATA, '"policy_data"', '"header"', "org.schema.json", id="모르는 identity_source"
        ),
        pytest.param(
            DATA, '"owns": []', '"owns": [], "admin": true', "org.schema.json", id="모르는 항목"
        ),
        pytest.param(DATA, '"fin-kim"', '"Fin Kim"', "org.schema.json", id="사용자 이름의 형식"),
        pytest.param(
            DATA, '"transfer"', '"users": {}, "transfer"', "같은 키가 두 번", id="자료의 겹친 키"
        ),
        pytest.param(DATA, "{", "", "읽을 수 없다", id="JSON이 아닌 자료"),
        pytest.param(
            CONTROLS, "policy: request", "policy: none", "controls.schema.json", id="모르는 rule"
        ),
        pytest.param(
            CONTROLS,
            "contract: required",
            "contract: optional",
            "controls.schema.json",
            id="계약을 뺀 선언",
        ),
        pytest.param(
            CONTROLS,
            "    intake_key: required\n",
            "",
            "controls.schema.json",
            id="접수 키를 뺀 선언",
        ),
        pytest.param(
            CONTROLS,
            "tools:\n",
            "tools: {}\ntools:\n",
            "같은 키가 두 번",
            id="선언의 겹친 키",
        ),
    ],
)
def test_malformed_data_or_controls_fail(
    root: Path, opa: str, file: str, old: str, new: str, expected: str
) -> None:
    replace(root, file, old, new)
    fails_with(check(root, opa), file, expected)


@pytest.mark.parametrize("file", [DATA, TOKEN_DATA, CONTROLS])
def test_missing_file_fails(root: Path, opa: str, file: str) -> None:
    (root / file).unlink()
    fails_with(check(root, opa), f"{file}: 파일이 없다")


@pytest.mark.parametrize(
    "name",
    [
        "aiagenthub/extra.json",
        "aiagenthub/org/more.yaml",
        "open.rego",
        "aiagenthub/org/x/data.json",
    ],
)
def test_second_file_under_data_fails(root: Path, opa: str, name: str) -> None:
    """OPA는 data/ 아래의 모든 파일을 읽는다. 판정에 닿지 않는 파일도 받지 않는다."""
    path = root / "packages/policy/data" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    fails_with(check(root, opa), f"packages/policy/data/{name}", "data.json 하나여야 한다")


# --- 2. 부서의 이름


@pytest.mark.parametrize("name", ["영업4팀", "영업본부", "영업 2팀", "sales_division"])
def test_department_the_context_package_does_not_define_fails(
    root: Path, opa: str, name: str
) -> None:
    replace(root, DATA, '"영업2팀"', json.dumps(name, ensure_ascii=False))
    fails_with(check(root, opa), "users.lead-park.owns", f"정의된 부서가 아니다: {name}")


def test_department_removed_from_the_context_package_fails(root: Path, opa: str) -> None:
    replace(
        root,
        "packages/context/finance-budget/package.yaml",
        "values: [영업1팀, 영업2팀, 영업3팀, 개발1팀, 개발2팀]",
        "values: [영업1팀, 영업2팀, 영업3팀, 개발1팀]",
    )
    fails_with(check(root, opa), "users.lead-moon.owns", "정의된 부서가 아니다: 개발2팀")


def test_without_a_context_package_fails(root: Path, opa: str) -> None:
    shutil.rmtree(root / "packages/context/finance-budget")
    fails_with(check(root, opa), "부서의 이름을 견줄 수 없다")


# --- 3. token이면 users가 비어 있다


def test_token_source_with_users_fails(root: Path, opa: str) -> None:
    edit_data(root, identity_source="token")
    fails_with(check(root, opa), "identity_source가 token인데 users가 비어 있지 않다")


def test_token_data_with_users_fails(root: Path, opa: str) -> None:
    users = json.loads((root / DATA).read_text(encoding="utf-8"))["users"]
    edit_data(root, TOKEN_DATA, users=users)
    fails_with(check(root, opa), TOKEN_DATA, "identity_source가 token인데 users가 비어 있지 않다")


@pytest.mark.parametrize("file", [DATA, TOKEN_DATA])
def test_limits_of_the_two_data_must_be_the_same(root: Path, opa: str, file: str) -> None:
    edit_data(root, file, transfer={"per_request_limit": 2000000})
    fails_with(check(root, opa), "두 자료의 한도(transfer.per_request_limit)가 다르다")


def test_data_of_the_wrong_kind_fails(root: Path, opa: str) -> None:
    """디렉터리의 이름과 방식이 어긋나면 구성이 맞게 붙여도 다른 방식의 자료가 붙는다."""
    one, other = (root / DATA).read_bytes(), (root / TOKEN_DATA).read_bytes()
    (root / DATA).write_bytes(other)
    (root / TOKEN_DATA).write_bytes(one)
    fails_with(
        check(root, opa),
        "data/의 identity_source는 policy_data여야 한다",
        "data-token/의 identity_source는 token여야 한다",
    )


def test_second_file_under_the_token_data_fails(root: Path, opa: str) -> None:
    (root / "packages/policy/data-token/users.json").write_text("{}", encoding="utf-8")
    fails_with(check(root, opa), "packages/policy/data-token/users.json", "data.json 하나여야 한다")


# --- 4. 허용된 쓰기 도구는 통제 선언에 있다


def test_allowed_write_tool_missing_from_controls_fails(root: Path, opa: str) -> None:
    """지금의 설정은 통과한다(위). 전용 신청을 선언에서 지우면 시험 설정의 허용 때문에 실패한다."""
    (root / CONTROLS).write_text("tools: {}\n", encoding="utf-8")
    fails_with(
        check(root, opa),
        "허용된 쓰기 도구가 통제 선언에 없다: request_budget_transfer",
        TEST_CONFIG,
    )


def test_write_tool_allowed_in_production_without_controls_fails(root: Path, opa: str) -> None:
    # 운영 설정은 M3부터 시연 에이전트에게 전용 신청을 연다. 선언만 비우면 걸린다.
    (root / CONTROLS).write_text("tools: {}\n", encoding="utf-8")
    fails_with(check(root, opa), f"request_budget_transfer ({TEST_CONFIG}, {CONFIG}의 allow)")


def test_allowed_tool_without_a_read_only_hint_counts_as_a_write_tool(root: Path, opa: str) -> None:
    replace(
        root,
        "contracts/tools/expense-ledger.json",
        '"readOnlyHint": true',
        '"readOnlyHint": "true"',
    )
    fails_with(check(root, opa), "허용된 쓰기 도구가 통제 선언에 없다: get_budget_status")


def test_allowed_tool_the_contracts_do_not_know_counts_as_a_write_tool(
    root: Path, opa: str
) -> None:
    replace(
        root,
        CONFIG,
        '"get_transfer_requests"]',
        '"get_transfer_requests", "approve_transfer_request"]',
    )
    fails_with(check(root, opa), "허용된 쓰기 도구가 통제 선언에 없다: approve_transfer_request")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param(
            'mcp.tool.name in ["query_budget_metric"',
            'mcp.tool.name != "" || mcp.tool.name in ["query_budget_metric"',
            id="다른 조건을 더한 규칙",
        ),
        pytest.param(
            '"query_budget_metric", ', '"query_budget_metric", "Bad Name", ', id="도구 이름의 형식"
        ),
        pytest.param("- allow: 'jwt.act.sub", "- allow: 'true || jwt.act.sub", id="모두 여는 규칙"),
    ],
)
def test_allow_rule_that_cannot_be_read_fails(root: Path, opa: str, old: str, new: str) -> None:
    replace(root, CONFIG, old, new)
    fails_with(check(root, opa), CONFIG, "allow 규칙의 모양을 읽을 수 없다")


@pytest.mark.parametrize("config", [CONFIG, TEST_CONFIG])
def test_missing_gateway_config_fails(root: Path, opa: str, config: str) -> None:
    (root / config).unlink()
    fails_with(check(root, opa), f"{config}: 파일이 없다")


def test_gateway_config_without_allow_rules_fails(root: Path, opa: str) -> None:
    (root / CONFIG).write_text("mcp: {}\n", encoding="utf-8")
    fails_with(check(root, opa), CONFIG, "allow 규칙이 없다")


# --- 5. 통제 선언의 도구는 도구 계약에 있다


def test_declared_tool_missing_from_the_tool_contracts_fails(root: Path, opa: str) -> None:
    replace(root, CONTROLS, "  request_budget_transfer:", "  request_budget_transfers:")
    fails_with(
        check(root, opa),
        "contracts/tools/에 없는 도구다: request_budget_transfers",
        "허용된 쓰기 도구가 통제 선언에 없다: request_budget_transfer",
    )


# --- 7. 행동 계약이 있는 도구와 통제 선언의 도구가 같다

PACKAGE = "packages/context/finance-budget/package.yaml"


def test_contracted_tool_missing_from_controls_fails(root: Path, opa: str) -> None:
    """허용 규칙에서 빠져 4번에는 걸리지 않아도, 계약이 걸린 도구가 선언에 없으면 실패한다."""
    for config in (CONFIG, TEST_CONFIG):
        text = (root / config).read_text(encoding="utf-8")
        assert '"request_budget_transfer"' in text
        for listed in ('"request_budget_transfer", ', ', "request_budget_transfer"'):
            text = text.replace(listed, "")
        (root / config).write_text(text, encoding="utf-8")
    (root / CONTROLS).write_text("tools: {}\n", encoding="utf-8")
    result = check(root, opa)
    fails_with(
        result,
        f"행동 계약이 있는 도구가 통제 선언에 없다: request_budget_transfer ({PACKAGE})",
    )
    assert "허용된 쓰기 도구가 통제 선언에 없다" not in result.stdout


def test_contract_moved_to_another_tool_fails(root: Path, opa: str) -> None:
    replace(root, PACKAGE, "tool: request_budget_transfer", "tool: get_budget_status")
    fails_with(
        check(root, opa),
        f"행동 계약이 있는 도구가 통제 선언에 없다: get_budget_status ({PACKAGE})",
        "선언된 도구의 행동 계약이 컨텍스트 패키지에 없다: request_budget_transfer",
    )


def test_declared_tool_without_a_contract_fails(root: Path, opa: str) -> None:
    path = root / PACKAGE
    text = path.read_text(encoding="utf-8")
    head, found, _ = text.partition("\ncontracts:\n")
    assert found and "request_budget_transfer" not in head
    path.write_text(head + "\n", encoding="utf-8")
    fails_with(
        check(root, opa),
        "선언된 도구의 행동 계약이 컨텍스트 패키지에 없다: request_budget_transfer",
    )


def test_contract_whose_tool_cannot_be_read_fails(root: Path, opa: str) -> None:
    replace(root, PACKAGE, "tool: request_budget_transfer", "tool: [request_budget_transfer]")
    fails_with(check(root, opa), PACKAGE, "contracts의 tool을 읽을 수 없다")


@pytest.mark.parametrize("text", ["", "- contracts\n", "계약\n"], ids=["빈 파일", "목록", "글"])
def test_package_that_is_not_an_object_fails(root: Path, opa: str, text: str) -> None:
    """계약이 없는 패키지로 읽고 지나가지 않는다."""
    path = root / "packages/context/another/package.yaml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    fails_with(
        check(root, opa), "packages/context/another/package.yaml", "행동 계약을 읽을 수 없다"
    )


# --- 6. Rego의 시험


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param(
            "input.arguments.amount <= limit", "input.arguments.amount < limit", id="한도의 경계"
        ),
        pytest.param(
            "\tpositive_integer(input.arguments.amount)\n", "", id="금액이 수인지 보지 않음"
        ),
        pytest.param("\tsubject_id != requested_by\n", "", id="자기 승인"),
        pytest.param("\tcount(org.users) == 0\n", "", id="token에서 users가 남은 자료"),
        pytest.param(
            'raw_roles := org.users[subject_id].roles if org.identity_source == "policy_data"',
            "raw_roles := input.subject.roles",
            id="물음에 끼운 역할",
        ),
        pytest.param("sending_owner\n\tsubject_id !=", "subject_id !=", id="남의 부서 승인"),
    ],
)
def test_weakened_rule_fails_the_rego_tests(root: Path, opa: str, old: str, new: str) -> None:
    replace(root, "packages/policy/transfer.rego", old, new)
    fails_with(check(root, opa), "packages/policy: opa ", "실패")


def test_opened_api_fails_the_rego_tests(root: Path, opa: str) -> None:
    replace(root, "packages/policy/authz.rego", "\tno_params\n", "")
    fails_with(check(root, opa), "opa test 실패", "test_query_parameters_are_closed")


def test_changed_data_fails_the_rego_tests(root: Path, opa: str) -> None:
    """한도를 바꾼 자료는 형식에는 맞지만, 시험이 표의 값(3,000,000)을 본다."""
    replace(root, DATA, "3000000", "2000000")
    fails_with(check(root, opa), "opa test 실패")


def test_without_rego_tests_fails(root: Path, opa: str) -> None:
    for path in (root / "packages/policy/tests").glob("*.rego"):
        path.unlink()
    fails_with(check(root, opa), "Rego의 시험(*_test.rego)이 없다")


def test_without_the_opa_binary_fails(root: Path) -> None:
    result = check(root, str(root / "no-such-opa"))
    fails_with(result, "opa check을(를) 돌리지 못했다")


# --- 계약의 예


def test_example_with_another_data_version_fails(root: Path, opa: str) -> None:
    replace(root, "contracts/policy/result.schema.json", '"data_version": "b', '"data_version": "c')
    fails_with(
        check(root, opa), "result.schema.json: examples/0: data_version이 자료의 판과 다르다"
    )
