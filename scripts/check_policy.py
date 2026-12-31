#!/usr/bin/env python3
"""정책 패키지의 검사.

contracts/policy/README.md의 "검사" 일곱을 본다.

1. 자료가 org.schema.json에, 통제 선언이 controls.schema.json에 맞는다.
2. 자료의 owns에 든 부서가 모두 컨텍스트 패키지에 정의된 부서의 이름이다.
3. identity_source가 token이면 users가 비어 있다.
   자료는 구성마다 하나씩 둘이다. 단계 1의 data/는 policy_data, 단계 2의 data-token/은 token이고
   두 자료의 한도가 같다.
4. 허용된 도구(운영 설정과 시험 설정의 allow) 가운데 readOnlyHint가 true가 아닌 것은
   모두 통제 선언에 있다.
5. 통제 선언의 도구는 모두 contracts/tools/에 있는 도구다.
6. Rego의 시험(opa test)이 통과한다.
7. 컨텍스트 패키지에 행동 계약이 있는 도구와 통제 선언의 도구가 같다.

더 보는 것이 하나 있다. contracts/policy/의 예에 든 data_version이 data/의 자료의 판과 같다.

OPA 실행 파일은 --opa나 환경 변수 OPA_BIN으로 받고, 없으면 scripts/fetch-opa.sh로 받는다.
받지 못하면 실패한다. 건너뛰지 않는다.
인자로 다른 뿌리 디렉터리를 줄 수 있다(시험에서 쓴다).
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

REPOSITORY = Path(__file__).resolve().parent.parent
POLICY = Path("packages/policy")
DATA_FILE = Path("aiagenthub/org/data.json")
DATA = POLICY / "data" / DATA_FILE
# 자료의 디렉터리와 그 identity_source. 구성은 둘 가운데 하나만 OPA에 붙인다.
# 두 디렉터리의 방식이 바뀌어 있으면 구성이 맞게 붙여도 다른 방식의 자료가 붙는다.
SOURCES = {"data": "policy_data", "data-token": "token"}
CONTROLS = POLICY / "controls.yaml"
# opa run과 opa test에 넘기는 경로. 디렉터리 전체를 넘기지 않는다. 통제 선언이 자료로 읽힌다.
POLICY_PATHS = ("transfer.rego", "authz.rego", "data")
TESTS = "tests"
# 허용 규칙을 읽는 설정. 운영 설정과 시험 설정이다.
# 둘의 모양은 services/gateway/check_config.py가 본다.
CONFIGS = (Path("services/gateway/config.yaml"), Path("services/gateway/config.test.yaml"))
# allow 규칙의 모양. contracts/gateway/reference-config.yaml의 "에이전트마다 한 줄"과 같다.
ALLOW = re.compile(
    r'jwt\.act\.sub == "[a-z0-9][a-z0-9._-]{0,63}" && mcp\.tool\.name in \[(?P<tools>[^\]]*)\]'
)
TOOL = re.compile(r'"([a-z0-9_]{1,64})"')
OPA_TIMEOUT_SECONDS = 120


class Checker:
    def __init__(self, root: Path, opa: str | None) -> None:
        self.root = root
        self.opa = opa
        self.errors: list[str] = []

    def err(self, path: Path | str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def load(self, path: Path) -> Any:
        """파일을 읽는다. 읽지 못하면 오류를 적고 None을 돌려준다."""
        try:
            text = (self.root / path).read_text(encoding="utf-8")
            if path.suffix == ".json":
                return json.loads(text, object_pairs_hook=no_duplicate_keys)
            return yaml.load(text, Loader=UniqueKeyLoader)  # noqa: S506 SafeLoader를 물려받았다
        except FileNotFoundError:
            self.err(path, "파일이 없다")
        except (OSError, ValueError, yaml.YAMLError) as exc:
            self.err(path, f"읽을 수 없다: {exc}")
        return None

    def conforms(self, path: Path, value: Any, schema_name: str) -> bool:
        schema_path = Path("contracts/policy") / schema_name
        schema = self.load(schema_path)
        if schema is None:
            return False
        error = best_match(Draft202012Validator(schema).iter_errors(value))
        if error is not None:
            self.err(path, f"{schema_name}에 맞지 않는다: {error.json_path}: {error.message}")
            return False
        return True

    def departments(self) -> set[str] | None:
        """컨텍스트 패키지들에 정의된 부서의 이름."""
        names: set[str] = set()
        packages = sorted((self.root / "packages/context").glob("*/package.yaml"))
        if not packages:
            self.err("packages/context", "컨텍스트 패키지가 없어 부서의 이름을 견줄 수 없다")
            return None
        for package in packages:
            relative = package.relative_to(self.root)
            document = self.load(relative)
            if document is None:
                return None
            try:
                values = document["dimensions"]["department"]["values"]
            except (KeyError, TypeError):
                continue
            if not isinstance(values, list) or not all(isinstance(name, str) for name in values):
                self.err(relative, "dimensions.department.values가 글의 목록이 아니다")
                return None
            names.update(values)
        if not names:
            self.err("packages/context", "부서(dimensions.department)를 정의한 패키지가 없다")
            return None
        return names

    def check_data(self) -> Any:
        """검사 1(자료), 2, 3. 두 자료를 본다. 형식에 맞는 data/의 자료를 돌려준다."""
        checked = {name: self.check_org(name, source) for name, source in SOURCES.items()}
        limits = {
            name: org["transfer"]["per_request_limit"]
            for name, org in checked.items()
            if org is not None
        }
        if len(set(limits.values())) > 1:
            shown = ", ".join(f"{name}/ {limit}" for name, limit in limits.items())
            self.err(POLICY, f"두 자료의 한도(transfer.per_request_limit)가 다르다: {shown}")
        return checked["data"]

    def check_org(self, name: str, source: str) -> Any:
        """자료 하나. 형식에 맞지 않으면 None이다."""
        directory = POLICY / name
        file = directory / DATA_FILE
        # OPA는 디렉터리 아래의 모든 파일을 읽는다. 자료는 한 파일이어야 한다.
        for extra in sorted(p for p in (self.root / directory).rglob("*") if p.is_file()):
            if extra != self.root / file:
                self.err(extra.relative_to(self.root), "정책의 자료는 data.json 하나여야 한다")
        org = self.load(file)
        if org is None or not self.conforms(file, org, "org.schema.json"):
            return None
        departments = self.departments()
        if departments is not None:
            for user, entry in org["users"].items():
                for department in entry["owns"]:
                    if department not in departments:
                        self.err(
                            file,
                            f"users.{user}.owns: 컨텍스트 패키지에 정의된 부서가 아니다: "
                            f"{department}",
                        )
        if org["identity_source"] == "token" and org["users"]:
            self.err(file, "identity_source가 token인데 users가 비어 있지 않다")
        if org["identity_source"] != source:
            self.err(file, f"{name}/의 identity_source는 {source}여야 한다")
        return org

    def tools(self) -> dict[str, bool] | None:
        """도구 계약의 도구마다 읽기 전용인지.

        readOnlyHint가 글자 그대로 true일 때만 읽기 전용이다.
        """
        found: dict[str, bool] = {}
        files = sorted((self.root / "contracts/tools").glob("*.json"))
        if not files:
            self.err("contracts/tools", "도구 계약이 없다")
            return None
        for file in files:
            relative = file.relative_to(self.root)
            document = self.load(relative)
            if document is None:
                return None
            try:
                for tool in document["tools"]:
                    read_only = tool["annotations"].get("readOnlyHint") is True
                    # 같은 이름이 둘이면 하나라도 쓰기인 쪽으로 읽는다.
                    found[tool["name"]] = found.get(tool["name"], True) and read_only
            except (KeyError, TypeError, AttributeError):
                self.err(relative, "tools의 name과 annotations를 읽을 수 없다")
                return None
        return found

    def allowed_tools(self) -> dict[str, set[Path]] | None:
        """어느 에이전트에든 허용된 도구와, 그것을 허용한 설정."""
        allowed: dict[str, set[Path]] = {}
        intact = True
        for config in CONFIGS:
            document = self.load(config)
            if document is None:
                intact = False
                continue
            expressions = list(values_of(document, "allow"))
            if not expressions:
                self.err(config, "allow 규칙이 없다. 허용된 도구를 읽을 수 없다")
                intact = False
            for expression in expressions:
                match = ALLOW.fullmatch(expression) if isinstance(expression, str) else None
                names = TOOL.findall(match["tools"]) if match else []
                # 읽지 못한 규칙은 무엇을 허용하는지 모른다. 통과시키지 않는다.
                if match is None or json.dumps(names)[1:-1] != match["tools"]:
                    self.err(config, f"allow 규칙의 모양을 읽을 수 없다: {expression}")
                    intact = False
                    continue
                for name in names:
                    allowed.setdefault(name, set()).add(config)
        return allowed if intact else None

    def contract_tools(self) -> dict[str, set[Path]] | None:
        """컨텍스트 패키지에 행동 계약이 있는 도구와, 그 계약이 든 패키지.

        검사 서비스가 뜰 때 읽는 것(패키지마다 contracts의 tool)과 같은 자리를 읽는다.
        """
        found: dict[str, set[Path]] = {}
        packages = sorted((self.root / "packages/context").glob("*/package.yaml"))
        if not packages:
            self.err("packages/context", "컨텍스트 패키지가 없어 행동 계약을 견줄 수 없다")
            return None
        for package in packages:
            relative = package.relative_to(self.root)
            before = len(self.errors)
            document = self.load(relative)
            if not isinstance(document, dict):
                # 빈 파일이나 목록이면 계약이 있는지 알 수 없다. 읽지 못한 것은 load가 이미 적었다.
                if len(self.errors) == before:
                    self.err(relative, "객체가 아니다. 행동 계약을 읽을 수 없다")
                return None
            contracts = document.get("contracts")
            if contracts is None:
                continue
            try:
                names = [body["tool"] for body in contracts.values()]
            except (KeyError, TypeError, AttributeError):
                names = [None]
            for name in names:
                if not isinstance(name, str):
                    # 읽지 못한 계약은 어느 도구에 걸리는지 모른다. 통과시키지 않는다.
                    self.err(relative, "contracts의 tool을 읽을 수 없다")
                    return None
                found.setdefault(name, set()).add(relative)
        return found

    def check_contracts(self, declared: set[str]) -> None:
        """검사 7. 어긋난 채로는 검사 서비스가 뜨지 않는다(contracts/gateway/README.md).

        계약이 있는 도구가 선언에 없으면 그 도구는 정책 없이, 선언된 도구에 계약이 없으면
        계약의 검사 없이 지나갈 수 있어서다. 뜬 뒤가 아니라 병합 전에 알게 한다.
        """
        contracted = self.contract_tools()
        if contracted is None:
            return
        for name in sorted(set(contracted) - declared):
            where = ", ".join(sorted(str(package) for package in contracted[name]))
            self.err(CONTROLS, f"행동 계약이 있는 도구가 통제 선언에 없다: {name} ({where})")
        for name in sorted(declared - set(contracted)):
            self.err(CONTROLS, f"선언된 도구의 행동 계약이 컨텍스트 패키지에 없다: {name}")

    def check_controls(self) -> None:
        """검사 1(통제 선언), 4, 5, 7."""
        controls = self.load(CONTROLS)
        declared: set[str] | None = None
        if controls is not None and self.conforms(CONTROLS, controls, "controls.schema.json"):
            declared = set(controls["tools"])
        tools = self.tools()
        allowed = self.allowed_tools()
        if declared is not None:
            self.check_contracts(declared)
        if declared is None or tools is None:
            return
        for name in sorted(declared - set(tools)):
            self.err(CONTROLS, f"contracts/tools/에 없는 도구다: {name}")
        if allowed is None:
            return
        for name, configs in sorted(allowed.items()):
            # 도구 계약에 없는 이름은 읽기 전용인지 모른다. 쓰기 도구로 본다.
            if not tools.get(name, False) and name not in declared:
                where = ", ".join(sorted(str(config) for config in configs))
                self.err(
                    CONTROLS,
                    f"허용된 쓰기 도구가 통제 선언에 없다: {name} ({where}의 allow)",
                )

    def check_examples(self, org: Any) -> None:
        """contracts/policy/의 예에 든 data_version이 자료의 판과 같은지 본다."""
        version = data_version(org)
        for schema_path in sorted((self.root / "contracts/policy").glob("*.schema.json")):
            relative = schema_path.relative_to(self.root)
            schema = self.load(relative)
            examples = schema.get("examples", []) if isinstance(schema, dict) else []
            for index, example in enumerate(examples):
                found = example.get("data_version") if isinstance(example, dict) else None
                if found is not None and found != version:
                    self.err(
                        relative,
                        f"examples/{index}: data_version이 자료의 판과 다르다. "
                        f"자료의 판은 {version}",
                    )

    def check_rego(self) -> None:
        """검사 6. 문법(opa check --strict)과 시험(opa test)."""
        opa = self.opa or fetch_opa()
        if opa is None:
            self.err("scripts/fetch-opa.sh", "OPA 실행 파일을 받지 못했다. Rego를 시험하지 못했다")
            return
        policy = self.root / POLICY
        paths = [*POLICY_PATHS, TESTS]
        missing = [name for name in paths if not (policy / name).exists()]
        if missing:
            self.err(POLICY, f"없다: {', '.join(missing)}")
            return
        if not list((policy / TESTS).glob("*_test.rego")):
            self.err(POLICY / TESTS, "Rego의 시험(*_test.rego)이 없다")
            return
        for name, arguments in (
            ("opa check", ["check", "--strict", *paths]),
            ("opa test", ["test", "--fail-on-empty", *paths]),
        ):
            try:
                result = subprocess.run(  # noqa: S603 받은 실행 파일에 고정된 인자를 준다
                    [opa, *arguments],
                    cwd=policy,
                    capture_output=True,
                    text=True,
                    timeout=OPA_TIMEOUT_SECONDS,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                self.err(POLICY, f"{name}을(를) 돌리지 못했다: {exc}")
                return
            if result.returncode != 0:
                output = (result.stdout + result.stderr).strip()
                self.err(POLICY, f"{name} 실패:\n{indent(output)}")
                return
            if name == "opa test":
                lines = result.stdout.strip().splitlines()
                self.rego_tests = lines[-1] if lines else ""

    rego_tests = ""

    def run(self) -> int:
        org = self.check_data()
        self.check_controls()
        if org is not None:
            self.check_examples(org)
        self.check_rego()
        if self.errors:
            print(f"정책 검사 실패: {len(self.errors)}건")
            for line in self.errors:
                print(f"  - {line}")
            return 1
        print(f"정책 검사 통과 (사용자 {len(org['users'])}, Rego 시험 {self.rego_tests})")
        return 0


def data_version(org: Any) -> str:
    """자료의 판. OPA의 crypto.sha256(json.marshal(자료))와 같은 값이다."""
    text = json.dumps(org, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """같은 키가 두 번 든 JSON을 받지 않는다. 파이썬과 OPA가 다른 값을 읽을 수 있다."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"같은 키가 두 번 있다: {key}")
        result[key] = value
    return result


class UniqueKeyLoader(yaml.SafeLoader):
    """같은 키가 두 번 든 YAML을 받지 않는다."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise yaml.YAMLError(f"같은 키가 두 번 있다: {key}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def values_of(node: Any, key: str) -> Iterator[Any]:
    """문서 어디에 있든 그 키의 값을 모두 낸다."""
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            else:
                yield from values_of(value, key)
    elif isinstance(node, list):
        for item in node:
            yield from values_of(item, key)


def fetch_opa() -> str | None:
    result = subprocess.run(  # noqa: S603 저장소의 스크립트다
        [str(REPOSITORY / "scripts/fetch-opa.sh")], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        return None
    return result.stdout.strip()


def indent(text: str) -> str:
    return "\n".join(f"      {line}" for line in text.splitlines())


def main() -> int:
    parser = argparse.ArgumentParser(description="정책 패키지의 검사")
    parser.add_argument("root", nargs="?", type=Path, default=REPOSITORY)
    parser.add_argument("--opa", default=os.environ.get("OPA_BIN") or None)
    arguments = parser.parse_args()
    return Checker(arguments.root.resolve(), arguments.opa).run()


if __name__ == "__main__":
    sys.exit(main())
