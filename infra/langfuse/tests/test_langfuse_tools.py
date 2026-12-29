import base64
import importlib.util
import json
import stat
from pathlib import Path
from types import ModuleType
from urllib.parse import unquote

import pytest

LANGFUSE_DIR = Path(__file__).resolve().parents[1]
SPAN_SCHEMA = LANGFUSE_DIR.parents[1] / "contracts/telemetry/span-attributes.schema.json"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, LANGFUSE_DIR / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


make_secrets = load("make_secrets")
verify = load("verify")


def test_secrets_are_private_and_never_overwritten(tmp_path: Path):
    target = tmp_path / "secrets"

    assert make_secrets.write_secrets(target) is True
    before = {path.name: path.read_bytes() for path in target.iterdir()}
    assert make_secrets.write_secrets(target) is False

    assert {path.name: path.read_bytes() for path in target.iterdir()} == before
    assert stat.S_IMODE(target.stat().st_mode) == 0o700
    assert {stat.S_IMODE(path.stat().st_mode) for path in target.iterdir()} == {0o600}
    assert list(tmp_path.iterdir()) == [target]


def test_otlp_header_carries_the_project_keys():
    files = make_secrets.build_files()

    header = files["otlp.env"]["OTEL_EXPORTER_OTLP_TRACES_HEADERS"]
    name, _, value = header.partition("=")
    scheme, _, encoded = unquote(value).partition(" ")
    web = files["web.env"]
    keys = f"{web['LANGFUSE_INIT_PROJECT_PUBLIC_KEY']}:{web['LANGFUSE_INIT_PROJECT_SECRET_KEY']}"
    assert (name, scheme) == ("Authorization", "Basic")
    assert base64.b64decode(encoded).decode() == keys


def test_harness_file_has_only_otlp_settings_and_no_license_key():
    files = make_secrets.build_files()

    # 하네스에 넘길 파일에는 전송에 필요한 둘만 있다.
    assert set(files["otlp.env"]) == {
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
        "OTEL_EXPORTER_OTLP_TRACES_HEADERS",
    }
    # 상용 키를 넣으면 TELEMETRY_ENABLED=false가 무시된다.
    assert all("LANGFUSE_EE_LICENSE_KEY" not in values for values in files.values())


def test_verify_spans_follow_the_telemetry_contract():
    schema = json.loads(SPAN_SCHEMA.read_text(encoding="utf-8"))
    variants = {v["properties"]["gen_ai.operation.name"]["const"]: v for v in schema["oneOf"]}
    spans = verify.build_spans("5f0c7a52-6b0e-4a55-9a0a-6d0f7f1c2b11")

    assert [attributes["gen_ai.operation.name"] for _, attributes in spans] == list(variants)
    for _, attributes in spans:
        variant = variants[attributes["gen_ai.operation.name"]]
        assert set(schema["required"]) | set(variant["required"]) <= set(attributes)
        assert set(attributes) <= set(schema["properties"]) | set(variant["properties"])


def test_verify_messages_use_the_parts_format_of_the_contract():
    # 스키마는 메시지가 글인지만 본다. 글 안의 형식은 스키마의 설명에 있어 여기서 본다.
    spans = verify.build_spans("5f0c7a52-6b0e-4a55-9a0a-6d0f7f1c2b11")
    found = [
        (key, json.loads(value))
        for _, attributes in spans
        for key, value in attributes.items()
        if key.endswith(".messages")
    ]

    assert [key for key, _ in found] == ["gen_ai.input.messages", "gen_ai.output.messages"] * 2
    for key, (message,) in found:
        is_output = key == "gen_ai.output.messages"
        assert set(message) == {"role", "parts"} | ({"finish_reason"} if is_output else set())
        assert message["role"] == ("assistant" if is_output else "user")
        assert message.get("finish_reason") == ("stop" if is_output else None)
        (part,) = message["parts"]
        assert set(part) == {"type", "content"}
        assert part["type"] == "text"
        assert isinstance(part["content"], str) and part["content"]


@pytest.mark.parametrize("lost", [0, 1, 2])
@pytest.mark.parametrize("field", ["input", "output"])
def test_find_problems_reports_any_span_that_lost_its_text(lost: int, field: str):
    spans = verify.build_spans("5f0c7a52-6b0e-4a55-9a0a-6d0f7f1c2b11")
    received = [
        {
            "traceId": "t",
            "input": attributes.get("gen_ai.input.messages")
            or attributes["gen_ai.tool.call.arguments"],
            "output": attributes.get("gen_ai.output.messages")
            or attributes["gen_ai.tool.call.result"],
        }
        for _, attributes in spans
    ]
    assert verify.find_problems(spans, received, "t") == []

    received[lost][field] = None
    assert verify.find_problems(spans, received, "t") == [f"입력이나 출력이 없다: {spans[lost][0]}"]
