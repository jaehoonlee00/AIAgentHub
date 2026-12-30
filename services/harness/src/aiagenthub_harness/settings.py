"""환경 변수에서 읽는 설정(contracts/common.md). 값은 오류와 로그에 넣지 않는다."""

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg
from langsmith.utils import tracing_is_enabled
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

logger = logging.getLogger(__name__)

OTLP_ENDPOINT = "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
OTLP_HEADERS = "OTEL_EXPORTER_OTLP_TRACES_HEADERS"
CONTEXT_PACKAGES_DIR = "CONTEXT_PACKAGES_DIR"
HUMAN_TEXT_TOOLS = "AGENT_HUMAN_TEXT_TOOLS"


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr = field(repr=False)
    model_base_url: str
    model_name: str
    model_api_key: SecretStr = field(repr=False)
    model_timeout: float
    max_model_calls: int
    max_tool_calls_per_response: int
    # 사람이 쓴 글을 결과에 싣는 도구. 이 도구를 부른 실행에서는 쓰기 도구를 보내지 않는다.
    human_text_tools: frozenset[str]
    agent_defs_dir: Path
    tool_contracts_dir: Path
    context_packages_dir: Path
    gateway_url: str
    tool_timeout: float
    otlp_endpoint: str | None  # 없으면 트레이스를 보내지 않는다


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """설정을 읽는다. 없거나 틀린 변수가 있으면 이름을 모두 밝히고 실패한다."""
    invalid: list[str] = []

    def text(name: str, default: str = "") -> str:
        value = env.get(name) or default
        # 앞뒤의 공백과 줄바꿈은 헤더와 이름을 깨뜨린다.
        if not value or value != value.strip():
            invalid.append(name)
        return value

    def number[N: (int, float)](name: str, kind: type[N], default: N) -> N:
        try:
            value = kind(env.get(name) or default)
        except ValueError:
            value = kind(0)
        # inf와 nan도 거른다.
        if not 0 < value < 1_000_000:
            invalid.append(name)
        return value

    def names(name: str, default: str) -> frozenset[str]:
        # 변수가 있는데 비었거나 빈 이름이 섞였으면 틀린 것이다. 빈 값으로 규칙을 끌 수 없다.
        # 이름이 도구 계약에 있는지는 여기서 견주지 않는다(contracts/harness/README.md의 5번).
        items = [item.strip() for item in env.get(name, default).split(",")]
        if not all(items):
            invalid.append(name)
        return frozenset(items)

    def url(name: str) -> str:
        value = text(name)
        if value and not _is_http_url(value):
            invalid.append(name)
        return value

    def directory(name: str, default: str) -> Path:
        path = Path(text(name, default))
        if not path.is_dir():
            invalid.append(name)
        return path

    database_url = text("DATABASE_URL")
    if database_url and not _is_conninfo(database_url):
        invalid.append("DATABASE_URL")
    settings = Settings(
        database_url=SecretStr(database_url),
        model_base_url=url("MODEL_BASE_URL"),
        model_name=text("MODEL_NAME"),
        model_api_key=SecretStr(text("MODEL_API_KEY")),
        model_timeout=number("MODEL_TIMEOUT_SECONDS", float, 120.0),
        max_model_calls=number("AGENT_MAX_MODEL_CALLS", int, 20),
        max_tool_calls_per_response=number("AGENT_MAX_TOOL_CALLS_PER_RESPONSE", int, 10),
        human_text_tools=names(HUMAN_TEXT_TOOLS, "get_transfer_requests"),
        agent_defs_dir=directory("AGENT_DEFS_DIR", "packages/agent-defs"),
        tool_contracts_dir=directory("TOOL_CONTRACTS_DIR", "contracts/tools"),
        context_packages_dir=directory(CONTEXT_PACKAGES_DIR, "packages/context"),
        gateway_url=url("MCP_GATEWAY_URL"),
        tool_timeout=number("TOOL_TIMEOUT_SECONDS", float, 60.0),
        otlp_endpoint=url(OTLP_ENDPOINT) if env.get(OTLP_ENDPOINT) else None,
    )
    if settings.max_tool_calls_per_response > 50:
        invalid.append("AGENT_MAX_TOOL_CALLS_PER_RESPONSE")
    # LANGCHAIN_TRACING_V2처럼 다른 이름으로도 켜지므로 변수가 아니라 결과를 본다.
    if tracing_is_enabled():
        invalid.append("LANGSMITH_TRACING")
    # 추적을 끄면 trace_id가 0이 되고 traceparent가 나가지 않아 감사 기록과 이을 수 없다.
    if env.get("OTEL_SDK_DISABLED", "").strip().lower() == "true":
        invalid.append("OTEL_SDK_DISABLED")
    # 형식이 틀리면 전송기가 헤더를 버리고 그 값을 경고에 적으므로 미리 막는다.
    if not _are_headers(env.get(OTLP_HEADERS, "")):
        invalid.append(OTLP_HEADERS)
    # 계약에 없지만 전송기가 위 변수 대신 읽는다. 검사하지 않은 인증 헤더가 나가지 않게 막는다.
    if env.get("OTEL_EXPORTER_OTLP_HEADERS"):
        invalid.append("OTEL_EXPORTER_OTLP_HEADERS")
    if invalid:
        invalid = list(dict.fromkeys(invalid))
        for name in invalid:
            logger.error("config.invalid", extra={"variable": name})
        raise ValueError(f"설정이 없거나 틀렸다: {', '.join(invalid)}")
    return settings


def _is_http_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def _are_headers(value: str) -> bool:
    """비었거나 "이름=값"을 쉼표로 이은 글인지 본다. 값은 퍼센트 인코딩일 수 있다."""
    pairs = [item.strip(" ").partition("=") for item in value.split(",")] if value else []
    return all(
        re.fullmatch(r"[A-Za-z0-9-]+", name)
        # 전송기는 인코딩하지 않은 따옴표, 세미콜론, 역슬래시를 받지 않는다.
        and re.fullmatch(r'[^";\\]+', content)
        and re.fullmatch(r"[ -~]+", unquote(content))
        for name, _, content in pairs
    )


def _is_conninfo(value: str) -> bool:
    try:
        conninfo_to_dict(value)
    except psycopg.Error:
        return False
    return True
