"""ext_mcp.proto에서 만든 코드가 잠긴 grpcio, protobuf와 맞물리는지 확인한다."""

import hashlib
import json
from pathlib import Path

import grpc
from aiagenthub_contract_check import ext_mcp_pb2, ext_mcp_pb2_grpc

HERE = Path(__file__).resolve().parents[1]
PROTO = HERE / "proto/aiagenthub_contract_check/ext_mcp.proto"


class Checker(ext_mcp_pb2_grpc.ExtMcpServicer):
    """도구 이름이 deny면 막고 그 밖에는 통과시킨다."""

    async def CheckRequest(  # noqa: N802 (gRPC가 정한 이름)
        self, request: ext_mcp_pb2.McpRequest, context: grpc.aio.ServicerContext
    ) -> ext_mcp_pb2.McpRequestResult:
        params = json.loads(request.mcp_request)
        if params["name"] == "deny":
            agent = request.metadata_context["agent"]
            error = ext_mcp_pb2.AuthorizationError(
                code=ext_mcp_pb2.AuthorizationError.PERMISSION_DENIED, reason=f"no {agent}"
            )
            return ext_mcp_pb2.McpRequestResult(error=error)
        return ext_mcp_pb2.McpRequestResult(**{"pass": ext_mcp_pb2.Pass()})


def request(tool: str) -> ext_mcp_pb2.McpRequest:
    return ext_mcp_pb2.McpRequest(
        service_names=["expense-ledger"],
        method="tools/call",
        # google.protobuf에는 타입 정보가 없다. Struct는 dict로 넣으면 ty가 막지 않는다.
        metadata_context={"agent": "expense-tester"},
        mcp_request=json.dumps({"name": tool, "arguments": {}}).encode(),
        headers=[ext_mcp_pb2.McpHeader(key="traceparent", value=b"00-1-2-01")],
    )


async def test_server_and_client_exchange_a_check() -> None:
    server = grpc.aio.server()
    ext_mcp_pb2_grpc.add_ExtMcpServicer_to_server(Checker(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = ext_mcp_pb2_grpc.ExtMcpStub(channel)
            passed = await stub.CheckRequest(request("allow"), timeout=5)
            denied = await stub.CheckRequest(request("deny"), timeout=5)
    finally:
        await server.stop(None)
    assert passed.WhichOneof("result") == "pass"
    assert denied.WhichOneof("result") == "error"
    assert denied.error.code == ext_mcp_pb2.AuthorizationError.PERMISSION_DENIED
    assert denied.error.reason == "no expense-tester"


def test_wire_names_are_the_gateways() -> None:
    # 사본을 패키지 디렉터리에 뒀어도 게이트웨이가 부르는 이름은 그대로여야 한다.
    service = ext_mcp_pb2.DESCRIPTOR.services_by_name["ExtMcp"]
    assert service.full_name == "agentgateway.dev.ext_mcp.ExtMcp"
    assert [method.name for method in service.methods] == ["CheckRequest", "CheckResponse"]


def test_proto_copy_is_the_one_in_the_readme() -> None:
    digest = hashlib.sha256(PROTO.read_bytes()).hexdigest()
    assert digest in (HERE / "README.md").read_text(encoding="utf-8")
