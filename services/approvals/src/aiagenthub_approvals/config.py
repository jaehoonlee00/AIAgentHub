"""환경 변수로 받는 설정(contracts/common.md의 "M3에서 더하는 것"). 비밀은 받지 않는다."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Settings:
    policy_url: str
    writer_url: str
    approval_log: Path


def _base_url(value: str) -> str | None:
    """http나 https의 주소. 끝의 빗금을 뗀다. 아니면 None이다."""
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    # 주소에 사용자 이름이나 비밀번호를 싣지 않는다. 승인 창구는 자격증명을 받지 않는다.
    # 질의 인자가 붙은 물음은 OPA가 401로 답한다(contracts/policy/README.md의 "묻는 방법").
    if "@" in parts.netloc or parts.query or parts.fragment or "?" in value or "#" in value:
        return None
    return value.rstrip("/")


def load(env: Mapping[str, str]) -> Settings:
    invalid = []
    policy_url = _base_url(env.get("POLICY_URL", ""))
    if policy_url is None:
        invalid.append("POLICY_URL")
    writer_url = _base_url(env.get("LEDGER_WRITER_URL", ""))
    if writer_url is None:
        invalid.append("LEDGER_WRITER_URL")
    approval_log = env.get("APPROVAL_LOG_PATH", "")
    if not approval_log:
        invalid.append("APPROVAL_LOG_PATH")
    if policy_url is None or writer_url is None or invalid:
        raise ConfigError(invalid)
    return Settings(policy_url, writer_url, Path(approval_log))
