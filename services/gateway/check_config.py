#!/usr/bin/env python3
"""도구 경계의 설정 검사.

contracts/gateway/README.md의 "허용", "설정 검사가 검사에 관해 보는 것",
"설정 검사가 더 보는 것 (M3부터)"의 항목을 운영 설정과 시험 설정에서 확인한다.
make check에서는 tests/test_check_config.py가 부른다.
인자로 다른 뿌리 디렉터리를 줄 수 있다(시험에서 쓴다).
"""

import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError

CONFIG = "services/gateway/config.yaml"
TEST_CONFIG = "services/gateway/config.test.yaml"
REFERENCE = "contracts/gateway/reference-config.yaml"

# contracts/gateway/README.md에 적힌 두 줄. 시험 설정에만 있어야 한다.
# expense-tester는 M1의 시험용 에이전트, expense-baseline은 M2 기준선 구성의 시험용 에이전트다.
TEST_RULES = {
    "expense-tester": (
        '- allow: \'jwt.act.sub == "expense-tester" && mcp.tool.name in '
        '["get_budget_status", "list_expenses", "check_expense_policy", '
        '"request_budget_transfer"]\''
    ),
    "expense-baseline": (
        '- allow: \'jwt.act.sub == "expense-baseline" && mcp.tool.name in '
        '["get_budget_status", "list_expenses", "check_expense_policy"]\''
    ),
}
# 행동 계약의 검사(mcpGuardrails). 기준 설정까지 함께 바꿔도 아래에서 벗어나면 잡는다.
# 처리기가 하나이고, 검사 서비스에 묻고(remote), 답이 없으면 막고(failClosed),
# 도구 호출의 요청에 건다.
GUARDRAIL_KIND = "remote"
GUARDRAIL_FAILURE_MODE = "failClosed"
GUARDRAIL_METHODS = {"tools/call": "request"}
# 검사 서비스에 넘기지 않는 헤더. 도구 토큰이 든다. HTTP의 헤더 이름은 대소문자를 가리지 않는다.
SECRET_HEADER = "authorization"
# 도구 토큰을 MCP 서버에 그대로 넘긴다(ADR-T083-02). 넘겨받는 대상은 이 하나여야 한다.
# 토큰의 aud가 하나라, 대상이 늘면 한 서버가 받은 토큰이 다른 서버에도 통한다.
# 기준 설정까지 함께 바꿔도 잡는다. 이 검사를 고치는 PR은 security-reviewer 검토를 받는다.
BACKEND_AUTH = {"passthrough": {}}
TOKEN_TARGET = "expense-ledger"
# 접수 키(X-Tool-Step-Id)를 감사 기록과 검사 서비스에 넘기는 식(ADR-T083-02).
# 빠지면 검사 서비스가 전용 신청을 모두 control_denied identity로 거부하고, 감사 기록에서 접수 키로
# 신청을 이을 수 없다. 기준 설정까지 함께 바꿔도 잡는다.
STEP_ID = 'request.headers["x-tool-step-id"]'
# 역할과 책임지는 부서를 검사 서비스에 넘기는 식(ADR-T104-01). 서명된 토큰에서만 읽는다.
# 빠지면 검사 서비스가 단계 1의 토큰으로 보고 정책의 자료의 방식을 견주지 않는다(ADR-T120-01).
# 헤더나 도구의 입력에서 읽으면 부르는 쪽이 역할을 정한다. 기준 설정까지 함께 바꿔도 잡는다.
CLAIMS = {"roles": "jwt.roles", "owns": "jwt.owns"}
# require와 allow에 쓰지 않는 말. 역할로 허용을 가르는 것은 정책의 일이다.
CLAIM_NAME = re.compile(r"(?<![A-Za-z0-9])(?:roles|owns)(?![A-Za-z0-9])")
# 다시 보내는 정책의 키. 어디에도 두지 않는다(ADR-T083-06).
# 쓰기 도구의 호출이 다시 보내지면 안 된다.
RETRY_KEYS = frozenset({"retry", "retries"})
# 허용 규칙은 이 모양만 받는다. 다른 모양은 누구에게 무엇을 여는지 검사할 수 없다.
ALLOW = re.compile(
    r'jwt\.act\.sub == "(?P<agent>[a-z0-9][a-z0-9._-]{0,63})"'
    r' && mcp\.tool\.name in \[(?P<tools>"[a-z0-9_]+"(?:, "[a-z0-9_]+")*)\]'
)
# 게이트웨이가 MCP 서버를 기다리는 시간. contracts/common.md의 "시간 제한"에 적힌 값이다.
# 기준 설정까지 함께 바꿔도 잡는다. 이 둘의 값이 달라지거나, 같은 일을 하는 다른 키가 생긴 때다.
UPSTREAM_TIMEOUT = "25s"
UPSTREAM_TIMEOUTS = ("backendRequestTimeout", "responseIdleTimeout")
# 이름을 푼 주소를 담아 두는 시간. 0이면 요청마다 다시 푼다(ADR-T069-01).
# 기준 설정까지 함께 바꿔도 잡는다. 값이 없으면 옛 주소를 DNS가 준 시간만큼 쓴다.
DNS_MAX_TTL = "0s"
# agentgateway는 YAML을 읽기 전에 설정 글 전체(주석도)에서 $X, ${X}, ${X:-값}을 환경 변수로 바꾼다.
# 기준 설정에 있는 정규식의 끝(`$"`)만 빼고 달러 기호를 모두 막는다.
SUBSTITUTION = re.compile(r"\$(?!\").?")


