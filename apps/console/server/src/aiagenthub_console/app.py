"""여는 경로. 지금은 뼈대라 /healthz뿐이다(contracts/console/openapi.yaml)."""

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route


async def health(_: Request) -> Response:
    return Response(headers={"Cache-Control": "no-store"})


def create_app() -> Starlette:
    return Starlette(routes=[Route("/healthz", health)])
