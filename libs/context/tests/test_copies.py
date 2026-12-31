"""라이브러리가 든 계약의 사본이 계약과 같은지, 계약의 예시 값이 이 코드의 계산과 같은지."""

import hashlib
import json
import re
from typing import Any

import pytest
import yaml
from aiagenthub_context import (
    default_bindings,
    load_packages,
    load_tools,
    metric_arguments,
    package_schema,
    tool_outputs,
    transfer_arguments,
)
from jsonschema import Draft202012Validator

from .conftest import PACKAGES_DIR, ROOT

CONTRACT = ROOT / "contracts/context"


def _json(name: str) -> Any:
    return json.loads((CONTRACT / name).read_text(encoding="utf-8"))


def test_schema_copy_matches_the_contract() -> None:
    assert package_schema() == _json("package.schema.json")


def test_bindings_copy_matches_the_contract_and_its_schema() -> None:
    assert default_bindings() == _json("bindings.json")
    Draft202012Validator(_json("bindings.schema.json")).validate(default_bindings())


def test_metric_arguments_name_an_input_of_a_tool_in_the_contract() -> None:
    """하네스가 견주는 항목이 도구 파일에 있다. 이름이 어긋나면 조용히 견주지 않게 된다."""
    tools = load_tools(ROOT / "contracts/tools")
    arguments = metric_arguments()
    assert arguments == _json("bindings.json")["metric_arguments"] != {}
    for tool, argument in arguments.items():
        assert argument in tools[tool], tool


def test_tool_outputs_name_tools_in_the_contract_and_metrics_of_the_package() -> None:
    """하네스가 견주는 도구와 지표다. 이름이 어긋나면 조용히 견주지 않게 된다(ADR-T079-01)."""
    tools = load_tools(ROOT / "contracts/tools")
    package = load_packages(PACKAGES_DIR)["finance-budget"]
    outputs = tool_outputs()
    written = _json("bindings.json")["tool_outputs"]
    assert outputs.keys() == written.keys() != set()
    for tool, refs in outputs.items():
        assert tool in tools, tool
        assert refs == {f"metric.{key}" for key in written[tool].values()} != set()
        assert all(package.has(ref) for ref in refs)
    # 다른 bindings를 주면 그것을 읽는다.
    assert tool_outputs({"tool_outputs": {"t": {"a": "x", "b": "x"}}}) == {"t": {"metric.x"}}


def test_version_and_hashes_follow_the_written_rule() -> None:
    """라이브러리를 거치지 않고 계약의 글대로 계산한 값과 견준다."""
    package = load_packages(PACKAGES_DIR)["finance-budget"]
    text = (PACKAGES_DIR / "finance-budget/package.yaml").read_text(encoding="utf-8")
    raw = yaml.safe_load(text)

    def canonical(value: object) -> bytes:
        dumped = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return dumped.encode("utf-8")

    assert package.content.encode("utf-8") == canonical(raw)
    assert package.version == hashlib.sha256(canonical(raw)).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", package.version)
    body = raw["metrics"]["available_balance"]
    expected = hashlib.sha256(canonical({"ref": "metric.available_balance", "body": body}))
    assert package.definition_hash("metric.available_balance") == expected.hexdigest()[:12]
    clause = raw["contracts"]["budget_transfer"]["clauses"][4]
    assert clause["key"] == "sufficient_balance"
    ref = "contract.budget_transfer.sufficient_balance"
    expected = hashlib.sha256(canonical({"ref": ref, "body": clause}))
    assert package.definition_hash(ref) == expected.hexdigest()[:12]
    assert package.stamp(ref) == f"{ref}@{expected.hexdigest()[:12]}"


def test_readme_examples_equal_the_computed_values() -> None:
    """contracts/context/README.md의 예시 값. 패키지를 고치면 예시는 옛 판의 것이 된다(README).

    그래서 README의 판이 지금의 판과 같을 때만 견준다. T-041을 끝낼 때는 같았다.
    """
    package = load_packages(PACKAGES_DIR)["finance-budget"]
    readme = (CONTRACT / "README.md").read_text(encoding="utf-8")
    versions = set(re.findall(r"finance-budget@([0-9a-f]{64})", readme))
    assert versions, "README에 판의 예시가 없다"
    if versions != {package.version}:
        pytest.skip("README의 예시는 옛 판의 것이다")
    stamps = set(
        re.findall(r"((?:group|period|metric|term|concept)\.[a-z_]+)@([0-9a-f]{12})", readme)
    )
    assert len(stamps) >= 5
    for ref, expected in stamps:
        assert package.definition_hash(ref) == expected, ref


def test_version_ignores_comments_and_key_order_but_not_values(doc, write) -> None:
    original = load_packages(PACKAGES_DIR)["finance-budget"].version
    reordered = dict(reversed(list(doc.items())))
    text = "# 주석\n" + yaml.safe_dump(reordered, allow_unicode=True, sort_keys=False)
    assert load_packages(write(doc, text=text))["finance-budget"].version == original

    doc["contracts"]["budget_transfer"]["clauses"].reverse()  # 목록의 순서는 값이다
    doc["contracts"]["budget_transfer"]["clauses"].sort(key=lambda c: c["check"] != "defined")
    changed = load_packages(write(doc))["finance-budget"]
    assert changed.version != original


def test_hash_changes_only_for_the_changed_definition(doc, write) -> None:
    before = load_packages(PACKAGES_DIR)["finance-budget"]
    doc["terms"]["balance"]["metric"] = "execution_balance"  # AC-M2-07의 변경
    after = load_packages(write(doc))["finance-budget"]
    assert after.version != before.version
    assert after.definition_hash("term.balance") != before.definition_hash("term.balance")
    same = "metric.available_balance"
    assert after.definition_hash(same) == before.definition_hash(same)
    # 기대는 정의(term.balance)가 바뀐 것은 term.shortage의 해시에 반영하지 않는다. 판이 잡는다.
    assert after.definition_hash("term.shortage") == before.definition_hash("term.shortage")


def test_transfer_arguments_name_inputs_of_a_tool_in_the_contract() -> None:
    """조회 조건의 글에 적는 입력의 이름이 도구 파일에 있다. 어긋나면 없는 이름을 준다."""
    tools = load_tools(ROOT / "contracts/tools")
    arguments = transfer_arguments()
    assert arguments.keys() == _json("bindings.json")["transfer_arguments"].keys() != set()
    for tool, names in arguments.items():
        assert names.source != names.target, tool
        assert {names.source, names.target} <= set(tools[tool]), tool
