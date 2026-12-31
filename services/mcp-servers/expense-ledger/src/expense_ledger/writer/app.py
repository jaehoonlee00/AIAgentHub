"""실행 서비스의 HTTP(contracts/approvals/writer.openapi.yaml).

부른 쪽을 인증하지 않는다. 승인 창구만 닿는 네트워크에 둔다(docs/architecture/m3.md 1절).
"""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import AsyncGenerator, Coroutine
from typing import Any
from uuid import UUID

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from expense_ledger.writer import store

logger = logging.getLogger("expense_ledger.writer.app")

# 도는 동안 approved로 남은 신청을 다시 보는 간격
RESUME_SECONDS = 30
# 멈출 때 하던 결정과 실행을 기다리는 시간. 잠금 5초와 문장 10초 몇 개를 덮는다.
DRAIN_SECONDS = 20
MAX_BODY_BYTES = 8 * 1024
MAX_DEPARTMENTS = 32

STATUSES = ("pending", "approved", "rejected", "executed", "failed")
_REQUEST_ID = re.compile(r"TRQ-[0-9A-HJKMNP-TV-Z]{8}")
_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
# 거절 사유가 받지 않는 글자(contracts/approvals/README.md의 "거절 사유"). DB의 제약과 같다.
_NOT_ONE_LINE = re.compile("[\u0000-\u001f\u007f-\u009f\u2028\u2029]")
MAX_REASON = 200

# code: (상태, 제목)
CODES = {
    "invalid_request": (400, "요청의 형식이 틀렸다"),
    "self_approval": (403, "신청한 사람은 자기 신청을 결정하지 못한다"),
    "not_found": (404, "그런 경로가 없다"),
    "request_not_found": (404, "그런 신청이 없다"),
    "method_not_allowed": (405, "그 경로에서 쓸 수 없는 메서드다"),
    "already_decided": (409, "이미 반대로 끝난 신청이다"),
    "internal_error": (500, "서버 안에서 오류가 났다. 결정이었다면 반영됐는지 신청을 읽어 본다"),
    "ledger_unavailable": (503, "DB에서 하지 못했다. 이 요청으로 바뀐 것이 없다"),
    "credentials_unavailable": (
        503,
        "금고에서 DB의 자격증명을 받지 못했다. 이 요청으로 바뀐 것이 없다",
    ),
}


class Problem(Exception):
    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail

    def response(self) -> JSONResponse:
        status, title = CODES[self.code]
        body = {"type": "about:blank", "title": title, "status": status, "code": self.code}
        if self.detail is not None:
            body["detail"] = self.detail
        return JSONResponse(body, status, media_type="application/problem+json")


def _request_id(request: Request) -> str:
    request_id = request.path_params["request_id"]
    if not _REQUEST_ID.fullmatch(request_id):
        raise Problem("invalid_request", "신청 번호의 형식이 아니다")
    return request_id


def _storable(text: str) -> bool:
    """DB의 글이 될 수 있는가. NUL과 짝 없는 대리 문자는 되지 못한다."""
    if "\x00" in text:
        return False
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


async def _body(request: Request) -> dict[str, Any]:
    # 브라우저의 다른 출처 페이지가 사전 요청 없이 보낼 수 있는 꼴(text/plain 등)을 받지 않는다.
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/json":
        raise Problem("invalid_request", "본문은 application/json이어야 한다")
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > MAX_BODY_BYTES:
            raise Problem("invalid_request", "본문이 너무 크다")
    try:
        body = json.loads(bytes(received))
    except (ValueError, RecursionError):
        raise Problem("invalid_request", "본문이 JSON이 아니다") from None
    if not isinstance(body, dict):
        raise Problem("invalid_request", "본문이 객체가 아니다")
    return body


def _decision(body: dict[str, Any]) -> tuple[str, UUID]:
    decided_by, decision_id = body.get("decided_by"), body.get("decision_id")
    if not isinstance(decided_by, str) or not _IDENTIFIER.fullmatch(decided_by):
        raise Problem("invalid_request", "decided_by의 형식이 틀렸다")
    if not isinstance(decision_id, str) or not _UUID.fullmatch(decision_id):
        raise Problem("invalid_request", "decision_id가 UUID가 아니다")
    return decided_by, UUID(decision_id)


def _reason(body: dict[str, Any]) -> str:
    reason = body.get("reason")
    if (
        not isinstance(reason, str)
        or not 1 <= len(reason) <= MAX_REASON
        or _NOT_ONE_LINE.search(reason)
        or not _storable(reason)
    ):
        raise Problem("invalid_request", "사유는 1자 이상 200자 이하의 한 줄이어야 한다")
    return reason


