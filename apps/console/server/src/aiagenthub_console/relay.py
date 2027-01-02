"""정해진 요청을 두 서비스로 넘긴다(contracts/console/README.md의 "넘기기").

한 번 보낸 것을 다시 보내지 않는다. 세션이 끊기면 조회와 스트림은 그 자리에서 닫고,
이미 보낸 바꾸는 요청은 끝까지 두되 결과를 주지 않는다.
"""

import asyncio
import logging
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any

import httpx
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from .keycloak import Side
from .problems import Problem
from .sessions import Session

logger = logging.getLogger("aiagenthub_console.relay")

CONNECT_SECONDS = 3.0
ANSWER_SECONDS = 30.0
SILENCE_SECONDS = 45.0  # 스트림의 조각 사이
CLOSE_SECONDS = 1.0
# 브라우저의 헤더에서 옮기는 것은 이것뿐이다.
PASSED = (b"content-type", b"accept", b"last-event-id")


@dataclass(frozen=True, repr=False)
class Call:
    method: str
    side: Side
    url: str
    query: httpx.QueryParams
    headers: list[tuple[bytes, bytes]]
    body: bytes
    stream: bool


class _Failed(Exception):
    """쓸 수 있는 답을 받지 못했다. sent가 거짓이면 연결도 하지 못해 보낸 것이 없다."""

    def __init__(self, sent: bool) -> None:
        super().__init__()
        self.sent = sent


class Relay:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self.stopping = asyncio.Event()  # 프로세스를 끝낸다. 스트림만 닫는다

    async def read(
        self, call: Call, session: Session, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """조회와 스트림. 세션이 끊기거나 브라우저가 떠나면 위쪽도 끊는다."""
        started = False
        streaming = False  # 스트림을 열었고 아직 끝을 보내지 않았다

        async def watched(message: Any) -> None:
            nonlocal started
            started = True
            await send(message)

        async def work() -> None:
            nonlocal streaming
            answer = await self._open(call)
            try:
                if not (call.stream and _is_stream(answer)):
                    await _whole(answer)(scope, receive, watched)
                    return
                streaming = True
                await watched(_start(answer))
                try:
                    async for chunk in answer.aiter_bytes():
                        await watched(_chunk(chunk))
                except httpx.HTTPError as error:
                    _log(call, error)
                await watched(_chunk(b"", last=True))
                streaming = False
            finally:
                await answer.aclose()

        signals: list[Coroutine[Any, Any, Any]] = [session.ended.wait(), _left(receive)]
        if call.stream:
            signals.append(self.stopping.wait())
        working = asyncio.create_task(work())
        others = [asyncio.create_task(signal) for signal in signals]
        try:
            await asyncio.wait({working, *others}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (working, *others):
                task.cancel()
            await asyncio.wait({working, *others})
        if not working.cancelled() and (error := working.exception()) is not None:
            if not isinstance(error, _Failed):
                raise error
            if not session.ended.is_set():
                raise Problem("service_unreachable")
        if not started:
            if session.ended.is_set():
                raise Problem("login_required", reason="login_ended")
            if self.stopping.is_set():
                raise Problem("service_unreachable")
        elif streaming and working.cancelled():
            # 읽지 않는 브라우저를 기다리지 않는다. 못 닫으면 서버가 연결을 끊는다.
            try:
                async with asyncio.timeout(CLOSE_SECONDS):
                    await send(_chunk(b"", last=True))
            except TimeoutError:
                pass

    async def change(
        self, call: Call, session: Session, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """바꾸는 요청. 브라우저가 떠나거나 세션이 끊겨도 보낸 것을 끊지 않는다."""

        async def work() -> Response:
            answer = await self._open(call)
            await answer.aclose()
            return _whole(answer)

        working = asyncio.create_task(work())
        over = asyncio.create_task(session.ended.wait())
        try:
            await asyncio.wait({working, over}, return_when=asyncio.FIRST_COMPLETED)
            if session.ended.is_set():
                # 이 결과를 볼 사람이 바뀌었다. 반영됐을 수 있으므로 되지 않았다고도 하지 않는다.
                await Problem("result_unknown").response()(scope, receive, send)
                await asyncio.wait({working})
                working.exception()
                return
            try:
                answer = working.result()
            except _Failed as failed:
                code = "result_unknown" if failed.sent else "service_unreachable"
                raise Problem(code) from None
            await answer(scope, receive, send)
        finally:
            over.cancel()
            working.cancel()

    async def _open(self, call: Call) -> httpx.Response:
        """보내고 답을 받는다. 이벤트 스트림이면 헤더까지, 아니면 본문까지 받아 온다."""
        request = self._http.build_request(
            call.method, call.url, params=call.query, headers=call.headers, content=call.body
        )
        answer = None
        try:
            # 연결의 시간은 httpx가 따로 잰다. 여기서 끝난 것은 연결한 뒤다.
            async with asyncio.timeout(CONNECT_SECONDS + ANSWER_SECONDS):
                answer = await self._http.send(request, stream=True)
                if not (call.stream and _is_stream(answer)):
                    await answer.aread()
                return answer
        except (httpx.HTTPError, TimeoutError) as error:
            _log(call, error)
            if answer is not None:
                await answer.aclose()
            sent = not isinstance(error, httpx.ConnectError | httpx.ConnectTimeout)
            raise _Failed(sent) from None


def _is_stream(answer: httpx.Response) -> bool:
    kind = answer.headers.get("content-type", "").partition(";")[0].strip().lower()
    return answer.status_code == 200 and kind == "text/event-stream"


def _kind(answer: httpx.Response) -> list[tuple[bytes, bytes]]:
    """답의 헤더에서 옮기는 것은 Content-Type뿐이다."""
    return [(b"content-type", v) for k, v in answer.headers.raw if k.lower() == b"content-type"][:1]


def _whole(answer: httpx.Response) -> Response:
    response = Response(answer.content, answer.status_code)
    response.raw_headers += _kind(answer)
    return response


def _start(answer: httpx.Response) -> dict[str, Any]:
    return {
        "type": "http.response.start",
        "status": answer.status_code,
        "headers": _kind(answer),
    }


def _chunk(body: bytes, *, last: bool = False) -> dict[str, Any]:
    return {"type": "http.response.body", "body": body, "more_body": not last}


def _log(call: Call, error: Exception) -> None:
    extra = {"upstream": call.side, "error_type": type(error).__name__}
    logger.warning("relay.failed", extra=extra)


async def _left(receive: Receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass
