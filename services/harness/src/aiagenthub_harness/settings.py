"""환경 변수에서 읽는 설정(contracts/common.md). 값은 오류와 로그에 넣지 않는다."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from langsmith.utils import tracing_is_enabled
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    database_url: SecretStr = field(repr=False)
    model_base_url: str
    model_name: str
    model_api_key: SecretStr = field(repr=False)
    model_timeout: float
    max_model_calls: int
    agent_defs_dir: Path
    tool_contracts_dir: Path
    gateway_url: str
    tool_timeout: float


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
        agent_defs_dir=directory("AGENT_DEFS_DIR", "packages/agent-defs"),
        tool_contracts_dir=directory("TOOL_CONTRACTS_DIR", "contracts/tools"),
        gateway_url=url("MCP_GATEWAY_URL"),
        tool_timeout=number("TOOL_TIMEOUT_SECONDS", float, 60.0),
    )
    # LANGCHAIN_TRACING_V2처럼 다른 이름으로도 켜지므로 변수가 아니라 결과를 본다.
    if tracing_is_enabled():
        invalid.append("LANGSMITH_TRACING")
    # 추적을 끄면 trace_id가 0이 되고 traceparent가 나가지 않아 감사 기록과 이을 수 없다.
    if env.get("OTEL_SDK_DISABLED", "").strip().lower() == "true":
        invalid.append("OTEL_SDK_DISABLED")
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


def _is_conninfo(value: str) -> bool:
    try:
        conninfo_to_dict(value)
    except psycopg.Error:
        return False
    return True
