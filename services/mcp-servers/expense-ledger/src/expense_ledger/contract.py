"""도구의 정의. tools.json은 contracts/tools/expense-ledger.json의 사본이고, 같은지는 시험이 본다.

컨테이너에는 contracts/가 없으므로 패키지에 넣어 둔다.
"""

import json
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator, ValidationError
from mcp.types import Tool

_DEFINITIONS = json.loads(files("expense_ledger").joinpath("tools.json").read_text("utf-8"))

TOOLS = {item["name"]: Tool.model_validate(item) for item in _DEFINITIONS["tools"]}
_INPUTS = {name: Draft202012Validator(tool.input_schema) for name, tool in TOOLS.items()}


def input_problems(tool: str, arguments: dict[str, Any]) -> list[str]:
    """입력이 inputSchema와 어긋나는 곳. 모델이 읽고 고칠 수 있게 적는다."""
    return [_describe(tool, error) for error in _INPUTS[tool].iter_errors(arguments)]


def _describe(tool: str, error: ValidationError) -> str:
    # 받은 값은 되돌려 적지 않는다. 길이에 제한이 없다.
    where = ".".join(map(str, error.absolute_path))
    if error.validator == "additionalProperties":
        allowed = ", ".join(TOOLS[tool].input_schema["properties"])
        return f"정의에 없는 항목이 있다. 쓸 수 있는 항목: {allowed}"
    if error.validator == "required":
        missing = [name for name in error.validator_value if name not in error.instance]
        return f"빠진 항목: {', '.join(missing)}"
    return f"{where}: {error.validator} {json.dumps(error.validator_value)}에 맞지 않는다"
