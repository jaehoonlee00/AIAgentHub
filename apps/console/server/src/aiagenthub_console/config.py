"""환경 변수로 받는 설정(contracts/console/README.md의 "설정"). 비밀은 받지 않는다."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from .web import Web, WebError

WEB_DIR = "/app/console-web"
_ORIGIN = re.compile(r"(https?)://([a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?", re.ASCII)


class ConfigError(Exception):
    """없거나 틀린 변수의 이름만 담는다."""

    def __init__(self, variables: list[str]) -> None:
        super().__init__(", ".join(variables))
        self.variables = variables


@dataclass(frozen=True)
class Settings:
    origin: str
    issuer: str  # 브라우저를 보낼 Keycloak
    backchannel: str  # 이 서버가 부르는 Keycloak
    api: str
    desk: str
    web: Web


def _origin(value: str) -> str | None:
    """브라우저가 Origin에 적는 꼴이어야 한다. 기본 포트는 브라우저가 적지 않는다."""
    matched = _ORIGIN.fullmatch(value)
    if matched is None or matched[3] == {"http": "80", "https": "443"}[matched[1]]:
        return None
    return value if int(matched[3] or 1) < 65536 else None


def _base_url(value: str) -> str | None:
    """http나 https의 주소. 끝의 빗금을 뗀다. 아니면 None이다."""
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    if "@" in parts.netloc or "?" in value or "#" in value:
        return None
    return value.rstrip("/")


def _issuer(value: str) -> str | None:
    """두 서비스가 iss와 글자까지 견주는 값이라 고쳐 쓰지 않는다."""
    return value if _base_url(value) == value else None


def _web(value: str) -> Web | None:
    try:
        return Web.read(value or WEB_DIR)
    except WebError:
        return None


def load(env: Mapping[str, str]) -> Settings:
    origin = _origin(env.get("CONSOLE_ORIGIN", ""))
    issuer = _issuer(env.get("OIDC_ISSUER", ""))
    backchannel = _base_url(env.get("OIDC_BACKCHANNEL_URL", ""))
    api = _base_url(env.get("CONSOLE_API_URL", ""))
    desk = _base_url(env.get("CONSOLE_APPROVALS_URL", ""))
    web = _web(env.get("CONSOLE_WEB_DIR", ""))
    if origin and issuer and backchannel and api and desk and web:
        return Settings(origin, issuer, backchannel, api, desk, web)
    found = {
        "CONSOLE_ORIGIN": origin,
        "OIDC_ISSUER": issuer,
        "OIDC_BACKCHANNEL_URL": backchannel,
        "CONSOLE_API_URL": api,
        "CONSOLE_APPROVALS_URL": desk,
        "CONSOLE_WEB_DIR": web,
    }
    raise ConfigError([name for name, value in found.items() if not value])
