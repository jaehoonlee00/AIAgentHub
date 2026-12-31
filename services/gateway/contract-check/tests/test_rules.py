"""신원의 형식과 allow 규칙 읽기. contracts/gateway/README.md의 "판정의 순서"와 "다섯 값의 형식"."""

import importlib.util
import re
from pathlib import Path

import pytest
import yaml
from aiagenthub_contract_check import config
from aiagenthub_contract_check.rules import (
    ALLOW,
    IDENTITY_PATTERNS,
    MAX_CONFIG_BYTES,
    REQUIRE_EXPRESSION,
    GatewayConfigError,
    load_allow_rules,
    parse_allow_rules,
    valid_identity,
)

from .conftest import GATEWAY_CONFIG, ROOT

# 검사 서비스가 읽게 될 설정 파일과 그 기준.
CONFIGS = [
    "contracts/gateway/reference-config.yaml",
    "services/gateway/config.yaml",
    "services/gateway/config.test.yaml",
]
# require 규칙에서 값마다 정규식이 걸린 자리. 계약의 표(다섯 값의 형식)의 키로 옮긴다.
REQUIRE_SUBJECTS = {
    "jwt.sub": "user",
    "jwt.act.sub": "agent",
    "jwt.sid": "session_id",
    "jwt.run_id": "run_id",
    'request.headers["x-tool-call-id"]': "call_id",
}
MATCHES = re.compile(r'(?<![\w.])([\w.]+(?:\["[^"]*"\])?)\.matches\("([^"]*)"\)')
UUID = "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03"


@pytest.mark.parametrize("name", CONFIGS)
def test_identity_patterns_are_literally_in_the_gateways_require(name: str) -> None:
    document = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
    rules = document["mcp"]["policies"]["mcpAuthorization"]["rules"]
    (require,) = [rule["require"] for rule in rules if "require" in rule]
    found = MATCHES.findall(require)
    # 값마다 정규식을 뽑아 견준다. 값과 정규식의 짝이 바뀐 변경도 잡는다.
    assert {REQUIRE_SUBJECTS[subject]: pattern for subject, pattern in found} == IDENTITY_PATTERNS
    assert len(found) == len(IDENTITY_PATTERNS)
    assert require.count(".matches(") == len(IDENTITY_PATTERNS)
    # 식 전체도 공백의 수만 빼고 검사 서비스가 든 글과 같다. 시작할 때 이것으로 견준다.
    assert " ".join(require.split()) == REQUIRE_EXPRESSION


def test_allow_shape_is_the_config_checkers() -> None:
    path = ROOT / "services/gateway/check_config.py"
    spec = importlib.util.spec_from_file_location("check_config", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ALLOW.pattern == ALLOW.pattern


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("user", "finance-01"),
        ("agent", "expense-tester"),
        ("agent", "a" * 64),
        ("call_id", UUID),
        # 버전과 변형 자리를 보지 않는다. 게이트웨이가 받는 값을 좁게 보면 검사 없이 실행된다.
        ("call_id", "00000000-0000-0000-0000-000000000000"),
        ("session_id", "ffffffff-ffff-ffff-ffff-ffffffffffff"),
        ("run_id", "3f0e7a52-5c0e-1a39-0d5e-6a3f0f6f1a03"),
    ],
)
def test_identity_values_the_gateway_accepts(key: str, value: str) -> None:
    assert valid_identity(key, value)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("user", ""),
        ("user", "Finance-01"),
        ("user", "-finance"),
        ("agent", "a" * 65),
        ("agent", "expense-tester\n"),
        ("agent", "expense tester"),
        ("call_id", UUID.upper()),
        ("call_id", "{" + UUID + "}"),
        ("call_id", UUID.replace("-", "")),
        ("call_id", UUID + "\n"),
        ("call_id", " " + UUID),
        ("session_id", "urn:uuid:" + UUID),
        # 글자열이 아닌 값은 형식이 틀린 것이다. 글자로 바꿔 견주지 않는다.
        ("user", 1),
        ("user", 1.0),
        ("user", True),
        ("user", None),
        ("call_id", ["3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a03"]),
        ("call_id", {"value": UUID}),
    ],
)
def test_identity_values_the_gateway_rejects(key: str, value: object) -> None:
    assert not valid_identity(key, value)


def test_reads_the_rules_of_the_repositorys_configs() -> None:
    production = load_allow_rules(ROOT / "services/gateway/config.yaml")
    assert set(production) == {"expense-agent"}
    # M3부터 시연 에이전트가 전용 신청과 신청 조회를 부른다. 승인은 어디에도 열려 있지 않다.
    assert {"request_budget_transfer", "get_transfer_requests"} <= production["expense-agent"]
    test = load_allow_rules(ROOT / "services/gateway/config.test.yaml")
    assert "request_budget_transfer" in test["expense-tester"]
    assert not any("approve_transfer_request" in tools for tools in test.values())
    assert test["expense-agent"] == production["expense-agent"]


