"""환경 변수로 받는 설정(contracts/common.md의 "M3에서 더하는 것"과 "단계 2에서 더하는 것").

비밀은 받지 않는다. 신원의 방식에는 기본값이 없다. 시험용 신원이 설정이 빠진 탓에 켜지지 않게 한다.
"""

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
class Oidc:
    """로그인 토큰을 확인하는 데 쓰는 것. 둘 다 비밀이 아니다."""

    issuer: str
    jwks_url: str


@dataclass(frozen=True)
class Settings:
    policy_url: str
    writer_url: str
    approval_log: Path
    oidc: Oidc | None  # IDENTITY_MODE가 header면 None이다
    # 처리 기록의 조회가 읽을 파일. 없어도 뜨고, 그 단계만 찾지 못함이 된다.
    audit_log: Path | None = None
    decision_log: Path | None = None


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


def _optional_path(env: Mapping[str, str], variable: str) -> Path | None:
    """읽을 수 있는지는 시작할 때 보지 않는다. 읽는 쪽의 고장이 승인을 막지 않게 한다."""
    value = env.get(variable, "")
    return Path(value) if value else None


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
    mode = env.get("IDENTITY_MODE", "")
    oidc = None
    if mode == "oidc":
        issuer, jwks_url = env.get("OIDC_ISSUER", ""), env.get("OIDC_JWKS_URL", "")
        # 토큰의 iss와 글자까지 견줄 값이라 고쳐 쓰지 않는다. 끝에 빗금이 붙은 값도 받지 않는다.
        if _base_url(issuer) != issuer:
            invalid.append("OIDC_ISSUER")
        if _base_url(jwks_url) is None:
            invalid.append("OIDC_JWKS_URL")
        oidc = Oidc(issuer, jwks_url)
    elif mode != "header":
        invalid.append("IDENTITY_MODE")
    if policy_url is None or writer_url is None or invalid:
        raise ConfigError(invalid)
    return Settings(
        policy_url,
        writer_url,
        Path(approval_log),
        oidc,
        audit_log=_optional_path(env, "TRAIL_AUDIT_LOG_PATH"),
        decision_log=_optional_path(env, "TRAIL_DECISION_LOG_PATH"),
    )
