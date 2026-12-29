"""환경 변수로 받는 설정(contracts/common.md의 "설정"). 비밀은 받지 않는다."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_PACKAGES_DIR = "packages/context"


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Settings:
    packages_dir: Path
    gateway_config: Path
    lookup_url: str
    decision_log: Path


def _is_http_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return False
    # 주소에 사용자 이름이나 비밀번호를 싣지 않는다. 검사 서비스는 자격증명을 받지 않는다.
    return parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc


def load(env: Mapping[str, str]) -> Settings:
    invalid = []
    gateway_config = env.get("CONTRACT_CHECK_GATEWAY_CONFIG", "")
    if not gateway_config:
        invalid.append("CONTRACT_CHECK_GATEWAY_CONFIG")
    lookup_url = env.get("CONTRACT_LOOKUP_URL", "")
    if not _is_http_url(lookup_url):
        invalid.append("CONTRACT_LOOKUP_URL")
    decision_log = env.get("CONTRACT_DECISION_LOG_PATH", "")
    if not decision_log:
        invalid.append("CONTRACT_DECISION_LOG_PATH")
    if invalid:
        raise ConfigError(invalid)
    return Settings(
        packages_dir=Path(env.get("CONTEXT_PACKAGES_DIR") or DEFAULT_PACKAGES_DIR),
        gateway_config=Path(gateway_config),
        lookup_url=lookup_url,
        decision_log=Path(decision_log),
    )
