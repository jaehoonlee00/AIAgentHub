"""시험 스팬을 OTLP/HTTP로 보내고, 세션 ID로 Langfuse API에서 다시 읽어 확인한다.

python3 infra/langfuse/verify.py [비밀 디렉터리]

이 컴퓨터의 루프백 포트로 붙는다. 포트를 바꿔 띄웠으면 LANGFUSE_PORT를 같은 값으로 준다.
"""

import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent / ".local"
TIMEOUT_SECONDS = 60

type Attributes = dict[str, str | bool | int]


def input_message(text: str) -> str:
    """OpenTelemetry GenAI의 메시지 배열. 하네스가 보내는 것과 같은 형식이다."""
    message = {"role": "user", "parts": [{"type": "text", "content": text}]}
    return json.dumps([message], ensure_ascii=False)


def output_message(text: str) -> str:
    message = {
        "role": "assistant",
        "parts": [{"type": "text", "content": text}],
        "finish_reason": "stop",
    }
    return json.dumps([message], ensure_ascii=False)


def build_spans(session_id: str) -> list[tuple[str, Attributes]]:
    """contracts/telemetry/span-attributes.schema.json을 따르는 스팬 셋. 첫째가 뿌리다.

    글을 스팬마다 다르게 둔다. 같으면 하나가 비어도 다른 것과 맞아 보인다.
    """
    common: Attributes = {
        "session.id": session_id,
        "user.id": "langfuse-verify",
        "aiagenthub.run_id": str(uuid.uuid4()),
        "gen_ai.agent.name": "langfuse-verify",
    }
    return [
        (
            "invoke_agent langfuse-verify",
            common
            | {
                "gen_ai.operation.name": "invoke_agent",
                "aiagenthub.resumed": False,
                "aiagenthub.agent_definition_sha256": "0" * 64,
                "gen_ai.input.messages": input_message("실행의 시험 질문"),
                "gen_ai.output.messages": output_message("실행의 시험 답"),
            },
        ),
        (
            "chat verify-model",
            common
            | {
                "gen_ai.operation.name": "chat",
                "gen_ai.request.model": "verify-model",
                "gen_ai.input.messages": input_message("모델 호출의 시험 질문"),
                "gen_ai.output.messages": output_message("모델 호출의 시험 답"),
                "gen_ai.usage.input_tokens": 11,
                "gen_ai.usage.output_tokens": 7,
            },
        ),
        (
            "execute_tool verify_tool",
            common
            | {
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": "verify_tool",
                "aiagenthub.call_id": str(uuid.uuid4()),
                "gen_ai.tool.call.id": "call_1",
                "gen_ai.tool.call.arguments": '{"team": "시험팀"}',
                "gen_ai.tool.call.result": '{"remaining": 1200}',
            },
        ),
    ]


def encode_value(value: str | bool | int) -> dict[str, str | bool]:
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    return {"stringValue": value}


def encode_request(trace_id: str, spans: list[tuple[str, Attributes]]) -> dict:
    """OTLP/HTTP의 JSON 형식. 둘째부터는 뿌리의 자식으로 넣는다."""
    now = time.time_ns()
    root_id = secrets.token_hex(8)
    encoded = []
    for index, (name, attributes) in enumerate(spans):
        span = {
            "traceId": trace_id,
            "spanId": root_id if index == 0 else secrets.token_hex(8),
            "name": name,
            "kind": 1,
            "startTimeUnixNano": str(now - 1_000_000_000 + index * 100_000_000),
            "endTimeUnixNano": str(now if index == 0 else now - 500_000_000 + index * 100_000_000),
            "attributes": [{"key": k, "value": encode_value(v)} for k, v in attributes.items()],
        }
        if index > 0:
            span["parentSpanId"] = root_id
        encoded.append(span)
    scope_spans = [{"scope": {"name": "aiagenthub.langfuse-verify"}, "spans": encoded}]
    service = [{"key": "service.name", "value": {"stringValue": "langfuse-verify"}}]
    return {"resourceSpans": [{"resource": {"attributes": service}, "scopeSpans": scope_spans}]}


class Client:
    def __init__(self, base_url: str, header: str) -> None:
        name, _, value = header.partition("=")
        self.base_url = base_url
        self.headers = {name: urllib.parse.unquote(value), "Content-Type": "application/json"}
        # 루프백으로만 붙는다. 환경에 프록시가 잡혀 있어도 키를 프록시로 보내지 않는다.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base_url + path, data=data, headers=self.headers)
        with self.opener.open(request, timeout=10) as response:
            return json.load(response)

    def observations(self, session_id: str) -> list[dict]:
        query = urllib.parse.urlencode({"sessionId": session_id, "fields": "core,basic,io"})
        return self.call(f"/api/public/v2/observations?{query}")["data"]


def find_problems(
    sent: list[tuple[str, Attributes]], received: list[dict], trace_id: str
) -> list[str]:
    """보낸 스팬마다 같은 트레이스에 입력과 출력이 그대로 있는지 본다."""
    problems = []
    remaining = {
        (item["input"], item["output"]) for item in received if item["traceId"] == trace_id
    }
    for name, attributes in sent:
        is_tool = attributes["gen_ai.operation.name"] == "execute_tool"
        keys = ("gen_ai.tool.call.arguments", "gen_ai.tool.call.result")
        if not is_tool:
            keys = ("gen_ai.input.messages", "gen_ai.output.messages")
        if (attributes[keys[0]], attributes[keys[1]]) not in remaining:
            problems.append(f"입력이나 출력이 없다: {name}")
    return problems


def read_env_file(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if line)


def main() -> int:
    secrets_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    settings = read_env_file(secrets_dir / "otlp.env")
    base_url = f"http://127.0.0.1:{os.environ.get('LANGFUSE_PORT') or '3000'}"
    path = urllib.parse.urlsplit(settings["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"]).path
    client = Client(base_url, settings["OTEL_EXPORTER_OTLP_TRACES_HEADERS"])

    session_id = str(uuid.uuid4())
    trace_id = secrets.token_hex(16)
    spans = build_spans(session_id)
    try:
        client.call(path, encode_request(trace_id, spans))
        started = time.monotonic()
        received: list[dict] = []
        while len(received) < len(spans) and time.monotonic() - started < TIMEOUT_SECONDS:
            time.sleep(0.5)
            received = client.observations(session_id)
    except urllib.error.HTTPError as error:
        print(f"실패: Langfuse가 {error.code}로 답했다 ({urllib.parse.urlsplit(error.url).path})")
        return 1
    except OSError as error:
        print(f"실패: {base_url}에 닿지 못했다 ({type(error).__name__})")
        return 1

    if len(received) != len(spans):
        print(f"실패: 스팬 {len(spans)}개를 보냈는데 {len(received)}개를 읽었다")
        return 1
    problems = find_problems(spans, received, trace_id)
    if problems:
        print("\n".join(f"실패: {problem}" for problem in problems))
        return 1
    print(f"통과: 스팬 {len(spans)}개의 입력과 출력을 세션 ID로 다시 읽었다")
    port = base_url.rsplit(":", 1)[1]
    print(f"화면: http://localhost:{port}/project/aiagenthub/sessions/{session_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
