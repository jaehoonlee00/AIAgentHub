"""진입 API의 경로(contracts/api/openapi.yaml)."""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Annotated, Any
from uuid import UUID

from aiagenthub_harness import Harness
from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg.rows import DictRow
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints
from starlette.exceptions import HTTPException

from aiagenthub_api.config import IDENTIFIER
from aiagenthub_api.identity import Authenticate, Caller
from aiagenthub_api.logs import utc
from aiagenthub_api.problems import Problem
from aiagenthub_api.runner import Runner
from aiagenthub_api.store import Run, Store

logger = logging.getLogger("aiagenthub_api.app")

KEEP_ALIVE_SECONDS: float = 15
TITLE_LENGTH = 80
# 이어진 빈칸, 줄바꿈, 제어 문자(C0, DEL, C1). 대화의 이름에서 빈칸 하나가 된다.
BLANKS = re.compile(r"[\s\x00-\x1f\x7f-\x9f]+")
FIELDS = {"message", "agent_id", "session_id", "Last-Event-ID"}


def _no_nul(text: str) -> str:
    if "\0" in text:  # PostgreSQL의 text에 저장할 수 없다
        raise ValueError("NUL 문자는 쓸 수 없다")
    return text


MessageText = Annotated[
    str, StringConstraints(min_length=1, max_length=8000), AfterValidator(_no_nul)
]


class NewMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: MessageText


class NewSession(NewMessage):
    # 빈 문자열은 "보내지 않음"이다. 보낸 값은 형식을 검사하므로 빈 문자열이 될 수 없다.
    agent_id: Annotated[str, StringConstraints(pattern=IDENTIFIER)] = ""


async def identify(request: Request) -> Caller:
    """요청한 사람. 한 요청에서 한 번만 본다. 아래의 오류 처리기도 같은 답을 쓴다."""
    if not hasattr(request.state, "caller"):
        request.state.caller = await request.app.state.authenticate(request.headers)
    return request.state.caller


User = Annotated[Caller, Depends(identify)]


