"""가짜 OTLP/HTTP 서버와, 받은 스팬을 계약에 비추어 보는 함수.

실행: python -m aiagenthub_evals.fake_otlp --host 0.0.0.0
"""

import base64
import gzip
import json
import zlib
from typing import Any

import httpx
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from opentelemetry.proto.common.v1.common_pb2 import AnyValue
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from aiagenthub_evals.contracts import validator
from aiagenthub_evals.serving import main

PORT = 9202
PROTOBUF = "application/x-protobuf"
STATUS = {0: "UNSET", 1: "OK", 2: "ERROR"}


def value_of(value: AnyValue) -> Any:
    kind = value.WhichOneof("value")
    if kind is None:
        return None
    if kind == "array_value":
        return [value_of(item) for item in value.array_value.values]
    if kind == "kvlist_value":
        return {item.key: value_of(item.value) for item in value.kvlist_value.values}
    if kind == "bytes_value":
        return base64.b64encode(value.bytes_value).decode()
    return getattr(value, kind)


def read_spans(request: ExportTraceServiceRequest) -> list[dict[str, Any]]:
    return [
        {
            "trace_id": span.trace_id.hex(),
            "span_id": span.span_id.hex(),
            "parent_span_id": span.parent_span_id.hex() or None,
            "name": span.name,
            "scope": scope.scope.name,
            "start_ns": span.start_time_unix_nano,
            "end_ns": span.end_time_unix_nano,
            "status": STATUS.get(span.status.code, str(span.status.code)),
            "attributes": {item.key: value_of(item.value) for item in span.attributes},
        }
        for resource in request.resource_spans
        for scope in resource.scope_spans
        for span in scope.spans
    ]


def create_app() -> Starlette:
    spans: list[dict[str, Any]] = []
    raw: list[bytes] = []
    rejected: list[dict[str, Any]] = []

    async def receive(request: Request) -> Response:
        """/_test/ 밖의 모든 요청. 거부한 것도 남겨야 다른 형식으로 샌 것이 드러난다."""
        body = await request.body()
        packed = request.headers.get("content-encoding") == "gzip"
        try:
            body = gzip.decompress(body) if packed else body
            broken = False
        except (OSError, EOFError, zlib.error):
            broken = True
        raw.append(body)
        content_type = request.headers.get("content-type", "").split(";")[0].strip()
        message = ExportTraceServiceRequest()
        if (request.method, request.url.path) != ("POST", "/v1/traces"):
            return reject(request, 404)
        if content_type != PROTOBUF:
            return reject(request, 415)
        try:
            message.ParseFromString(body)
        except DecodeError:
            broken = True
        if broken:
            return reject(request, 400)
        spans.extend(read_spans(message))
        return Response(ExportTraceServiceResponse().SerializeToString(), media_type=PROTOBUF)

    def reject(request: Request, status: int) -> Response:
        rejected.append({"method": request.method, "path": request.url.path, "status": status})
        return Response(status_code=status)

    async def read_rejected(_: Request) -> Response:
        return JSONResponse(rejected)

    async def find(request: Request) -> Response:
        session_id = request.query_params.get("session_id")
        return JSONResponse(
            [
                span
                for span in spans
                if session_id is None or span["attributes"].get("session.id") == session_id
            ]
        )

    async def read_raw(_: Request) -> Response:
        return Response(b"\n".join(raw), media_type="application/octet-stream")

    async def reset(_: Request) -> Response:
        spans.clear()
        raw.clear()
        rejected.clear()
        return Response(status_code=204)

    return Starlette(
        routes=[
            Route("/_test/spans", find, methods=["GET"]),
            Route("/_test/raw", read_raw, methods=["GET"]),
            Route("/_test/rejected", read_rejected, methods=["GET"]),
            Route("/_test/reset", reset, methods=["POST"]),
            Route("/{path:path}", receive, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
        ]
    )


class FakeOtlp:
    """시험이 가짜 OTLP 서버를 다루는 쪽."""

    def __init__(self, url: str) -> None:
        self.endpoint = f"{url}/v1/traces"  # OTEL_EXPORTER_OTLP_TRACES_ENDPOINT에 넣는 모양
        self._http = httpx.Client(base_url=url, trust_env=False, timeout=10)

    def spans(self, session_id: str | None = None) -> list[dict[str, Any]]:
        """받은 순서대로. session_id를 주면 그 세션의 것만."""
        params = {} if session_id is None else {"session_id": session_id}
        return self._http.get("/_test/spans", params=params).raise_for_status().json()

    def raw(self) -> bytes:
        """받은 본문 전부(압축은 푼 것). 거부한 요청의 것도 들어 있다.

        spans()에 없는 자리까지 비밀을 찾을 때 쓴다.
        """
        return self._http.get("/_test/raw").raise_for_status().content

    def rejected(self) -> list[dict[str, Any]]:
        """받지 않은 요청. method, path, status. 하네스가 약속대로 보냈으면 비어 있다."""
        return self._http.get("/_test/rejected").raise_for_status().json()

    def reset(self) -> None:
        self._http.post("/_test/reset").raise_for_status()


NAMED_BY = {
    "invoke_agent": "gen_ai.agent.name",
    "chat": "gen_ai.request.model",
    "execute_tool": "gen_ai.tool.name",
}


def span_problems(span: dict[str, Any]) -> list[str]:
    """contracts/telemetry/의 약속과 다른 점. 없으면 빈 목록."""
    attributes = span["attributes"]
    schema = validator("telemetry/span-attributes.schema.json")
    problems = [f"{item.json_path}: {item.message}" for item in schema.iter_errors(attributes)]
    operation = attributes.get("gen_ai.operation.name")
    if operation in NAMED_BY:
        expected = f"{operation} {attributes.get(NAMED_BY[operation])}"
        if span["name"] != expected:
            problems.append(f"이름이 '{expected}'이 아니다: {span['name']}")
    # *.result도 계약에는 JSON이라고 적혀 있지만 '모델에게 돌려준 글'이라 형식을 보지 않는다.
    for key, value in attributes.items():
        if key.startswith("gen_ai.") and key.endswith((".messages", ".arguments")):
            try:
                json.loads(value)
            except (TypeError, ValueError):
                problems.append(f"{key}가 JSON이 아니다")
    failed = span["status"] == "ERROR"
    if "error.type" in attributes and not failed:
        problems.append("error.type이 있는데 상태가 ERROR가 아니다")
    if failed and operation == "execute_tool" and "error.type" not in attributes:
        problems.append("실패한 도구 호출에 error.type이 없다")
    return problems


if __name__ == "__main__":
    main(create_app(), "aiagenthub_evals.fake_otlp", PORT)