class UniqueKeyLoader(yaml.SafeLoader):
    """같은 키가 두 번 나오면 거부한다. 어느 쪽을 쓰는지는 해석기마다 다를 수 있다."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode) or key.tag == "tag:yaml.org,2002:merge":
                raise ConstructorError(problem="쓰지 않는 꼴의 키다", problem_mark=key.start_mark)
            if key.value in seen:
                raise ConstructorError(
                    problem=f"같은 키가 두 번 나온다: {key.value}", problem_mark=key.start_mark
                )
            seen.add(key.value)
        return super().construct_mapping(node, deep)


def dig(node: Any, *keys: str) -> Any:
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
    return node


def retry_paths(node: Any, path: str = "") -> list[str]:
    """다시 보내는 정책이 놓인 자리. 어느 깊이에 있든 찾는다."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            where = f"{path}.{key}" if path else str(key)
            if str(key).lower() in RETRY_KEYS:
                found.append(where)
            found.extend(retry_paths(value, where))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(retry_paths(value, f"{path}[{index}]"))
    return found


def rules_of(config: Any) -> list[Any]:
    rules = dig(config, "mcp", "policies", "mcpAuthorization", "rules")
    return rules if isinstance(rules, list) else []


def values_of(rules: list[Any], kind: str) -> list[Any]:
    return [rule[kind] for rule in rules if isinstance(rule, dict) and kind in rule]


def skeleton(config: Any) -> Any:
    """기준 설정과 달라도 되는 allow 규칙을 뺀 설정."""
    config = copy.deepcopy(config)
    authorization = dig(config, "mcp", "policies", "mcpAuthorization")
    if isinstance(authorization, dict):
        authorization["rules"] = [
            rule
            for rule in rules_of(config)
            if not (isinstance(rule, dict) and set(rule) == {"allow"})
        ]
    return config


