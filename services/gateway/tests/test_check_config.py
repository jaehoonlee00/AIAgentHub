"""저장소의 설정이 검사를 통과하고, 항목마다 어긋난 설정은 실패하는지 확인한다."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GATEWAY = Path("services/gateway")
AGENT_RULE = (
    '      - allow: \'jwt.act.sub == "expense-agent" && mcp.tool.name in '
    '["query_budget_metric", "get_budget_status", "list_expenses", "check_expense_policy", '
    '"request_budget_transfer", "get_transfer_requests"]\'\n'
)
RATE_LIMIT = """    localRateLimit:
      conditional:
      - condition: 'mcp.methodName == "tools/call" && mcp.tool.name == "request_budget_transfer"'
        key: jwt.run_id
        maxTokens: 5
        tokensPerFill: 1
        fillInterval: 3600s
"""
STEP_ID = 'request.headers["x-tool-step-id"]'
FILES = (
    "contracts/gateway/reference-config.yaml",
    "services/gateway/config.yaml",
    "services/gateway/config.test.yaml",
)
PROCESSORS = "mcp.policies.mcpGuardrails.processors"
PROCESSOR = """      - kind: remote
        host: contract-check:9103
"""


def check(root: Path) -> tuple[int, str]:
    script = ROOT / GATEWAY / "check_config.py"
    result = subprocess.run([sys.executable, script, root], capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name in FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    return tmp_path


def edit(root: Path, old: str, new: str, *names: str) -> None:
    """설정을 고친다. 기본은 두 설정을 똑같이 고쳐, 둘이 다르다는 오류가 끼어들지 않게 한다."""
    for name in names or ("config.yaml", "config.test.yaml"):
        path = root / GATEWAY / name
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, (name, old)
        path.write_text(text.replace(old, new), encoding="utf-8")


def add_agent(root: Path, agent: str, tools: str) -> None:
    directory = root / "packages/agent-defs" / agent
    directory.mkdir(parents=True)
    text = f"id: {agent}\ndescription: 시험\ntools: {tools}\n"
    (directory / "agent.yaml").write_text(text, encoding="utf-8")


def test_repository_config_passes() -> None:
    code, output = check(ROOT)
    assert code == 0, output


def test_passes_without_agent_definitions(root: Path) -> None:
    code, output = check(root)
    assert code == 0, output
    assert "에이전트 정의 0" in output


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("mode: strict", "mode: optional", "jwtAuth.mode가 strict가 아니다"),
        ("      mode: strict\n", "", "jwtAuth.mode가 strict가 아니다"),
        ('adminAddr: "off"', 'adminAddr: "127.0.0.1:15000"', "config.adminAddr"),
        ('  adminAddr: "off"\n', "", "config.adminAddr"),
        # YAML 1.1에서 따옴표 없는 off는 거짓이다. agentgateway가 읽는 값과 다를 수 있다.
        ('adminAddr: "off"', "adminAddr: off", "config.adminAddr"),
        ('statsAddr: "off"', 'statsAddr: "0.0.0.0:15020"', "config.statsAddr"),
        ('readinessAddr: "off"', 'readinessAddr: "0.0.0.0:15021"', "config.readinessAddr"),
        ("  logging:\n", '  session:\n    key: "00"\n  logging:\n', "config.session이 있다"),
        ("backendRequestTimeout: 25s", "backendRequestTimeout: 60s", "backendRequestTimeout가 25s"),
        ("      backendRequestTimeout: 25s\n", "", "backendRequestTimeout가 25s"),
        # 단위 없는 25는 agentgateway가 받지 않는 숫자다.
        ("backendRequestTimeout: 25s", "backendRequestTimeout: 25", "backendRequestTimeout가 25s"),
        ("responseIdleTimeout: 25s", "responseIdleTimeout: 0s", "responseIdleTimeout가 25s"),
        ("      responseIdleTimeout: 25s\n", "", "responseIdleTimeout가 25s"),
        ("maxTtl: 0s", "maxTtl: 600s", "config.dns.maxTtl이 0s가 아니다"),
        ("    maxTtl: 0s\n", "    edns0: true\n", "config.dns.maxTtl이 0s가 아니다"),
        # 따옴표 없는 0은 글자열이 아니다. agentgateway가 받는 꼴은 단위가 붙은 글이다.
        ("maxTtl: 0s", "maxTtl: 0", "config.dns.maxTtl이 0s가 아니다"),
        ("- require: >-", "- allow: >-", "require 규칙은 하나여야 한다. 지금 0개다"),
        (AGENT_RULE, "      - require: 'true'\n" + AGENT_RULE, "지금 2개다"),
        (AGENT_RULE, "      - deny: 'false'\n" + AGENT_RULE, "deny 규칙은 쓰지 않는다"),
        (AGENT_RULE, AGENT_RULE + AGENT_RULE, "expense-agent의 allow 규칙이 둘 이상이다"),
        (AGENT_RULE, "      - allow: 'true'\n" + AGENT_RULE, "allow 규칙의 모양"),
        (
            '"expense-agent" && mcp.tool.name in',
            '"expense-agent" || mcp.tool.name in',
            "allow 규칙의 모양",
        ),
        # agentgateway가 읽을 때 금지한 도구의 이름이나 새 규칙으로 바뀐다.
        (
            AGENT_RULE,
            AGENT_RULE.replace("check_expense_policy", "approve_${X:-transfer}_request"),
            "환경 변수로 바뀌는 글이 있다: ${",
        ),
        ("mcp:\n  port: 9102", "# $XC\nmcp:\n  port: 9102", "환경 변수로 바뀌는 글이 있다: $X"),
        ("mcp:\n  port: 9102", "# $1\nmcp:\n  port: 9102", "환경 변수로 바뀌는 글이 있다: $1"),
        ("mode: strict", "<<: {mode: optional}\n      mode: strict", "쓰지 않는 꼴의 키다"),
        ("mode: strict", "mode: optional\n      mode: strict", "같은 키가 두 번 나온다: mode"),
        # 아래는 "허용"의 항목 밖이지만 기준 설정과 달라지면 경계나 감사 기록이 바뀐다.
        ("type(jwt.sub) == string && ", "", "mcpAuthorization.rules[0].require의 값이 다르다"),
        ("issuer: aiagenthub-api", "issuer: other", "jwtAuth.issuer의 값이 다르다"),
        ("[mcp-gateway]", "[mcp-gateway, other]", "jwtAuth.audiences의 값이 다르다"),
        ("expense-ledger:9101", "elsewhere:9101", "mcp.targets[0].mcp.host의 값이 다르다"),
        ("./jwks.json", "./other.json", "jwtAuth.jwks.file의 값이 다르다"),
        ("format: json", "format: text", "config.logging.format의 값이 다르다"),
        ("      audit.user: jwt.sub\n", "", "accessLog.add.audit.user가 없다"),
        ("mcp:\n  port: 9102", "binds: []\nmcp:\n  port: 9102", "binds는 기준 설정에 없다"),
        # 행동 계약의 검사. 처리기를 빼거나 무르게 한 설정이다.
        ("failureMode: failClosed", "failureMode: failOpen", "failureMode가 failClosed가 아니다"),
        ("        failureMode: failClosed\n", "", "failureMode가 failClosed가 아니다"),
        ("- kind: remote", "- kind: expression", "kind가 remote가 아니다"),
        ("tools/call: request", "tools/call: response", "methods가 tools/call: request 하나가"),
        ("tools/call: request", "tools/list: request", "methods가 tools/call: request 하나가"),
        (
            "          tools/call: request\n",
            "          tools/call: request\n          tools/list: request\n",
            "methods가 tools/call: request 하나가",
        ),
        ("allowed: [traceparent]", "allowed: []", "requestHeaders.allowed가 비어 있다"),
        ("          allowed: [traceparent]\n", "          {}\n", "requestHeaders.allowed가 비어"),
        (
            "allowed: [traceparent]",
            "allowed: [traceparent, Authorization]",
            "requestHeaders.allowed에 authorization이 있다",
        ),
        ("      processors:\n", "      processors: []\n      other:\n", "지금 0개다"),
        (PROCESSOR, PROCESSOR.replace("remote", "expression") + PROCESSOR, "지금 2개다"),
        ("contract-check:9103", "elsewhere:9103", "processors[0].host의 값이 다르다"),
        ("          user: jwt.sub\n", "", "processors[0].metadata.user가 없다"),
        (
            "    mcpGuardrails:\n      processors:\n",
            "    other:\n      processors:\n",
            "지금 0개다",
        ),
        # 다른 자리의 제한을 더해 계약의 값을 바꾸지 못한다.
        (
            "      responseIdleTimeout: 25s\n",
            "      responseIdleTimeout: 25s\n      requestTimeout: 5s\n",
            "timeout.requestTimeout는 기준 설정에 없다",
        ),
        (
            "      host: http://expense-ledger:9101/mcp\n",
            "      host: http://expense-ledger:9101/mcp\n"
            "    policies:\n      http:\n        requestTimeout: 300s\n",
            "mcp.targets[0].policies는 기준 설정에 없다",
        ),
    ],
)
def test_broken_config_fails(root: Path, old: str, new: str, message: str) -> None:
    edit(root, old, new)
    code, output = check(root)
    assert code == 1, output
    assert message in output


@pytest.mark.parametrize("key", ["backendRequestTimeout", "responseIdleTimeout"])
def test_timeout_must_match_the_contract_even_if_reference_changes(root: Path, key: str) -> None:
    """기준 설정과 두 설정을 함께 바꿔도 계약의 값(contracts/common.md)에서 벗어나면 실패한다."""
    for name in FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count(f"{key}: 25s") == 1, name
        path.write_text(text.replace(f"{key}: 25s", f"{key}: 300s"), encoding="utf-8")
    code, output = check(root)
    assert code == 1, output
    assert f"config.yaml: mcp.policies.timeout.{key}가 25s가 아니다" in output
    assert f"config.test.yaml: mcp.policies.timeout.{key}가 25s가 아니다" in output
    assert "기준 설정과 다른 곳" not in output


@pytest.mark.parametrize("new", ["    maxTtl: 600s\n", "    edns0: true\n"])
def test_addresses_must_not_be_kept_even_if_reference_changes(root: Path, new: str) -> None:
    """기준 설정과 두 설정에서 함께 바꾸거나 지워도 주소를 담아 두는 설정은 실패한다."""
    for name in FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count("    maxTtl: 0s\n") == 1, name
        path.write_text(text.replace("    maxTtl: 0s\n", new), encoding="utf-8")
    code, output = check(root)
    assert code == 1, output
    assert "config.yaml: config.dns.maxTtl이 0s가 아니다" in output
    assert "config.test.yaml: config.dns.maxTtl이 0s가 아니다" in output
    assert "기준 설정과 다른 곳" not in output


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "      responseIdleTimeout: 25s\n",
            "      responseIdleTimeout: 25s\n      requestTimeout: 5s\n",
            "mcp.policies.timeout에 다른 제한이 있다: requestTimeout",
        ),
        (
            "      host: http://expense-ledger:9101/mcp\n",
            "      host: http://expense-ledger:9101/mcp\n"
            "    policies:\n      http:\n        requestTimeout: 300s\n",
            "mcp.targets[0].policies가 있다",
        ),
    ],
)
def test_other_timeouts_fail_even_if_reference_changes(
    root: Path, old: str, new: str, message: str
) -> None:
    """두 값은 그대로 두고 그 값을 덮는 설정을 세 파일에 함께 넣어도 실패한다."""
    for name in FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, name
        path.write_text(text.replace(old, new), encoding="utf-8")
    code, output = check(root)
    assert code == 1, output
    assert f"config.yaml: {message}" in output
    assert f"config.test.yaml: {message}" in output
    assert "기준 설정과 다른 곳" not in output


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (PROCESSOR, PROCESSOR + PROCESSOR, f"{PROCESSORS}의 처리기는 하나여야 한다. 지금 2개다"),
        (
            "    mcpGuardrails:\n      processors:\n" + PROCESSOR,
            "    mcpGuardrails:\n      processors: []\n      unused:\n" + PROCESSOR,
            f"{PROCESSORS}의 처리기는 하나여야 한다. 지금 0개다",
        ),
        ("- kind: remote", "- kind: expression", f"{PROCESSORS}[0].kind가 remote가 아니다"),
        (
            "failureMode: failClosed",
            "failureMode: failOpen",
            f"{PROCESSORS}[0].failureMode가 failClosed가 아니다",
        ),
        ("        failureMode: failClosed\n", "", f"{PROCESSORS}[0].failureMode가 failClosed가"),
        (
            "tools/call: request",
            "tools/call: response",
            f"{PROCESSORS}[0].methods가 tools/call: request 하나가 아니다",
        ),
        (
            "          tools/call: request\n",
            "          tools/call: request\n          tools/list: request\n",
            f"{PROCESSORS}[0].methods가 tools/call: request 하나가 아니다",
        ),
        (
            "allowed: [traceparent]",
            "allowed: []",
            f"{PROCESSORS}[0].requestHeaders.allowed가 비어 있다",
        ),
        (
            "        requestHeaders:\n          allowed: [traceparent]\n",
            "",
            f"{PROCESSORS}[0].requestHeaders.allowed가 비어 있다",
        ),
        (
            "allowed: [traceparent]",
            "allowed: [traceparent, authorization]",
            f"{PROCESSORS}[0].requestHeaders.allowed에 authorization이 있다",
        ),
        (
            "allowed: [traceparent]",
            'allowed: [traceparent, " AUTHORIZATION"]',
            f"{PROCESSORS}[0].requestHeaders.allowed에 authorization이 있다",
        ),
    ],
)
def test_guardrail_must_hold_even_if_reference_changes(
    root: Path, old: str, new: str, message: str
) -> None:
    """기준 설정과 두 설정을 함께 바꿔도 검사를 빼거나 무르게 하거나 토큰을 넘기면 실패한다."""
    for name in FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, name
        path.write_text(text.replace(old, new), encoding="utf-8")
    code, output = check(root)
    assert code == 1, output
    assert f"config.yaml: {message}" in output
    assert f"config.test.yaml: {message}" in output
    assert "기준 설정과 다른 곳" not in output


TARGET = "  - name: expense-ledger\n    mcp:\n      host: http://expense-ledger:9101/mcp\n"
PASSTHROUGH = "    backendAuth:\n      passthrough: {}\n"
NOT_PASSED = "mcp.policies.backendAuth가 passthrough가 아니다"
NOT_ONE_TARGET = "mcp.targets가 expense-ledger 하나가 아니다"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        # 빠지면 토큰이 MCP 서버에 닿지 않는다.
        (PASSTHROUGH, "", NOT_PASSED),
        (PASSTHROUGH, "    backendAuth: {}\n", NOT_PASSED),
        # 받은 토큰 대신 다른 값을 싣거나, 넘기는 방법을 더한다.
        (PASSTHROUGH, '    backendAuth:\n      key: "x"\n', NOT_PASSED),
        (PASSTHROUGH, PASSTHROUGH + '      key: "x"\n', NOT_PASSED),
        (PASSTHROUGH, "    backendAuth:\n      passthrough: {location: {}}\n", NOT_PASSED),
        # 대상이 늘거나 바뀌면 토큰이 다른 서버로 간다.
        (
            TARGET,
            TARGET + "  - name: other\n    mcp:\n      host: http://other:9101/mcp\n",
            NOT_ONE_TARGET,
        ),
        (TARGET, TARGET.replace("name: expense-ledger", "name: other"), NOT_ONE_TARGET),
        (TARGET, TARGET + TARGET, NOT_ONE_TARGET),
        ("  targets:\n" + TARGET, "  targets: []\n", NOT_ONE_TARGET),
    ],
)
def test_token_goes_to_one_server_even_if_reference_changes(
    root: Path, old: str, new: str, message: str
) -> None:
    """기준 설정과 두 설정을 함께 바꿔도 토큰을 넘기지 않거나 다른 서버에 넘기면 실패한다."""
    for name in FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, name
        path.write_text(text.replace(old, new), encoding="utf-8")
    code, output = check(root)
    assert code == 1, output
    assert f"config.yaml: {message}" in output
    assert f"config.test.yaml: {message}" in output
    assert "기준 설정과 다른 곳" not in output


def test_missing_allow_rule_fails(root: Path) -> None:
    edit(root, AGENT_RULE, "")
    code, output = check(root)
    assert code == 1
    assert "config.yaml: allow 규칙이 없다" in output


def test_production_must_open_what_the_reference_opens(root: Path) -> None:
    """운영 설정이 기준 설정보다 더 열거나 덜 열면 실패한다. 승인 도구를 여는 것도 여기서 잡힌다."""
    edit(
        root,
        AGENT_RULE,
        AGENT_RULE.replace('"get_transfer_requests"', '"approve_transfer_request"'),
    )
    code, output = check(root)
    assert code == 1
    assert "expense-agent에게 기준 설정에 없는 도구를 허용한다: approve_transfer_request" in output
    assert "expense-agent에게 기준 설정의 도구가 빠졌다: get_transfer_requests" in output


def test_production_must_not_open_to_another_agent(root: Path) -> None:
    rule = AGENT_RULE.replace("expense-agent", "other-agent")
    edit(root, AGENT_RULE, AGENT_RULE + rule)
    code, output = check(root)
    assert code == 1
    assert "other-agent에게 기준 설정에 없는 도구를 허용한다" in output


def change_everywhere(root: Path, old: str, new: str) -> None:
    for name in FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, (name, old)
        path.write_text(text.replace(old, new), encoding="utf-8")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        # 다시 보내는 정책은 어느 자리에도 두지 않는다.
        (
            "      responseIdleTimeout: 25s\n",
            "      responseIdleTimeout: 25s\n    retry:\n      attempts: 2\n",
            "mcp.policies.retry가 있다",
        ),
        (
            "      host: http://expense-ledger:9101/mcp\n",
            "      host: http://expense-ledger:9101/mcp\n"
            "    policies:\n      http:\n        retries: 3\n",
            "mcp.targets[0].policies.http.retries가 있다",
        ),
        (
            "frontendPolicies:\n",
            "frontendPolicies:\n  retry: {attempts: 2}\n",
            "frontendPolicies.retry가 있다",
        ),
        # 실행 하나가 내는 전용 신청의 수를 묶는 정책이 빠졌다.
        (RATE_LIMIT, "", "mcp.policies.localRateLimit이 없다"),
        (RATE_LIMIT, "    localRateLimit: {}\n", "mcp.policies.localRateLimit이 없다"),
        # 접수 키가 감사 기록과 검사 서비스에 가지 않는다.
        (
            f"      audit.step_id: {STEP_ID}\n",
            "",
            "frontendPolicies.accessLog.add의 audit.step_id가",
        ),
        (
            f"      audit.step_id: {STEP_ID}\n",
            '      audit.step_id: request.headers["x-tool-call-id"]\n',
            "frontendPolicies.accessLog.add의 audit.step_id가",
        ),
        (
            f"          step_id: {STEP_ID}\n",
            "",
            "mcp.policies.mcpGuardrails.processors[0].metadata.step_id가",
        ),
        (
            f"          step_id: {STEP_ID}\n",
            "          step_id: jwt.run_id\n",
            "mcp.policies.mcpGuardrails.processors[0].metadata.step_id가",
        ),
        # 역할과 부서는 서명된 토큰에서만 넘긴다. 빠지면 자료의 방식을 견주지 않는다.
        (
            "          roles: jwt.roles\n",
            "",
            "mcp.policies.mcpGuardrails.processors[0].metadata.roles가",
        ),
        (
            "          owns: jwt.owns\n",
            '          owns: request.headers["x-owns"]\n',
            "mcp.policies.mcpGuardrails.processors[0].metadata.owns가",
        ),
        (
            "          roles: jwt.roles\n",
            "          roles: mcp.params.arguments.roles\n",
            "mcp.policies.mcpGuardrails.processors[0].metadata.roles가",
        ),
        (
            "          roles: jwt.roles\n",
            "          roles: 'has(jwt.roles) ? jwt.roles : []'\n",
            "mcp.policies.mcpGuardrails.processors[0].metadata.roles가",
        ),
        # 역할로 허용을 가르지 않는다. 정책의 일이다.
        (
            AGENT_RULE,
            AGENT_RULE + "      - allow: '\"finance_officer\" in jwt.roles'\n",
            "mcpAuthorization의 규칙에 역할이나 부서(roles, owns)가 나온다",
        ),
        (
            AGENT_RULE,
            AGENT_RULE + "      - require: 'size(jwt.owns) > 0'\n",
            "mcpAuthorization의 규칙에 역할이나 부서(roles, owns)가 나온다",
        ),
    ],
)
def test_write_controls_hold_even_if_reference_changes(
    root: Path, old: str, new: str, message: str
) -> None:
    """기준 설정과 두 설정을 함께 바꿔도 쓰기 도구에 건 것을 빼면 실패한다(M3의 3, 4, 6번)."""
    change_everywhere(root, old, new)
    code, output = check(root)
    assert code == 1, output
    assert f"config.yaml: {message}" in output
    assert f"config.test.yaml: {message}" in output
    assert "기준 설정과 다른 곳" not in output


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("maxTokens: 5", "maxTokens: 500"),
        ("key: jwt.run_id", "key: jwt.sub"),
        ('mcp.tool.name == "request_budget_transfer"', 'mcp.tool.name == "list_expenses"'),
        ("fillInterval: 3600s", "fillInterval: 1s"),
    ],
)
def test_rate_limit_must_match_the_reference(root: Path, old: str, new: str) -> None:
    edit(root, old, new)
    code, output = check(root)
    assert code == 1, output
    assert "config.yaml: mcp.policies.localRateLimit의 조건이나 값이 기준 설정과 다르다" in output


@pytest.mark.parametrize("agent", ["expense-tester", "expense-baseline"])
def test_test_agent_in_production_fails(root: Path, agent: str) -> None:
    rule = AGENT_RULE.replace("expense-agent", agent)
    edit(root, AGENT_RULE, AGENT_RULE + rule, "config.yaml")
    code, output = check(root)
    assert code == 1
    assert f"시험용 에이전트 {agent}의 규칙이 운영 설정에 있다" in output


def test_test_agent_hidden_in_another_shape_fails(root: Path) -> None:
    """읽을 수 없는 모양의 규칙에 시험용 에이전트를 넣어도 이름으로 잡는다."""
    rule = "      - allow: 'jwt.act.sub == \"expense-baseline\"'\n"
    edit(root, AGENT_RULE, AGENT_RULE + rule, "config.yaml")
    code, output = check(root)
    assert code == 1
    assert "시험용 에이전트 expense-baseline의 규칙이 운영 설정에 있다" in output


def test_agent_definitions_are_checked(root: Path) -> None:
    add_agent(root, "expense-agent", "[get_budget_status, list_expenses]")
    code, output = check(root)
    assert code == 0, output
    add_agent(root, "other-agent", "[]")
    code, output = check(root)
    assert code == 1
    assert "other-agent의 allow 규칙이 없다" in output


def test_agent_tool_outside_allow_list_fails(root: Path) -> None:
    add_agent(root, "expense-agent", "[get_budget_status, approve_transfer_request]")
    code, output = check(root)
    assert code == 1
    assert "허용 목록에 없는 도구다: approve_transfer_request" in output


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            '"check_expense_policy", "request_budget_transfer"]',
            '"check_expense_policy"]',
            "expense-tester의 allow 규칙이 계약에 적힌 한 줄이",
        ),
        ('"expense-tester"', '"other-tester"', "expense-tester의 allow 규칙이 계약에 적힌 한 줄이"),
        (
            '"expense-baseline" && mcp.tool.name in ["get_budget_status", ',
            '"expense-baseline" && mcp.tool.name in ["query_budget_metric", "get_budget_status", ',
            "expense-baseline의 allow 규칙이 계약에 적힌 한 줄이",
        ),
        ('"expense-baseline"', '"other-baseline"', "expense-baseline의 allow 규칙이 계약에 적힌"),
        ("expense-ledger:9101", "elsewhere:9101", "운영 설정과 다르다"),
        ("# 도구 경계의 설정.", "# 다른 설명.", "운영 설정과 다르다"),
    ],
)
def test_test_config_must_match_production(root: Path, old: str, new: str, message: str) -> None:
    edit(root, old, new, "config.test.yaml")
    code, output = check(root)
    assert code == 1
    assert message in output


@pytest.mark.parametrize("name", ["config.yaml", "config.test.yaml"])
def test_missing_or_unreadable_config_fails(root: Path, name: str) -> None:
    path = root / GATEWAY / name
    path.write_text("mcp: [", encoding="utf-8")
    assert "YAML로 읽을 수 없다" in check(root)[1]
    path.unlink()
    code, output = check(root)
    assert code == 1
    assert f"{name}: 읽을 수 없다" in output
