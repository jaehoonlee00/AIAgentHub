"""여는 경로의 표(contracts/console/openapi.yaml). 여기 없는 것은 받지 않는다."""

import re
from dataclasses import dataclass
from typing import Literal

from .keycloak import Side
from .sessions import MARGIN_SECONDS, RUN_MARGIN_SECONDS

# 값 전체를 견준다. 퍼센트로 적은 글자는 풀지 않으므로 맞지 않는다.
_NUMBERS = {
    "session_id": r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    "request_id": r"TRQ-[0-9A-HJKMNP-TV-Z]{8}",
    "name": r"[A-Za-z0-9._-]{1,200}",
}


@dataclass(frozen=True)
class Route:
    method: Literal["GET", "POST"]
    template: str
    kind: Literal["screen", "asset", "health", "login", "callback", "logout", "me", "relay"]
    side: Side = "api"
    margin: float = MARGIN_SECONDS
    stream: bool = False
    query: tuple[str, ...] = ()  # 넘기는 질의 인자

    def match(self, path: str) -> dict[str, str] | None:
        """경로의 꼴이 맞으면 번호들. 번호의 형식은 보지 않는다."""
        shape = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", self.template)
        matched = re.fullmatch(shape, path)
        return matched and matched.groupdict()

    def upstream_path(self, numbers: dict[str, str]) -> str:
        """서비스의 경로. 요청의 글이 아니라 이 표의 것에 형식을 본 번호를 넣는다."""
        return self.template.removeprefix(f"/{self.side}").format_map(numbers)


def well_formed(numbers: dict[str, str]) -> bool:
    return all(re.fullmatch(_NUMBERS[key], value) for key, value in numbers.items())


_SESSION = "/api/v1/sessions/{session_id}"
_REQUEST = "/desk/v1/transfer-requests/{request_id}"
ROUTES = (
    Route("GET", "/", "screen"),
    Route("GET", "/sessions/{session_id}", "screen"),
    Route("GET", "/approvals", "screen"),
    Route("GET", "/approvals/{request_id}", "screen"),
    Route("GET", "/transfers/{request_id}", "screen"),
    Route("GET", "/assets/{name}", "asset"),
    Route("GET", "/healthz", "health"),
    Route("GET", "/login", "login"),
    Route("GET", "/callback", "callback"),
    Route("POST", "/logout", "logout"),
    Route("GET", "/me", "me"),
    Route("GET", "/api/v1/sessions", "relay"),
    Route("POST", "/api/v1/sessions", "relay", margin=RUN_MARGIN_SECONDS),
    Route("GET", _SESSION, "relay"),
    Route("POST", f"{_SESSION}/messages", "relay", margin=RUN_MARGIN_SECONDS),
    Route("POST", f"{_SESSION}/resume", "relay", margin=RUN_MARGIN_SECONDS),
    Route("GET", f"{_SESSION}/events", "relay", stream=True),
    Route("GET", "/desk/v1/transfer-requests", "relay", "desk", query=("status",)),
    Route("GET", _REQUEST, "relay", "desk"),
    Route("GET", f"{_REQUEST}/trail", "relay", "desk"),
    Route("POST", f"{_REQUEST}/approve", "relay", "desk"),
    Route("POST", f"{_REQUEST}/reject", "relay", "desk"),
)


def find(method: str, path: str) -> tuple[Route | None, dict[str, str], list[str]]:
    """(맞는 길, 번호들, 그 경로에서 쓸 수 있는 메서드). 메서드가 비었으면 없는 경로다."""
    methods = []
    for route in ROUTES:
        numbers = route.match(path)
        if numbers is None:
            continue
        if route.method == method:
            return route, numbers, [method]
        methods.append(route.method)
    return None, {}, methods


def is_screen(path: str) -> bool:
    """README.md의 "화면의 주소"에 값 전체가 맞는가."""
    route, numbers, _ = find("GET", path)
    return route is not None and route.kind == "screen" and well_formed(numbers)