def test_reads_one_rule_per_agent() -> None:
    assert parse_allow_rules(GATEWAY_CONFIG) == {
        "expense-agent": frozenset({"query_budget_metric"}),
        "expense-tester": frozenset({"request_budget_transfer"}),
    }


HEAD = "mcp:\n  policies:\n    mcpAuthorization:\n      rules:\n"
# 시험용 설정의 require. 기준 설정의 것을 그대로 옮긴 것이다.
REQUIRE = GATEWAY_CONFIG[
    GATEWAY_CONFIG.index("      - require:") : GATEWAY_CONFIG.index("      - allow:")
]
assert REQUIRE.count(".matches(") == 5


def bare(*lines: str) -> str:
    """require 없이 적은 규칙."""
    return HEAD + "".join(f"      - {line}\n" for line in lines)


def rules(*lines: str) -> str:
    return HEAD + REQUIRE + "".join(f"      - {line}\n" for line in lines)


GOOD = """allow: 'jwt.act.sub == "a" && mcp.tool.name in ["t"]'"""


@pytest.mark.parametrize(
    "text",
    [
        "",
        "mcp: {}",
        "mcp:\n  policies:\n    mcpAuthorization:\n      rules: {}\n",
        rules(),  # allow가 없으면 게이트웨이는 모든 도구를 연다
        # require가 없거나, 둘이거나, 여기의 정규식과 다르다. 2번으로 넘긴 호출을 게이트웨이가
        # 거부한다는 보장이 없다.
        bare(GOOD),
        bare("require: 'true'", GOOD),
        rules(GOOD) + REQUIRE,
        rules(GOOD).replace("{0,63}", "{0,64}", 1),
        rules(GOOD).replace("[0-9a-f]{8}", "[0-9a-fA-F]{8}", 1),
        rules(GOOD).replace(
            'jwt.sid.matches("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")', "true"
        ),
        # 값과 정규식의 짝이 바뀌었다
        rules(GOOD)
        .replace("jwt.act.sub.matches", "X.matches")
        .replace("jwt.sid.matches", "jwt.act.sub.matches")
        .replace("X.matches", "jwt.sid.matches"),
        rules(GOOD).replace("jwt.run_id.matches", "jwt.sid.matches"),
        # 정규식은 다섯 다 그대로인데 식이 다르다. 게이트웨이가 신원이 빠진 호출을 받게 된다.
        rules(GOOD).replace('{12}$")\n', '{12}$") || true\n'),
        rules(GOOD).replace(
            "- require: >-\n          type", "- require: >-\n          true || type"
        ),
        rules(GOOD).replace("string && jwt.sid.matches", "string || jwt.sid.matches"),
        rules(GOOD).replace("&& jwt.sid.matches", "&& !jwt.sid.matches"),
        rules(GOOD).replace("type(jwt.sub) == string && ", ""),
        rules(GOOD).replace('jwt.sub.matches("^[a-z0-9]', 'jwt.sub.matches("^[a-z0-9] '),
        # 대상에 policies가 있으면 그 대상은 다른 규칙으로 판정될 수 있다.
        rules(GOOD) + "  targets:\n  - name: t\n    policies: {}\n",
        rules(GOOD) + "  targets:\n  - name: t\n    policies:\n      mcpAuthorization: {}\n",
        rules(GOOD) + "  targets: {}\n",
        rules(GOOD) + "  targets:\n  - x\n",
        # 눈에 보이지 않는 글자. PyYAML은 U+2028을 줄 바꿈으로 읽어 주석에 숨긴 규칙을 읽는다.
        rules(GOOD)
        + """      # x\u2028      - allow: 'jwt.act.sub == "b1" && mcp.tool.name in ["t"]'\n""",
        rules(GOOD) + "# \u0085\n",
        rules(GOOD) + "# \u200b\n",
        rules(GOOD) + "# \u202e\n",
        rules(GOOD) + "# \x00\n",
        rules(GOOD) + "# \r\n",
        rules(GOOD, "deny: 'true'"),
        rules(GOOD, "allow: 'true'"),
        rules(GOOD, """allow: 'jwt.act.sub == "b" || mcp.tool.name in ["t"]'"""),
        rules(GOOD, """allow: 'jwt.act.sub == "b" && mcp.tool.name in ["t"] '"""),
        rules(GOOD, """allow: 'jwt.act.sub == "b" && mcp.tool.name in []'"""),
        rules(GOOD, """allow: 'jwt.act.sub == "a" && mcp.tool.name in ["u"]'"""),  # 같은 에이전트
        rules(GOOD, "allow: 1"),
        rules(GOOD, "allow: ['x']"),
        rules(GOOD, "'x'"),
        rules(GOOD, "require: 1"),
        rules(GOOD, f"{GOOD}\n        deny: 'true'"),
        rules(GOOD) + rules(GOOD),  # 같은 키(mcp)가 두 번
        rules(GOOD, "allow: 'x'\n        allow: 'y'"),
        rules(GOOD) + "# ${X}\n",  # agentgateway는 주석의 것도 환경 변수로 바꾼다
        rules("""allow: 'jwt.act.sub == "a" && mcp.tool.name in ["t$X"]'"""),
        rules(GOOD, """allow: 'jwt.act.sub == "${A:-b}" && mcp.tool.name in ["t"]'"""),
        rules(GOOD) + "x: [" * 5000,
        rules(GOOD) + "anchors: &a [1]\nagain: *a\nmerge:\n  <<: {a: 1}\n",
    ],
)
def test_refuses_configs_it_cannot_follow(text: str) -> None:
    with pytest.raises(GatewayConfigError):
        parse_allow_rules(text)


