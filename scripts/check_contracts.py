#!/usr/bin/env python3
"""계약 검사.

contracts/의 JSON Schema와 OpenAPI(진입 API, 승인 창구, 실행 서비스)의 문법,
그 안의 예시, 도구 파일을 확인한다.
packages/agent-defs/에 에이전트 정의가 있으면 스키마, id, 도구 이름도 확인한다.
인자로 다른 뿌리 디렉터리를 줄 수 있다(시험에서 쓴다).
"""

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, best_match
from jsonschema.protocols import Validator
from openapi_spec_validator import OpenAPIV31SpecValidator
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource, Unresolvable
from referencing.jsonschema import DRAFT202012

FORMATS = Draft202012Validator.FORMAT_CHECKER
OPENAPI = (
    "api/openapi.yaml",
    "approvals/openapi.yaml",
    "approvals/writer.openapi.yaml",
    "console/openapi.yaml",
)
TOOL_REQUIRED = {"name", "description", "inputSchema", "outputSchema", "annotations"}


class Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.errors: list[str] = []
        self.examples = 0
        self.schemas: dict[str, dict[str, Any]] = {}

    def err(self, path: Path, message: str) -> None:
        self.errors.append(f"{path.relative_to(self.root)}: {message}")

    def load(self, path: Path) -> Any:
        try:
            text = path.read_text(encoding="utf-8")
            return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
        except FileNotFoundError:
            self.err(path, "파일이 없다")
        except (ValueError, yaml.YAMLError) as exc:
            self.err(path, f"읽을 수 없다: {exc}")
        return None

    def check_value(self, path: Path, where: str, validator: Validator, value: Any) -> None:
        error = best_match(validator.iter_errors(value))
        if error is not None:
            self.err(path, f"{where}: {error.json_path}: {error.message}")

    def check_schema(self, path: Path, where: str, schema: Any) -> bool:
        """스키마 하나의 문법과, 그 안에 적힌 예시를 확인한다."""
        if not isinstance(schema, dict):
            self.err(path, f"{where}: 스키마가 객체가 아니다")
            return False
        try:
            Draft202012Validator.check_schema(schema, format_checker=FORMATS)  # ty: ignore[unknown-argument]
        except SchemaError as exc:
            self.err(path, f"{where}: 스키마 문법 오류: {exc.json_path}: {exc.message}")
            return False
        return self.check_document(path, where, schema)

    def retrieve(self, uri: str) -> Resource[Any]:
        """다른 파일을 가리키는 $ref를 푼다. contracts/ 안의 파일만 읽는다."""
        parsed = urlsplit(uri)
        path = Path(unquote(parsed.path)).resolve()
        contracts = self.root / "contracts"
        if parsed.scheme != "file" or not path.is_relative_to(contracts) or not path.is_file():
            raise NoSuchResource(ref=uri)
        try:
            text = path.read_text(encoding="utf-8")
            document = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
        except (ValueError, yaml.YAMLError) as exc:
            raise NoSuchResource(ref=uri) from exc
        return DRAFT202012.create_resource(document)

    def registry_for(self, path: Path, document: dict[str, Any]) -> tuple[Any, str]:
        # $id가 없는 문서(OpenAPI)는 파일의 자리를 기준으로 삼는다.
        # 옆 파일을 가리키는 $ref도 풀리게 하려는 것이다.
        uri = document.get("$id", path.as_uri())
        registry = Registry(retrieve=self.retrieve).with_resource(
            uri, DRAFT202012.create_resource(document)
        )
        return registry, uri

    def check_refs(self, path: Path, where: str, document: dict[str, Any]) -> bool:
        """문서 안의 $ref가 모두 풀리는지 확인한다."""
        registry, uri = self.registry_for(path, document)
        resolver = registry.resolver(uri)
        intact = True
        for pointer, node in walk(document):
            if isinstance(node.get("$ref"), str):
                try:
                    resolver.lookup(node["$ref"])
                except Unresolvable:
                    self.err(path, f"{where}{pointer}: $ref를 풀 수 없다: {node['$ref']}")
                    intact = False
        return intact

    def check_document(self, path: Path, where: str, document: dict[str, Any]) -> bool:
        """문서 안의 $ref가 모두 풀리는지, examples가 자기 스키마에 맞는지 확인한다."""
        if not self.check_refs(path, where, document):
            return False
        registry, uri = self.registry_for(path, document)
        nodes = list(walk(document))
        for pointer, node in nodes:
            # OpenAPI의 미디어 타입은 schema와 example을 나란히 둔다.
            if isinstance(node.get("schema"), dict):
                validator = validator_at(registry, uri, f"{pointer}/schema")
                examples = [node["example"]] if "example" in node else []
                examples += [
                    item["value"] for item in node.get("examples", {}).values() if "value" in item
                ]
                for example in examples:
                    self.check_media_example(path, f"{where}{pointer}", example, validator)
            elif isinstance(node.get("examples"), list):
                validator = validator_at(registry, uri, pointer)
                for index, example in enumerate(node["examples"]):
                    self.examples += 1
                    self.check_value(path, f"{where}{pointer}/examples/{index}", validator, example)
        return True

    def check_media_example(
        self, path: Path, where: str, example: Any, validator: Validator
    ) -> None:
        self.examples += 1
        self.check_value(path, f"{where}/example", validator, example)
        if not where.endswith("text~1event-stream") or not isinstance(example, str):
            return
        # SSE의 data는 이벤트 스키마를 따르고 id, event와 같은 값을 담는다.
        event_schema = self.schemas.get("harness/event.schema.json")
        fields = dict(line.split(": ", 1) for line in example.splitlines() if ": " in line)
        try:
            data = json.loads(fields["data"])
        except (KeyError, ValueError) as exc:
            self.err(path, f"{where}/example: data를 읽을 수 없다: {exc!r}")
            return
        if event_schema is None:  # 스키마의 문제는 이미 알렸다
            return
        event_validator = Draft202012Validator(event_schema, format_checker=FORMATS)
        self.check_value(path, f"{where}/example", event_validator, data)
        if isinstance(data, dict) and (fields.get("id"), fields.get("event")) != (
            str(data.get("seq")),
            data.get("type"),
        ):
            self.err(path, f"{where}/example: id, event가 data의 seq, type과 다르다")

    def check_openapi(self, path: Path) -> None:
        spec = self.load(path)
        if spec is None:
            return
        if not isinstance(spec, dict):
            self.err(path, "OpenAPI 문서가 객체가 아니다")
            return
        # 참조를 먼저 본다. 문법 검사는 풀리지 않는 $ref를 만나면 오류를 내지 않고 죽는다.
        if not self.check_refs(path, "", spec):
            return
        error = best_match(OpenAPIV31SpecValidator(spec, base_uri=path.as_uri()).iter_errors())
        if error is not None:
            self.err(path, f"OpenAPI 문법 오류: {error.json_path}: {error.message}")
            return
        self.check_document(path, "", spec)

    def check_tools(self) -> set[str]:
        """도구 파일을 확인하고 도구 이름을 모은다."""
        names: set[str] = set()
        files = sorted((self.root / "contracts/tools").glob("*.json"))
        if not files:
            self.errors.append("contracts/tools: 도구 파일이 없다")
        for path in files:
            document = self.load(path)
            if document is None:
                continue
            tools = document.get("tools") if isinstance(document, dict) else None
            if not isinstance(tools, list) or not tools:
                self.err(path, "tools는 비어 있지 않은 목록이어야 한다")
                continue
            if document.get("server") != path.stem:
                self.err(path, f"server({document.get('server')})가 파일 이름과 다르다")
            for index, tool in enumerate(tools):
                if not isinstance(tool, dict) or set(tool) != TOOL_REQUIRED:
                    self.err(path, f"tools/{index}: 항목은 {sorted(TOOL_REQUIRED)}여야 한다")
                    continue
                name = tool["name"]
                if not isinstance(name, str) or not name:
                    self.err(path, f"tools/{index}: name이 비어 있다")
                    continue
                if name in names:
                    self.err(path, f"도구 이름이 겹친다: {name}")
                names.add(name)
                if not isinstance(tool["description"], str) or not tool["description"]:
                    self.err(path, f"{name}: description이 비어 있다")
                for key in ("inputSchema", "outputSchema"):
                    schema = tool[key]
                    if self.check_schema(path, f"{name}.{key}", schema) and (
                        schema.get("type") != "object"
                    ):
                        self.err(path, f"{name}.{key}: type이 object가 아니다")
        return names

    def check_agent_defs(self, tool_names: set[str]) -> int:
        base = self.root / "packages/agent-defs"
        files = [path / "agent.yaml" for path in sorted(base.glob("*")) if path.is_dir()]
        validator = Draft202012Validator(
            self.schemas["agent-def/agent.schema.json"], format_checker=FORMATS
        )
        for path in files:
            before = len(self.errors)
            definition = self.load(path)
            if len(self.errors) > before:
                continue
            self.check_value(path, "agent.yaml", validator, definition)
            if len(self.errors) > before:
                continue
            if definition["id"] != path.parent.name:
                self.err(path, f"id({definition['id']})가 디렉터리 이름과 다르다")
            for name in definition["tools"]:
                if name not in tool_names:
                    self.err(path, f"contracts/tools/에 없는 도구다: {name}")
            if not (path.parent / "AGENTS.md").is_file():
                self.err(path, "같은 자리에 AGENTS.md가 없다")
        return len(files)

    def run(self) -> int:
        contracts = self.root / "contracts"
        schemas = sorted(contracts.rglob("*.schema.json"))
        if not schemas:
            self.errors.append("contracts: JSON Schema가 없다")
        for path in schemas:
            schema = self.load(path)
            if schema is not None and self.check_schema(path, "", schema):
                self.schemas[path.relative_to(contracts).as_posix()] = schema
        for name in ("agent-def/agent.schema.json", "harness/event.schema.json"):
            if not (contracts / name).is_file():
                self.err(contracts / name, "파일이 없다")
        for name in OPENAPI:
            self.check_openapi(contracts / name)
        self.load(contracts / "gateway/reference-config.yaml")
        tool_names = self.check_tools()
        # 정의는 계약에 비추어 보므로 계약이 온전할 때만 본다.
        agents = self.check_agent_defs(tool_names) if not self.errors else 0

        if self.errors:
            print(f"계약 검사 실패: {len(self.errors)}건")
            for line in self.errors:
                print(f"  - {line}")
            return 1
        print(
            f"계약 검사 통과 (스키마 {len(schemas)}, 예시 {self.examples}, "
            f"도구 {len(tool_names)}, 에이전트 정의 {agents})"
        )
        return 0


def validator_at(registry: Any, uri: str, pointer: str) -> Validator:
    """문서 안의 한 자리를 스키마로 쓴다. 그 안의 #/... 참조는 문서 전체를 기준으로 풀린다."""
    schema = {"$ref": f"{uri}#{quote(pointer, safe='/~')}"}
    return Draft202012Validator(schema, registry=registry, format_checker=FORMATS)


def walk(node: Any, pointer: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    if isinstance(node, dict):
        yield pointer, node
        for key, value in node.items():
            yield from walk(value, f"{pointer}/{str(key).replace('~', '~0').replace('/', '~1')}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk(value, f"{pointer}/{index}")


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    sys.exit(Checker(root.resolve()).run())