class Api:
    def __init__(self, transfers: store.Transfers) -> None:
        self._transfers = transfers
        self._deciding: set[asyncio.Task[Any]] = set()
        self._stopping = asyncio.Event()

    async def _to_the_end[T](self, work: Coroutine[Any, Any, T]) -> T:
        """부른 쪽이 끊어도 시작한 결정과 실행을 그만두지 않는다.

        요청의 취소가 DB의 일에 닿지 않게 따로 돌린다. 멈출 때는 끝나기를 기다린다.
        """
        task = asyncio.ensure_future(work)
        self._deciding.add(task)
        task.add_done_callback(self._deciding.discard)
        return await asyncio.shield(task)

    async def health(self, request: Request) -> Response:
        return Response(status_code=200 if await self._transfers.reachable() else 503)

    async def listing(self, request: Request) -> Response:
        departments = request.query_params.getlist("from_department")
        statuses = request.query_params.getlist("status")
        if not 1 <= len(departments) <= MAX_DEPARTMENTS or any(
            not 1 <= len(name) <= 50 or not _storable(name) for name in departments
        ):
            raise Problem("invalid_request", "from_department가 없거나 형식이 틀렸다")
        if len(statuses) != 1 or statuses[0] not in STATUSES:
            raise Problem("invalid_request", "status가 없거나 틀렸다")
        found = await self._transfers.listing(departments, statuses[0])
        return JSONResponse({"requests": [store.shown(item) for item in found]})

    async def read(self, request: Request) -> Response:
        found = await self._transfers.read(_request_id(request))
        if found is None:
            raise Problem("request_not_found")
        return JSONResponse(store.shown(found))

    async def approve(self, request: Request) -> Response:
        request_id = _request_id(request)
        decided_by, decision_id = _decision(await _body(request))
        done = await self._to_the_end(self._transfers.approve(request_id, decided_by, decision_id))
        return JSONResponse(store.shown(done))

    async def reject(self, request: Request) -> Response:
        request_id = _request_id(request)
        body = await _body(request)
        decided_by, decision_id = _decision(body)
        reason = _reason(body)
        done = await self._to_the_end(
            self._transfers.reject(request_id, decided_by, decision_id, reason)
        )
        return JSONResponse(store.shown(done))

    async def _resume(self) -> None:
        """시작할 때와 그 뒤 30초마다 남은 실행을 마친다."""
        while not self._stopping.is_set():
            try:
                await self._transfers.resume()
            except Exception as error:
                # 접속 실패의 글이 실릴 수 있다. 종류만 남긴다.
                logger.error("writer.resume_failed", extra={"error_type": type(error).__name__})
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(RESUME_SECONDS):
                    await self._stopping.wait()

    @contextlib.asynccontextmanager
    async def lifespan(self, app: Starlette) -> AsyncGenerator[None]:
        resuming = asyncio.create_task(self._resume())
        try:
            yield
        finally:
            self._stopping.set()
            waited = {resuming, *self._deciding}
            _, unfinished = await asyncio.wait(waited, timeout=DRAIN_SECONDS)
            if unfinished:
                logger.error("writer.stopped_unfinished", extra={"count": len(unfinished)})
            for task in unfinished:
                task.cancel()


_PROBLEMS: dict[type[Exception], str] = {
    store.NotFoundError: "request_not_found",
    store.AlreadyDecidedError: "already_decided",
    store.SelfDecisionError: "self_approval",
    store.UnavailableError: "ledger_unavailable",
    store.NoCredentialsError: "credentials_unavailable",
    # 반영됐는지 모른다. "바뀐 것이 없다"는 코드로 답하지 않는다.
    store.UnknownError: "internal_error",
}


async def _known(request: Request, error: Exception) -> Response:
    if isinstance(error, Problem):
        return error.response()
    return Problem(_PROBLEMS[type(error)]).response()


async def _http(request: Request, error: Exception) -> Response:
    status = error.status_code if isinstance(error, HTTPException) else 500
    code = {404: "not_found", 405: "method_not_allowed"}.get(status, "internal_error")
    return Problem(code).response()


async def _unexpected(request: Request, error: Exception) -> Response:
    # 예외의 글에는 접속 정보나 SQL이 있을 수 있다. 종류와 위치만 남긴다.
    logger.error("request.failed", exc_info=error)
    return Problem("internal_error").response()


def create_app(transfers: store.Transfers) -> Starlette:
    api = Api(transfers)
    base = "/v1/transfer-requests"
    return Starlette(
        routes=[
            Route("/healthz", api.health, methods=["GET"]),
            Route(base, api.listing, methods=["GET"]),
            Route(base + "/{request_id}", api.read, methods=["GET"]),
            Route(base + "/{request_id}/approve", api.approve, methods=["POST"]),
            Route(base + "/{request_id}/reject", api.reject, methods=["POST"]),
        ],
        exception_handlers={
            Problem: _known,
            **dict.fromkeys(_PROBLEMS, _known),
            HTTPException: _http,
            Exception: _unexpected,
        },
        lifespan=api.lifespan,
    )