def test_accepts_the_dollar_that_ends_a_regex() -> None:
    assert "$" in REQUIRE
    assert parse_allow_rules(rules(GOOD)) == {"a": frozenset({"t"})}


def test_accepts_a_require_folded_differently_and_targets_without_policies() -> None:
    # 줄을 다르게 접은 것은 같은 식이다. 대상은 policies가 없으면 받는다.
    one_line = "      - require: '" + REQUIRE_EXPRESSION + "'\n"
    text = HEAD + one_line + f"      - {GOOD}\n" + "  targets:\n  - name: t\n    mcp: {host: h}\n"
    assert parse_allow_rules(text) == {"a": frozenset({"t"})}


def test_refuses_files_it_cannot_read(tmp_path: Path) -> None:
    with pytest.raises(GatewayConfigError):
        load_allow_rules(tmp_path / "none.yaml")
    with pytest.raises(GatewayConfigError):
        load_allow_rules(tmp_path)
    binary = tmp_path / "binary.yaml"
    binary.write_bytes(rules(GOOD).encode() + b"\xff")
    with pytest.raises(GatewayConfigError):
        load_allow_rules(binary)
    large = tmp_path / "large.yaml"
    large.write_text(rules(GOOD) + "#" * MAX_CONFIG_BYTES, encoding="utf-8")
    with pytest.raises(GatewayConfigError):
        load_allow_rules(large)


ENV = {
    "CONTRACT_CHECK_GATEWAY_CONFIG": "/etc/agentgateway/config.yaml",
    "CONTRACT_LOOKUP_URL": "http://expense-ledger:9101/mcp",
    "CONTRACT_DECISION_LOG_PATH": "/var/log/contract/decisions.jsonl",
    "POLICY_URL": "http://opa:8181",
    "CONTROLS_FILE": "/etc/policy/controls.yaml",
}


def test_settings_from_environment() -> None:
    settings = config.load(ENV)
    assert settings.packages_dir == Path("packages/context")
    assert settings.lookup_url == "http://expense-ledger:9101/mcp"
    assert config.load(ENV | {"CONTEXT_PACKAGES_DIR": "/p"}).packages_dir == Path("/p")
    assert settings.policy_url == "http://opa:8181"
    assert settings.controls_file == Path("/etc/policy/controls.yaml")


@pytest.mark.parametrize("variable", sorted(ENV))
def test_settings_name_the_missing_variable(variable: str) -> None:
    for env in ({k: v for k, v in ENV.items() if k != variable}, ENV | {variable: ""}):
        with pytest.raises(config.ConfigError) as caught:
            config.load(env)
        assert caught.value.variables == [variable]


@pytest.mark.parametrize(
    "url",
    [
        "expense-ledger:9101",
        "ftp://ledger/mcp",
        "http://",
        "http://user:pw@ledger/mcp",
        "http://l:x/",
    ],
)
def test_settings_refuse_lookup_urls_that_are_not_plain_http(url: str) -> None:
    with pytest.raises(config.ConfigError) as caught:
        config.load(ENV | {"CONTRACT_LOOKUP_URL": url})
    assert caught.value.variables == ["CONTRACT_LOOKUP_URL"]
    assert url not in str(caught.value)


@pytest.mark.parametrize(
    "url",
    [
        "opa:8181",
        "ftp://opa:8181",
        "http://",
        "http://user:pw@opa:8181",
        "http://opa:x",
        # 질의 인자가 붙은 물음은 판정에 쓰인 자료를 답에 싣게 할 수 있다. OPA도 401로 거부한다.
        "http://opa:8181?explain=full",
        "http://opa:8181/?",
        "http://opa:8181/#x",
    ],
)
def test_settings_refuse_policy_urls_that_are_not_plain_http(url: str) -> None:
    with pytest.raises(config.ConfigError) as caught:
        config.load(ENV | {"POLICY_URL": url})
    assert caught.value.variables == ["POLICY_URL"]
    assert url not in str(caught.value)
