"""콘솔과 그 뒤의 서비스 사이에 끼워, 콘솔이 넘긴 요청을 적어 두는 중계.

두 서비스는 받은 조회를 기록에도 로그에도 남기지 않는다. 막힌 요청이 정말 닿지 않았는지와, 콘솔이
무엇을 실어 보냈는지는 여기서 본다. 콘솔은 정해진 이름(NAMES)으로 부르고 이 중계가 서비스로 넘긴다.
구성에 끼우는 것은 evals/e2e/browser/console-tap.compose.yaml, 부르는 것은 Stack.tap_console이다.

적어 둔 것에는 로그인 토큰이 그대로 있다. 메모리에만 두고 로그에 쓰지 않는다. 시험은 컨테이너 안에서
읽어(read_received) 받은 자리에서 Secret으로 감싼다.

서비스에 닿지 못하면 502로 답한다. 콘솔이 연결조차 못 한 것과 다르므로, 서비스를 내려 보는 시험에는
끼우지 않는다.

실행: python -m aiagenthub_evals.console_tap --host 0.0.0.0
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from aiagenthub_evals.keycloak import read_claims
from aiagenthub_evals.secret import Secret
from aiagenthub_evals.serving import main

PORT = 9203
# 콘솔이 부르는 호스트 이름마다 받은 쪽의 이름과 진짜 주소
NAMES = {
    "tap-api": ("api", "http://api-hop:8000"),
    "tap-desk": ("desk", "http://approvals:8010"),
    "tap-keycloak": ("keycloak", "http://keycloak:8080"),
}
# 연결마다 새로 정해지는 헤더. 넘기지 않는다.
HOP = {"host", "connection", "content-length", "transfer-encoding", "keep-alive"}
# Keycloak과 주고받는 값 가운데 비밀인 것. 남은 기록에서 찾을 때 쓴다.
SECRET_FIELDS = {"code", "code_verifier", "refresh_token", "access_token", "id_token"}

# 컨테이너 안에서 적어 둔 것을 읽는 명령
READ = (
    "import urllib.request as u; "
    f"print(u.urlopen('http://127.0.0.1:{PORT}/_test/requests', timeout=10).read().decode())"
)


@dataclass(frozen=True)
class Received:
    """콘솔이 넘겨 서비스에 간 요청 하나."""

    to: str  # api(진입 API), desk(승인 창구), keycloak
    method: str
    path: str
    query: str
    headers: tuple[str, ...]  # 실려 온 헤더의 이름. 소문자다
    authorization: Secret | None
    secrets: dict[str, Secret]  # Keycloak과 주고받은 토큰, 코드, 확인값
    status: int | None  # 서비스의 답. 아직 받지 못했으면 None

    @property
    def user(self) -> str | None:
        """실려 간 로그인 토큰의 사람."""
        if self.authorization is None:
            return None
        token = Secret(self.authorization.reveal().removeprefix("Bearer "))
        return read_claims(token).get("preferred_username")


def read_received(text: Secret) -> list[Received]:
    """READ의 출력을 읽는다."""
    try:
        return [_received(line) for line in json.loads(text.reveal())]
    except (KeyError, TypeError, ValueError):
        pass  # 여기의 프레임들은 받은 글을 그대로 들고 있다. 잇지 않고 밖에서 새로 낸다
    raise ValueError("중계가 적어 둔 것을 읽을 수 없다")


def _received(line: dict[str, Any]) -> Received:
    authorization = line["authorization"]
    return Received(
        to=line["to"],
        method=line["method"],
        path=line["path"],
        query=line["query"],
        headers=tuple(line["headers"]),
        authorization=None if authorization is None else Secret(authorization),
        secrets={name: Secret(value) for name, value in line["secrets"].items()},
        status=line["status"],
    )


def create_app(names: dict[str, tuple[str, str]] = NAMES) -> Starlette:
    http = httpx.AsyncClient(trust_env=False, timeout=60)
    requests: list[dict[str, Any]] = []

    async def relay(request: Request) -> Response:
        name = request.url.hostname or ""
        if name not in names:
            return Response(status_code=404)
        to, target = names[name]
        body = await request.body()
        kept: dict[str, Any] = {
            "to": to,
            "method": request.method,
            "path": request.url.path,
            "query": request.url.query,
            "headers": sorted(set(request.headers.keys()) - HOP),
            "authorization": request.headers.get("authorization"),
            "secrets": {},
            "status": None,
        }
        requests.append(kept)
        if to == "keycloak":
            keep_secrets(kept, dict(parse_qsl(body.decode("utf-8", "replace"))))
        headers = [(n, v) for n, v in request.headers.items() if n not in HOP]
        # 질의까지 받은 글자 그대로 넘긴다.
        address = target + request.scope["raw_path"].decode("ascii")
        if request.url.query:
            address += f"?{request.url.query}"
        sent = http.build_request(request.method, address, headers=headers, content=body)
        try:
            answer = await http.send(sent, stream=True)
        except httpx.HTTPError:
            return Response(status_code=502)
        kept["status"] = answer.status_code
        back = {n: v for n, v in answer.headers.items() if n not in HOP}
        if to != "keycloak":
            return StreamingResponse(pieces(answer), answer.status_code, back)
        try:
            whole = await answer.aread()
        finally:
            await answer.aclose()
        back.pop("content-encoding", None)  # aread가 이미 풀었다
        try:
            keep_secrets(kept, json.loads(whole))
        except ValueError:
            pass
        return Response(whole, answer.status_code, back)

    async def read_requests(_: Request) -> Response:
        return JSONResponse(requests)

    methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    return Starlette(
        routes=[
            Route("/_test/requests", read_requests, methods=["GET"]),
            Route("/{path:path}", relay, methods=methods),
        ]
    )


async def pieces(answer: httpx.Response) -> AsyncIterator[bytes]:
    """조각을 오는 대로 넘긴다. 콘솔이 끊으면 서비스와의 연결도 닫는다."""
    try:
        async for piece in answer.aiter_raw():
            yield piece
    finally:
        await answer.aclose()


def keep_secrets(kept: dict[str, Any], given: Any) -> None:
    if isinstance(given, dict):
        kept["secrets"] |= {n: v for n, v in given.items() if n in SECRET_FIELDS and v}


if __name__ == "__main__":
    main(create_app(), "aiagenthub_evals.console_tap", PORT)
