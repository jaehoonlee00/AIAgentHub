"""에이전트 정의와 도구 계약을 읽는다. 실행마다 새로 읽는다."""

import hashlib
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml
from aiagenthub_context import Package
from jsonschema import Draft202012Validator
from mcp.types import Tool
from pydantic import ValidationError

from aiagenthub_harness.context import AgentContext
from aiagenthub_harness.contract import HarnessError, RunRequest

logger = logging.getLogger(__name__)

# contracts/agent-def/agent.schema.json의 사본이다. 시험이 둘이 같은지 확인한다.
SCHEMA = json.loads(Path(__file__).with_name("agent.schema.json").read_text(encoding="utf-8"))
AGENT_ID = re.compile(SCHEMA["properties"]["id"]["pattern"].removeprefix("^").removesuffix("$"))


@dataclass(frozen=True)
class DefinitionSource:
    """정의 파일의 바이트. 읽지 못한 파일은 None이다."""

    spec: bytes | None  # agent.yaml
    instructions: bytes | None  # AGENTS.md

    @property
    def sha256(self) -> str:
        # 스팬의 필수 속성이라, 읽지 못한 파일은 빈 것으로 보고 해시한다.
        return hashlib.sha256((self.spec or b"") + (self.instructions or b"")).hexdigest()


@dataclass(frozen=True)
class AgentDefinition:
    instructions: str
    tools: dict[str, Tool]  # 정의에 적힌 순서
    context: AgentContext | None = None  # 없으면 M1과 똑같이 돈다


def has_definition(defs_dir: Path, agent_id: str) -> bool:
    # id가 경로에 들어가므로 형식을 먼저 본다.
    return bool(AGENT_ID.fullmatch(agent_id)) and (defs_dir / agent_id / "agent.yaml").is_file()


def read_source(defs_dir: Path, agent_id: str) -> DefinitionSource:
    def read(name: str) -> bytes | None:
        try:
            if not has_definition(defs_dir, agent_id):
                return None
            return (defs_dir / agent_id / name).read_bytes()
        except OSError:
            return None

    return DefinitionSource(read("agent.yaml"), read("AGENTS.md"))


def load_definition(
    source: DefinitionSource,
    defs_dir: Path,
    tools_dir: Path,
    packages: Mapping[str, Package],
    run: RunRequest,
) -> AgentDefinition:
    """packages는 하네스가 시작할 때 읽은 컨텍스트 패키지다."""
    result = _parse(source, defs_dir, tools_dir, packages, run.agent_id)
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


def _parse(
    source: DefinitionSource,
    defs_dir: Path,
    tools_dir: Path,
    packages: Mapping[str, Package],
    agent_id: str,
) -> AgentDefinition | str:
    """정의를 해석한다. 쓸 수 없으면 이유를 돌려준다."""
    if not has_definition(defs_dir, agent_id):
        return "agent_not_found"
    if source.spec is None or source.instructions is None:
        return "unreadable_file"
    try:
        spec = yaml.safe_load(source.spec.decode("utf-8"))
        instructions = source.instructions.decode("utf-8")
    except (UnicodeDecodeError, yaml.YAMLError):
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
    context = None
    if "context" in spec:
        package = packages.get(spec["context"]["package"])
        if package is None:
            return "unknown_context_package"
        always = tuple(spec["context"].get("always", []))
        if not all(package.has(ref) for ref in always):
            return "unknown_context_definition"
        context = AgentContext(package, always)
    tools = {name: contracts[name] for name in spec["tools"]}
    return AgentDefinition(instructions, tools, context)


def _read_tools(tools_dir: Path) -> dict[str, Tool]:
    tools = [
        Tool.model_validate(tool)
        for path in sorted(tools_dir.glob("*.json"))
        for tool in json.loads(path.read_text(encoding="utf-8"))["tools"]
    ]
    return {tool.name: tool for tool in tools}
