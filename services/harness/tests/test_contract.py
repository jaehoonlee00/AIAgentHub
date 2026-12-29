"""패키지의 정의가 contracts/harness/README.md와 같은지 확인한다."""

import ast
import re
from pathlib import Path

import aiagenthub_harness
from aiagenthub_harness import contract

README = Path(__file__).resolve().parents[3] / "contracts/harness/README.md"


def definitions(source: str) -> dict[str, ast.stmt]:
    return {
        node.name: node
        for node in ast.parse(source).body
        if isinstance(node, ast.ClassDef | ast.FunctionDef)
    }


def test_definitions_match_the_contract() -> None:
    block = re.search(r"```python\n(.*?)```", README.read_text(encoding="utf-8"), re.S)
    assert block is not None
    agreed = definitions(block.group(1))
    open_harness = agreed.pop("open_harness")
    actual = definitions(Path(contract.__file__).read_text(encoding="utf-8"))
    assert {k: ast.dump(v) for k, v in actual.items()} == {
        k: ast.dump(v) for k, v in agreed.items()
    }

    package = definitions(Path(aiagenthub_harness.__file__).read_text(encoding="utf-8"))
    assert signature(package["open_harness"]) == signature(open_harness)
    assert set(aiagenthub_harness.__all__) == {*agreed, "open_harness"}


def signature(node: ast.stmt) -> tuple[str, str]:
    assert isinstance(node, ast.FunctionDef) and node.returns is not None
    return ast.dump(node.args), ast.dump(node.returns)