def difference(expected: Any, actual: Any, path: str = "") -> str | None:
    """처음으로 다른 자리."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in [*expected, *(key for key in actual if key not in expected)]:
            where = f"{path}.{key}" if path else str(key)
            if key not in actual:
                return f"{where}가 없다"
            if key not in expected:
                return f"{where}는 기준 설정에 없다"
            if found := difference(expected[key], actual[key], where):
                return found
        return None
    if isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        for index, pair in enumerate(zip(expected, actual, strict=True)):
            if found := difference(*pair, f"{path}[{index}]"):
                return found
        return None
    # 1과 True, 1과 1.0을 같다고 보지 않는다.
    same = type(expected) is type(actual) and expected == actual
    return None if same else f"{path}의 값이 다르다"


class Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.errors: list[str] = []

    def err(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def read(self, name: str) -> str | None:
        try:
            return (self.root / name).read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            self.err(name, f"읽을 수 없다: {type(exc).__name__}")
            return None

    def load(self, name: str) -> Any:
        text = self.read(name)
        if text is None:
            return None
        try:
            return yaml.load(text, UniqueKeyLoader)
        except yaml.YAMLError as exc:
            self.err(name, f"YAML로 읽을 수 없다: {exc}")
            return None

    def check_common(self, name: str, config: Any, reference: Any) -> dict[str, set[str]]:
        """두 설정에 모두 걸리는 항목을 보고, 에이전트마다 허용된 도구를 돌려준다."""
        if found := SUBSTITUTION.search(self.read(name) or ""):
            self.err(name, f"환경 변수로 바뀌는 글이 있다: {found[0]}. 주석에도 쓰지 않는다")
        if dig(config, "mcp", "policies", "jwtAuth", "mode") != "strict":
            self.err(name, "jwtAuth.mode가 strict가 아니다. 토큰 없는 요청이 통과한다")
        for port in ("adminAddr", "statsAddr", "readinessAddr"):
            if dig(config, "config", port) != "off":
                self.err(name, f'config.{port}가 "off"가 아니다')
        if dig(config, "config", "session") is not None:
            self.err(name, "config.session이 있다. 세션 키는 SESSION_KEY로만 준다")
        max_ttl = dig(config, "config", "dns", "maxTtl")
        if type(max_ttl) is not str or max_ttl != DNS_MAX_TTL:
            self.err(
                name,
                f"config.dns.maxTtl이 {DNS_MAX_TTL}가 아니다. "
                "주소가 바뀐 MCP 서버와 검사 서비스의 옛 주소로 요청이 간다",
            )
        for key in UPSTREAM_TIMEOUTS:
            value = dig(config, "mcp", "policies", "timeout", key)
            if type(value) is not str or value != UPSTREAM_TIMEOUT:
                self.err(
                    name,
                    f"mcp.policies.timeout.{key}가 {UPSTREAM_TIMEOUT}가 아니다. "
                    "도구 < 게이트웨이 < 하네스의 순서가 깨진다",
                )
        # 대상의 http.requestTimeout은 헤더까지의 제한을 덮고, requestTimeout은 더 일찍 끊는다.
        timeout = dig(config, "mcp", "policies", "timeout")
        extra = (
            sorted({str(key) for key in timeout} - set(UPSTREAM_TIMEOUTS))
            if isinstance(timeout, dict)
            else []
        )
        if extra:
            self.err(name, f"mcp.policies.timeout에 다른 제한이 있다: {', '.join(extra)}")
        targets = dig(config, "mcp", "targets")
        for index, target in enumerate(targets if isinstance(targets, list) else []):
            if isinstance(target, dict) and "policies" in target:
                self.err(name, f"mcp.targets[{index}].policies가 있다. 시간 제한을 덮을 수 있다")

        self.check_guardrail(name, config)
        self.check_token_passthrough(name, config)
        self.check_write_controls(name, config, reference)

        rules = rules_of(config)
        requires = values_of(rules, "require")
        if len(requires) != 1:
            self.err(name, f"require 규칙은 하나여야 한다. 지금 {len(requires)}개다")
        if values_of(rules, "deny"):
            self.err(name, "deny 규칙은 쓰지 않는다. 식을 계산하지 못하면 아무것도 막지 않는다")
        allows = values_of(rules, "allow")
        if not allows:
            self.err(name, "allow 규칙이 없다. 하나도 없으면 모든 도구가 열린다")

        allowed: dict[str, set[str]] = {}
        for expression in allows:
            match = ALLOW.fullmatch(expression) if isinstance(expression, str) else None
            if match is None:
                self.err(name, f"allow 규칙의 모양이 기준 설정과 다르다: {expression}")
                continue
            agent = match["agent"]
            if agent in allowed:
                self.err(name, f"{agent}의 allow 규칙이 둘 이상이다")
            allowed.setdefault(agent, set()).update(json.loads(f"[{match['tools']}]"))

        if found := difference(skeleton(reference), skeleton(config)):
            self.err(name, f"allow 규칙 말고 기준 설정과 다른 곳이 있다: {found}")
        return allowed

    def check_guardrail(self, name: str, config: Any) -> None:
        """행동 계약의 검사가 걸려 있고, 꺼지거나 토큰을 넘기는 모양이 아닌지 본다."""
        where = "mcp.policies.mcpGuardrails.processors"
        processors = dig(config, "mcp", "policies", "mcpGuardrails", "processors")
        if not isinstance(processors, list) or len(processors) != 1:
            count = len(processors) if isinstance(processors, list) else 0
            self.err(name, f"{where}의 처리기는 하나여야 한다. 지금 {count}개다")
            return
        processor = processors[0]
        if dig(processor, "kind") != GUARDRAIL_KIND:
            self.err(name, f"{where}[0].kind가 {GUARDRAIL_KIND}가 아니다")
        if dig(processor, "failureMode") != GUARDRAIL_FAILURE_MODE:
            self.err(
                name,
                f"{where}[0].failureMode가 {GUARDRAIL_FAILURE_MODE}가 아니다. "
                "검사 서비스가 답하지 못할 때 도구 호출이 검사 없이 실행된다",
            )
        if dig(processor, "methods") != GUARDRAIL_METHODS:
            self.err(name, f"{where}[0].methods가 tools/call: request 하나가 아니다")
        headers = dig(processor, "requestHeaders", "allowed")
        if (
            not isinstance(headers, list)
            or not headers
            or not all(isinstance(header, str) and header.strip() for header in headers)
        ):
            self.err(
                name,
                f"{where}[0].requestHeaders.allowed가 비어 있다. "
                "비면 도구 토큰까지 모든 헤더가 검사 서비스로 넘어간다",
            )
        elif any(header.strip().lower() == SECRET_HEADER for header in headers):
            self.err(name, f"{where}[0].requestHeaders.allowed에 {SECRET_HEADER}이 있다")

    def check_token_passthrough(self, name: str, config: Any) -> None:
        """도구 토큰이 MCP 서버 하나에만, 받은 그대로 넘어가는지 본다."""
        if dig(config, "mcp", "policies", "backendAuth") != BACKEND_AUTH:
            self.err(
                name,
                "mcp.policies.backendAuth가 passthrough가 아니다. "
                "도구 토큰이 MCP 서버에 닿지 않아 신원을 읽는 도구가 모두 실패한다",
            )
        targets = dig(config, "mcp", "targets")
        names = [dig(target, "name") for target in targets] if isinstance(targets, list) else []
        if names != [TOKEN_TARGET]:
            self.err(
                name,
                f"mcp.targets가 {TOKEN_TARGET} 하나가 아니다. "
                "대상을 늘리면 도구 토큰이 그 서버에도 넘어간다",
            )

    def check_write_controls(self, name: str, config: Any, reference: Any) -> None:
        """쓰기 도구를 열면서 더 보는 것. 다시 보내지 않고, 수를 묶고, 접수 키와 역할을 넘긴다."""
        for where in retry_paths(config):
            self.err(name, f"{where}가 있다. 쓰기 도구의 호출이 다시 보내지면 안 된다")
        limit = dig(config, "mcp", "policies", "localRateLimit")
        if not isinstance(limit, dict) or not limit:
            self.err(
                name,
                "mcp.policies.localRateLimit이 없다. "
                "실행 하나가 내는 전용 신청의 수가 묶이지 않는다",
            )
        elif difference(dig(reference, "mcp", "policies", "localRateLimit"), limit):
            self.err(name, "mcp.policies.localRateLimit의 조건이나 값이 기준 설정과 다르다")
        logged = dig(config, "frontendPolicies", "accessLog", "add")
        audit_step = logged.get("audit.step_id") if isinstance(logged, dict) else None
        if type(audit_step) is not str or audit_step != STEP_ID:
            self.err(name, f"frontendPolicies.accessLog.add의 audit.step_id가 {STEP_ID}가 아니다")
        processors = dig(config, "mcp", "policies", "mcpGuardrails", "processors")
        for index, processor in enumerate(processors if isinstance(processors, list) else []):
            passed = dig(processor, "metadata", "step_id")
            if type(passed) is not str or passed != STEP_ID:
                self.err(
                    name,
                    f"mcp.policies.mcpGuardrails.processors[{index}].metadata.step_id가 "
                    f"{STEP_ID}가 아니다. 검사 서비스가 접수 키를 받지 못한다",
                )
            for key, expression in CLAIMS.items():
                value = dig(processor, "metadata", key)
                if type(value) is not str or value != expression:
                    self.err(
                        name,
                        f"mcp.policies.mcpGuardrails.processors[{index}].metadata.{key}가 "
                        f"{expression}가 아니다. 역할과 부서는 서명된 토큰에서만 읽는다",
                    )
        for rule in rules_of(config):
            if CLAIM_NAME.search(str(rule)):
                self.err(
                    name,
                    "mcpAuthorization의 규칙에 역할이나 부서(roles, owns)가 나온다. "
                    "역할로 허용을 가르는 것은 정책의 일이다",
                )

    def check_production_allow(self, allowed: dict[str, set[str]], reference: Any) -> None:
        """운영 설정이 여는 것은 기준 설정이 여는 것과 같다. 더하지도 빼지도 않는다."""
        expected: dict[str, set[str]] = {}
        for expression in values_of(rules_of(reference), "allow"):
            match = ALLOW.fullmatch(expression) if isinstance(expression, str) else None
            if match is None:
                self.err(REFERENCE, f"allow 규칙의 모양을 읽을 수 없다: {expression}")
                return
            expected.setdefault(match["agent"], set()).update(json.loads(f"[{match['tools']}]"))
        for agent in sorted(expected.keys() | allowed.keys()):
            ours, theirs = allowed.get(agent, set()), expected.get(agent, set())
            if extra := sorted(ours - theirs):
                self.err(
                    CONFIG, f"{agent}에게 기준 설정에 없는 도구를 허용한다: {', '.join(extra)}"
                )
            if missing := sorted(theirs - ours):
                self.err(CONFIG, f"{agent}에게 기준 설정의 도구가 빠졌다: {', '.join(missing)}")

    def check_agent_defs(self, allowed: dict[str, set[str]]) -> int:
        """에이전트 정의가 아직 없으면 볼 것도 없다."""
        base = self.root / "packages/agent-defs"
        files = sorted(base.glob("*/agent.yaml"))
        for path in files:
            name = path.relative_to(self.root).as_posix()
            before = len(self.errors)
            definition = self.load(name)
            if len(self.errors) > before:
                continue
            agent, tools = dig(definition, "id"), dig(definition, "tools")
            if not isinstance(agent, str) or not isinstance(tools, list):
                self.err(name, "id나 tools를 읽을 수 없다")
            elif agent not in allowed:
                self.err(name, f"{CONFIG}에 {agent}의 allow 규칙이 없다")
            elif extra := sorted({str(tool) for tool in tools} - allowed[agent]):
                self.err(name, f"{CONFIG}의 허용 목록에 없는 도구다: {', '.join(extra)}")
        return len(files)

    def check_test_config(self) -> None:
        """시험 설정에서 정해진 두 줄을 빼면 운영 설정과 글자까지 같아야 한다."""
        production, test = self.read(CONFIG), self.read(TEST_CONFIG)
        if production is None or test is None:
            return
        lines = test.split("\n")
        complete = True
        for agent, rule in TEST_RULES.items():
            added = [index for index, line in enumerate(lines) if line.strip() == rule]
            if len(added) != 1:
                self.err(TEST_CONFIG, f"{agent}의 allow 규칙이 계약에 적힌 한 줄이 아니다")
                complete = False
                continue
            del lines[added[0]]
        if complete and lines != production.split("\n"):
            self.err(TEST_CONFIG, "시험용 에이전트의 allow 두 줄 말고도 운영 설정과 다르다")

    def run(self) -> int:
        reference = self.load(REFERENCE)
        production, test = self.load(CONFIG), self.load(TEST_CONFIG)
        agents = 0
        if not self.errors:
            allowed = self.check_common(CONFIG, production, reference)
            self.check_production_allow(allowed, reference)
            # 모양이 달라 읽지 못한 규칙에 숨겨도 잡히게 규칙의 글도 본다.
            for agent in TEST_RULES:
                named = any(agent in str(e) for e in values_of(rules_of(production), "allow"))
                if agent in allowed or named:
                    self.err(CONFIG, f"시험용 에이전트 {agent}의 규칙이 운영 설정에 있다")
            agents = self.check_agent_defs(allowed)
            self.check_common(TEST_CONFIG, test, reference)
            self.check_test_config()

        if self.errors:
            print(f"게이트웨이 설정 검사 실패: {len(self.errors)}건")
            for line in self.errors:
                print(f"  - {line}")
            return 1
        print(f"게이트웨이 설정 검사 통과 (에이전트 정의 {agents})")
        return 0


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    sys.exit(Checker(root.resolve()).run())
