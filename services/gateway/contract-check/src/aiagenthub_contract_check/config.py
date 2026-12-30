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
    policy_url: str
    controls_file: Path


def _is_http_url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return False
    # 주소에 사용자 이름이나 비밀번호를 싣지 않는다. 검사 서비스는 자격증명을 받지 않는다.
    return parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc


def _is_policy_url(value: str) -> bool:
    """OPA의 주소. 뒤에 경로를 붙여 묻는다. 질의 인자가 붙은 물음은 OPA가 401로 거부한다."""
    if not _is_http_url(value):
        return False
    parts = urlsplit(value)
    return not parts.query and not parts.fragment and "?" not in value and "#" not in value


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
    policy_url = env.get("POLICY_URL", "")
    if not _is_policy_url(policy_url):
        invalid.append("POLICY_URL")
    controls_file = env.get("CONTROLS_FILE", "")
    if not controls_file:
        invalid.append("CONTROLS_FILE")
    if invalid:
        raise ConfigError(invalid)
    return Settings(
        packages_dir=Path(env.get("CONTEXT_PACKAGES_DIR") or DEFAULT_PACKAGES_DIR),
        gateway_config=Path(gateway_config),
        lookup_url=lookup_url,
        decision_log=Path(decision_log),
        policy_url=policy_url,
        controls_file=Path(controls_file),
    )
