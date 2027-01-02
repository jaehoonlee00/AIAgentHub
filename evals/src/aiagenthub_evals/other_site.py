"""콘솔과 출처가 다른 페이지를 여는 작은 서버(AC-M4-12).

서버 하나가 두 출처가 된다. 콘솔은 http://localhost:<콘솔의 포트>다. 이 서버를 127.0.0.1로 열면
호스트가 다르고, localhost로 열면 포트만 다르다. 브라우저는 뒤의 것을 콘솔과 같은 사이트로 보아
쿠키를 싣는다.
페이지의 스크립트에는 아무 제한도 걸지 않는다.
"""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

from aiagenthub_evals.secret import Secret
from aiagenthub_evals.serving import running


@dataclass(frozen=True)
class Visit:
    """이 서버가 받은 요청 하나. 콘솔의 쿠키가 실려 올 수 있어 값은 감싼다."""

    method: str
    path: str
    host: str
    cookies: dict[str, Secret]


class OtherSite:
    def __init__(self, port: int, pages: dict[str, str], visits: list[Visit]) -> None:
        self.other_host = f"http://127.0.0.1:{port}"  # 호스트가 다르다(다른 사이트)
        self.other_port = f"http://localhost:{port}"  # 포트만 다르다(같은 사이트)
        self._pages, self.visits = pages, visits

    def put(self, html: str, path: str = "/") -> str:
        """path에 놓을 페이지. 두 출처에 같이 놓인다. path를 돌려준다."""
        self._pages[path] = html
        return path


@contextmanager
def other_site() -> Generator[OtherSite]:
    pages: dict[str, str] = {}
    visits: list[Visit] = []

    async def answer(request: Request) -> Response:
        path = request.url.path
        cookies = {name: Secret(value) for name, value in request.cookies.items()}
        visits.append(Visit(request.method, path, request.headers["host"], cookies))
        if path not in pages:
            return Response(status_code=404)
        return HTMLResponse(pages[path], headers={"Cache-Control": "no-store"})

    app = Starlette(routes=[Route("/{path:path}", answer, methods=["GET", "POST"])])
    with running(app) as address:
        yield OtherSite(urlsplit(address).port or 0, pages, visits)
