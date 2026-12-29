"""클라이언트가 계약의 요청을 보내고 응답을 읽는지 본다. 서버는 계약의 모양만 흉내 낸다."""

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from aiagenthub_evals.api_client import ApiClient, ApiError
from aiagenthub_evals.contracts import ROOT, validator
from aiagenthub_evals.serving import running
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

SESSION = "3f0e7a52-5c0e-4a39-9d5e-6a3f0f6f1a01"
RUN = "0b0c2f0e-6a52-4c55-9a55-0f8f5f2f7f10"


class Stub:
    def __init__(self) -> None:
        self.received: list[tuple[str, str, str, Any]] = []
        self.polls_left = 2
        self.release = False

    async def accept(self, request: Request) -> Response:
        raw = await request.body()
        self.received.append(
            (
                request.method,
                request.url.path,
                request.headers["x-user-id"],
                json.loads(raw) if raw else None,
            )
        )
        if request.url.path.endswith("/messages"):
            problem = {"type": "about:blank", "title": "x", "status": 409}
            problem["code"] = "resume_required"
            return JSONResponse(problem, 409, media_type="application/problem+json")
        body = {"session_id": SESSION, "run_id": RUN, "status": "running"}
        return JSONResponse(body, 202)

    async def session(self, _: Request) -> Response:
        self.polls_left -= 1
        status = "running" if self.polls_left > 0 else "interrupted"
        return JSONResponse({"session_id": SESSION, "status": status})

    async def events(self, request: Request) -> Response:
        after = int(request.headers["last-event-id"])

        async def stream() -> AsyncIterator[str]:
            yield ": keep-alive\n\n"
            for seq in range(after + 1, 4):
                while seq == 3 and not self.release:
                    await asyncio.sleep(0.01)
                data = {"text": "영업\\1팀\nid: 9"}
                event = {
                    "seq": seq,
                    "run_id": RUN,
                    "type": "message.assistant",
                    "at": "2026-12-29T02:26:38.383Z",
                    "data": data,
                }
                line = json.dumps(event, ensure_ascii=False)
                yield f"id: {seq}\nevent: message.assistant\ndata: {line}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")


@pytest.fixture
def stub() -> Stub:
    return Stub()


@pytest.fixture
def url(stub: Stub) -> Iterator[str]:
    base = "/v1/sessions/{session_id}"
    app = Starlette(
        routes=[
            Route("/v1/sessions", stub.accept, methods=["POST"]),
            Route(f"{base}/messages", stub.accept, methods=["POST"]),
            Route(f"{base}/resume", stub.accept, methods=["POST"]),
            Route(f"{base}/events", stub.events, methods=["GET"]),
            Route(base, stub.session, methods=["GET"]),
        ]
    )
    with running(app) as address:
        yield address


def test_requests_follow_the_contract(url: str, stub: Stub) -> None:
    client = ApiClient(url, "finance-01")
    assert client.start("질문") == SESSION
    assert client.start("질문", "expense-tester") == SESSION
    assert ApiClient(url, "ops-01").resume(SESSION) == RUN
    with pytest.raises(ApiError) as caught:
        client.send(SESSION, "후속")
    assert (caught.value.status, caught.value.code) == (409, "resume_required")
    path = f"/v1/sessions/{SESSION}"
    assert stub.received == [
        ("POST", "/v1/sessions", "finance-01", {"message": "질문"}),
        (
            "POST",
            "/v1/sessions",
            "finance-01",
            {"message": "질문", "agent_id": "expense-tester"},
        ),
        ("POST", f"{path}/resume", "ops-01", None),
        ("POST", f"{path}/messages", "finance-01", {"message": "후속"}),
    ]
    openapi = (ROOT / "contracts/api/openapi.yaml").read_text(encoding="utf-8")
    for template in ("/messages:", "/resume:", "/events:"):
        assert f"/v1/sessions/{{session_id}}{template}" in openapi


def test_wait_returns_the_finished_session(url: str, stub: Stub) -> None:
    client = ApiClient(url, "finance-01")
    assert client.wait(SESSION)["status"] == "interrupted"
    stub.polls_left = 1000
    with pytest.raises(TimeoutError):
        client.wait(SESSION, seconds=0.2)


def test_events_arrive_while_the_run_is_going(url: str, stub: Stub) -> None:
    client = ApiClient(url, "finance-01")
    events = client.events(SESSION)
    # 셋째 이벤트는 아직 나오지 않았다. 앞의 둘은 기다리지 않고 받아야 한다.
    first = [next(events), next(events)]
    assert [event["seq"] for event in first] == [1, 2]
    stub.release = True
    assert [event["seq"] for event in events] == [3]
    assert first[0]["data"]["text"] == "영업\\1팀\nid: 9"
    validator("harness/event.schema.json").validate(first[0])
    assert [event["seq"] for event in client.events(SESSION, after=2)] == [3]