def create_app(
    harness: Harness,
    store: Store,
    runner: Runner,
    default_agent_id: str,
    authenticate: Authenticate,
) -> FastAPI:
    # 자동 문서는 화면을 외부 CDN에서 받고, 명세의 원본은 contracts/이므로 끈다.
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.state.authenticate = authenticate
    app.add_exception_handler(Problem, _on_problem)
    app.add_exception_handler(RequestValidationError, _on_invalid)
    app.add_exception_handler(HTTPException, _on_http_error)
    app.add_exception_handler(Exception, _on_crash)

    def accept(run: Run, user: Caller) -> dict[str, str]:
        runner.start(run, user)
        return {
            "session_id": str(run.session_id),
            "run_id": str(run.run_id),
            "status": "running",
        }

    @app.post("/v1/sessions", status_code=202)
    async def create_session(user: User, body: NewSession) -> dict[str, str]:
        agent_id = body.agent_id or default_agent_id
        if not harness.has_agent(agent_id):
            raise Problem("agent_not_found")
        return accept(await store.create_session(agent_id, user.name, body.message), user)

    @app.get("/v1/sessions")
    async def list_sessions(user: User) -> dict[str, Any]:
        own, others = await store.sessions(user)
        listed = {"own": [_session_summary(session) for session in own]}
        if others is not None:
            listed["others"] = [_session_summary(session) for session in others]
        return listed

    @app.get("/v1/sessions/{session_id}")
    async def get_session(user: User, session_id: UUID) -> dict[str, Any]:
        return _session_view(*await store.session(session_id, user))

    @app.post("/v1/sessions/{session_id}/messages", status_code=202)
    async def send_message(user: User, session_id: UUID, body: NewMessage) -> dict[str, str]:
        return accept(await store.add_message(session_id, user, body.message), user)

    @app.post("/v1/sessions/{session_id}/resume", status_code=202)
    async def resume_session(user: User, session_id: UUID) -> dict[str, str]:
        return accept(await store.resume(session_id, user), user)

    @app.get("/v1/sessions/{session_id}/events")
    async def stream_events(
        user: User,
        session_id: UUID,
        last_event_id: Annotated[int, Header(alias="Last-Event-ID", ge=0)] = 0,
    ) -> StreamingResponse:
        await store.require_session(session_id, user)
        return StreamingResponse(
            _stream(store, runner, session_id, last_event_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/healthz")
    async def health() -> Response:
        try:
            async with asyncio.timeout(3):
                await store.ping()
        except Exception:
            logger.warning("health.failed", exc_info=True)
            return Response(status_code=503)
        return Response()

    return app


async def _stream(store: Store, runner: Runner, session_id: UUID, seq: int) -> AsyncIterator[str]:
    while True:
        changed = runner.changed(session_id)  # 읽기 전에 얻는다
        events = await store.events_after(session_id, seq)
        for event in events:
            seq = event["seq"]
            yield _sse(event)
        if events:
            continue
        if changed is None:
            return
        try:
            async with asyncio.timeout(KEEP_ALIVE_SECONDS):
                await changed.wait()
        except TimeoutError:
            yield ": keep-alive\n\n"


def _sse(event: DictRow) -> str:
    body = {
        "seq": event["seq"],
        "run_id": str(event["run_id"]),
        "type": event["type"],
        "at": utc(event["at"]),
        "data": event["data"],
    }
    line = json.dumps(body, ensure_ascii=False)
    # SSE의 줄바꿈은 아니지만 줄바꿈으로 보고 자르는 클라이언트가 있다(httpx).
    for char in "\x85\u2028\u2029":
        line = line.replace(char, f"\\u{ord(char):04x}")
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {line}\n\n"


def submitted_requests(completed: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """성공한 도구 호출의 이벤트(저장한 순서)에서 접수된 신청을 읽는다.

    결과가 JSON 객체이고 맨 위에 글자열 `request_id`와 `status`가 있는 것이다
    (contracts/tools/README.md의 "접수하고 끝나는 도구의 결과"). 접수한 때의 상태다.
    신청 번호로 한 번만 싣는다. 재개가 같은 단계를 다시 보내면 같은 번호가 둘일 수 있다.
    """
    found: dict[str, dict[str, str]] = {}
    for event in completed:
        data = event["data"]
        try:
            result = json.loads(data["result"])
            origin = {"tool": data["tool"], "call_id": data["call_id"]}
        # JSON이 아니다(조회 도구의 글이 대개 그렇다). 꼴이 틀린 이벤트도 조회를 깨뜨리지 않는다.
        except (ValueError, RecursionError, TypeError, KeyError):
            continue
        if not isinstance(result, dict):
            continue
        request_id, status = result.get("request_id"), result.get("status")
        if not isinstance(request_id, str) or not isinstance(status, str):
            continue
        # 길이는 계약(openapi.yaml)의 것이다. 넘는 값은 신청 번호로 보지 않는다.
        if not 0 < len(request_id) <= 64 or not 0 < len(status) <= 32:
            continue
        found.setdefault(
            request_id,
            {
                "request_id": request_id,
                "status_at_submission": status,
                "tool": origin["tool"],
                "run_id": str(event["run_id"]),
                "call_id": origin["call_id"],
            },
        )
    return list(found.values())


def session_title(message: str) -> str:
    """첫 질문으로 만든 대화의 이름. 저장하지 않는다. 사람이 쓴 글이라 화면은 글자로만 그린다."""
    return BLANKS.sub(" ", message).strip()[:TITLE_LENGTH].rstrip()


def _session_summary(session: DictRow) -> dict[str, Any]:
    return {
        "session_id": str(session["session_id"]),
        "title": session_title(session["first_message"]),
        "created_by": session["created_by"],
        "status": session["status"],
        "created_at": utc(session["created_at"]),
        "last_run_at": utc(session["last_run_at"]),
    }


def _session_view(
    session: DictRow, runs: list[DictRow], completed: list[DictRow]
) -> dict[str, Any]:
    return {
        "session_id": str(session["session_id"]),
        "agent_id": session["agent_id"],
        "created_by": session["created_by"],
        "status": runs[-1]["status"],
        "created_at": utc(session["created_at"]),
        "runs": [
            {
                "run_id": str(run["run_id"]),
                "resumes_run_id": run["resumes_run_id"] and str(run["resumes_run_id"]),
                "message": run["message"],
                "subject": run["subject"],
                "requested_by": run["requested_by"],
                "status": run["status"],
                "error_code": run["error_code"],
                "answer": run["answer"],
                "trace_id": run["trace_id"],
                "started_at": utc(run["started_at"]),
                "finished_at": run["finished_at"] and utc(run["finished_at"]),
            }
            for run in runs
        ],
        "submitted_requests": submitted_requests(completed),
    }


async def _on_problem(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, Problem)
    return error.response()


async def _on_invalid(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    if (refused := await _refused(request)) is not None:
        return refused
    # 받은 값은 되돌려주지 않는다. 필드 이름도 약속에 있는 것만 적는다.
    names = {str(part) for item in error.errors() for part in item["loc"]} & FIELDS
    detail = f"형식이 틀린 곳: {', '.join(sorted(names))}" if names else "본문의 형식이 틀렸다"
    return Problem("invalid_request", detail).response()


async def _on_http_error(request: Request, error: Exception) -> JSONResponse:
    """프레임워크가 만드는 오류. 없는 경로와 메서드, 읽을 수 없는 본문이 여기로 온다."""
    assert isinstance(error, HTTPException)
    if error.status_code == 404:
        return Problem("not_found").response()
    if error.status_code == 405:
        return Problem("method_not_allowed").response(error.headers)
    if error.status_code < 500:
        return await _refused(request) or Problem("invalid_request").response()
    return Problem("internal_error").response()


async def _on_crash(request: Request, error: Exception) -> JSONResponse:
    # 응답을 보낸 뒤 프레임워크가 예외를 다시 올리고, uvicorn이 남긴 로그에 종류와 위치가 남는다.
    return Problem("internal_error").response()


async def _refused(request: Request) -> JSONResponse | None:
    """본문은 신원보다 먼저 읽히므로, 본문이 틀렸어도 신원 오류를 앞세운다."""
    try:
        await identify(request)
    except Problem as problem:
        return problem.response()
    return None
