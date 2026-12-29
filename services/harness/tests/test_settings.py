"""설정 검사와 정의 읽기. 외부 구성요소 없이 돈다."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from aiagenthub_harness import definition
from aiagenthub_harness.settings import load_settings

ROOT = Path(__file__).resolve().parents[3]
AGENT_DEFS = Path(__file__).resolve().parent / "agent-defs"  # 시험 전용 정의
VALID = {
    "DATABASE_URL": "postgresql://runtime:db-secret@db/app",
    "MODEL_BASE_URL": "http://model/v1",
    "MODEL_NAME": "m",
    "MODEL_API_KEY": "key-secret",
    "MCP_GATEWAY_URL": "http://gateway:9102/mcp",
    "AGENT_DEFS_DIR": str(AGENT_DEFS),
    "TOOL_CONTRACTS_DIR": str(ROOT / "contracts/tools"),
    "CONTEXT_PACKAGES_DIR": str(ROOT / "packages/context"),
}


def test_defaults() -> None:
    settings = load_settings(VALID)
    assert (settings.model_timeout, settings.tool_timeout, settings.max_model_calls) == (
        120,
        60,
        20,
    )
    assert "secret" not in repr(settings)
    assert settings.otlp_endpoint is None


@pytest.mark.parametrize("value", ["", "Authorization=Basic cGs6c2s=", "A=Basic%20cGs=, b=c d"])
def test_accepts_otlp_headers(value: str) -> None:
    load_settings({**VALID, "OTEL_EXPORTER_OTLP_TRACES_HEADERS": value})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        *[(name, "") for name in ("DATABASE_URL", "MODEL_BASE_URL", "MODEL_NAME")],
        *[(name, "") for name in ("MODEL_API_KEY", "MCP_GATEWAY_URL")],
        ("DATABASE_URL", "wrong-secret"),
        ("MODEL_API_KEY", "wrong-secret\n"),
        ("MODEL_BASE_URL", "wrong-secret"),
        ("MCP_GATEWAY_URL", "/wrong-secret.py"),
        ("MODEL_TIMEOUT_SECONDS", "wrong-secret"),
        ("TOOL_TIMEOUT_SECONDS", "nan"),
        ("AGENT_MAX_MODEL_CALLS", "0"),
        ("OTEL_SDK_DISABLED", "true"),
        ("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "langfuse/wrong-secret"),
        ("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "wrong-secret"),
        ("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "Authorization=wrong-secret%0A"),
        ("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "a=1,,b=wrong-secret"),
        ("OTEL_EXPORTER_OTLP_TRACES_HEADERS", 'Authorization="wrong-secret"'),
        ("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "Authorization=wrong-secret;x"),
        ("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "Authorization=wrong\\secret"),
        ("OTEL_EXPORTER_OTLP_HEADERS", "Authorization=wrong-secret"),
        ("AGENT_DEFS_DIR", "/wrong-secret "),
        ("AGENT_DEFS_DIR", "/wrong-secret"),
        ("CONTEXT_PACKAGES_DIR", "/wrong-secret"),
    ],
)
def test_invalid_setting_is_named(name: str, value: str, caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(ValueError, match=name) as caught:
        load_settings({**VALID, name: value})
    assert "secret" not in str(caught.value)
    [record] = caplog.records
    assert (record.getMessage(), vars(record)["variable"]) == ("config.invalid", name)
    assert record.levelno == logging.ERROR
    assert "secret" not in str(vars(record))


@pytest.mark.parametrize("name", ["LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"])
def test_refuses_to_start_with_langsmith(name: str) -> None:
    # langsmith가 환경 변수를 기억해 두므로 새 프로세스에서 본다.
    code = "import asyncio, aiagenthub_harness as h; asyncio.run(h.open_harness().__aenter__())"
    clean = {k: v for k, v in os.environ.items() if "TRACING" not in k}
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**clean, **VALID, name: "true"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    assert "ValueError: 설정이 없거나 틀렸다: LANGSMITH_TRACING" in result.stderr


def test_schema_matches_the_contract() -> None:
    path = ROOT / "contracts/agent-def/agent.schema.json"
    assert json.loads(path.read_text(encoding="utf-8")) == definition.SCHEMA


@pytest.mark.parametrize("agent_id", ["", "../agent-defs/expense-agent", "expense-agent\n", "/etc"])
def test_agent_id_cannot_leave_the_directory(agent_id: str) -> None:
    assert not definition.has_definition(AGENT_DEFS, agent_id)
    assert definition.has_definition(AGENT_DEFS, "expense-agent")


def test_unreachable_definition_is_not_an_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(_: Path) -> bool:
        raise PermissionError

    monkeypatch.setattr(Path, "is_file", denied)
    source = definition.read_source(AGENT_DEFS, "expense-agent")
    assert source == definition.DefinitionSource(None, None)


def test_fastmcp_writes_nothing_by_itself() -> None:
    from aiagenthub_harness import gateway  # noqa: F401

    logger = logging.getLogger("fastmcp")
    assert logger.handlers == [] and logger.propagate
