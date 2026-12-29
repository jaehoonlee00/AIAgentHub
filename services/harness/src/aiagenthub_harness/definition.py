"""에이전트 정의와 도구 계약을 읽는다. 실행마다 새로 읽는다."""

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from mcp.types import Tool
from pydantic import ValidationError

from aiagenthub_harness.contract import HarnessError, RunRequest

logger = logging.getLogger(__name__)

# contracts/agent-def/agent.schema.json의 사본이다. 시험이 둘이 같은지 확인한다.
SCHEMA = json.loads(Path(__file__).with_name("agent.schema.json").read_text(encoding="utf-8"))
AGENT_ID = re.compile(SCHEMA["properties"]["id"]["pattern"].removeprefix("^").removesuffix("$"))


@dataclass(frozen=True)
class AgentDefinition:
    instructions: str
    tools: dict[str, Tool]  # 정의에 적힌 순서


def has_definition(defs_dir: Path, agent_id: str) -> bool:
    # id가 경로에 들어가므로 형식을 먼저 본다.
    return bool(AGENT_ID.fullmatch(agent_id)) and (defs_dir / agent_id / "agent.yaml").is_file()


def load_definition(defs_dir: Path, tools_dir: Path, run: RunRequest) -> AgentDefinition:
    result = _read(defs_dir, tools_dir, run.agent_id)
    if isinstance(result, str):
        fields = {
            "session_id": run.session_id,
            "run_id": run.run_id,
            "agent_id": run.agent_id,
            "reason": result,
        }
        logger.error("agent.definition_invalid", extra=fields)
        raise HarnessError("agent_definition_invalid")
    return result


def _read(defs_dir: Path, tools_dir: Path, agent_id: str) -> AgentDefinition | str:
    """정의를 읽는다. 쓸 수 없으면 이유를 돌려준다."""
    if not has_definition(defs_dir, agent_id):
        return "agent_not_found"
    try:
        spec = yaml.safe_load((defs_dir / agent_id / "agent.yaml").read_text(encoding="utf-8"))
        instructions = (defs_dir / agent_id / "AGENTS.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return "unreadable_file"
    if not Draft202012Validator(SCHEMA).is_valid(spec):
        return "schema_mismatch"
    if spec["id"] != agent_id:
        return "id_mismatch"
    try:
        contracts = _read_tools(tools_dir)
    except (OSError, ValueError, KeyError, TypeError, ValidationError):
        return "unreadable_tool_contract"
    if not set(spec["tools"]) <= contracts.keys():
        return "unknown_tool"
    return AgentDefinition(instructions, {name: contracts[name] for name in spec["tools"]})


def _read_tools(tools_dir: Path) -> dict[str, Tool]:
    tools = [
        Tool.model_validate(tool)
        for path in sorted(tools_dir.glob("*.json"))
        for tool in json.loads(path.read_text(encoding="utf-8"))["tools"]
    ]
    return {tool.name: tool for tool in tools}
