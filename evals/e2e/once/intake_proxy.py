"""하네스와 게이트웨이 사이에 끼우는 가짜 중계 서버. intake-proxy.compose.yaml이 띄운다.

전용 신청의 호출은 게이트웨이에 정말로 보내고 답까지 받은 뒤, 그 답을 하네스에 주지 않는다. 그래서
신청은 접수됐는데 부른 쪽은 모르는 때를 정해 만든다. 나머지 요청은 받은 대로 넘긴다.

- INTAKE_PROXY_MODE=hold: 답을 쥐고 아무것도 주지 않는다. 그동안 하네스를 죽인다.
- INTAKE_PROXY_MODE=fail: 같은 요청을 글자 그대로 한 번 더 보낸 뒤 502를 준다.
"""

import asyncio
import json
import os

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

GATEWAY = "http://gateway:9102"
TRANSFER_TOOL = "request_budget_transfer"
MODE = os.environ["INTAKE_PROXY_MODE"]
SENDS = {"hold": 1, "fail": 2}[MODE]
# 연결마다 새로 정해지는 헤더. 넘기지 않는다.
HOP = {"host", "connection", "content-length", "transfer-encoding", "keep-alive"}

http = httpx.AsyncClient(base_url=GATEWAY, trust_env=False, timeout=60)


def is_transfer(body: bytes) -> bool:
    try:
        message = json.loads(body)
    except ValueError:
        return False
    return (
        isinstance(message, dict)
        and message.get("method") == "tools/call"
        and message["params"]["name"] == TRANSFER_TOOL
    )


async def relay(request: Request) -> Response:
    body = await request.body()
    headers = [(name, value) for name, value in request.headers.items() if name not in HOP]
    path = request.url.path

    if is_transfer(body):
        for _ in range(SENDS):
            # 응답의 본문까지 읽고 돌아온다. 접수가 끝난 것이다.
            await http.request(request.method, path, headers=headers, content=body)
        if MODE == "hold":
            await asyncio.Event().wait()
        return Response("bad gateway", 502)

    sent = http.build_request(request.method, path, headers=headers, content=body)
    answer = await http.send(sent, stream=True)
    kept = {name: value for name, value in answer.headers.items() if name not in HOP}
    return StreamingResponse(
        answer.aiter_raw(), answer.status_code, kept, background=BackgroundTask(answer.aclose)
    )


app = Starlette(routes=[Route("/{path:path}", relay, methods=["GET", "POST", "DELETE"])])

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=9302, log_level="warning")
