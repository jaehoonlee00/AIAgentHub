"""가짜 OpenAI 호환 엔드포인트로 agent.py를 돌려 상태 저장과 재개를 확인한다.

    uv run --locked python verify.py

PostgreSQL이 떠 있어야 한다(저장소 루트에서 make up). harness_min 데이터베이스를 지우고 새로 만든다.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg  # ty: ignore[unresolved-import]

ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://aiagenthub:local-only@127.0.0.1:5432/aiagenthub"
)
DB_URL = ADMIN_URL.rsplit("/", 1)[0] + "/harness_min"
HERE = Path(__file__).parent

requests: list[dict] = []
stall_next_answer = threading.Event()  # 켜면 도구 결과를 받은 뒤의 답을 한 번 붙잡는다
stalled = threading.Event()


class FakeModel(BaseHTTPRequestHandler):
    """도구 결과가 없으면 도구를 부르고, 있으면 그 내용으로 답한다."""

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        requests.append({"path": self.path, "body": body})
        last = body["messages"][-1]
        if last["role"] == "tool":
            if stall_next_answer.is_set():
                stall_next_answer.clear()
                stalled.set()
                time.sleep(60)
                return
            message = {"role": "assistant", "content": f"조회 결과입니다. {last['content']}"}
            finish = "stop"
        else:
            call = {
                "id": "call_1",
                "type": "function",
                "function": {"name": "lookup_budget", "arguments": '{"department": "기획팀"}'},
            }
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
            finish = "tool_calls"
        data = json.dumps(
            {
                "id": "fake",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


def main() -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS harness_min WITH (FORCE)")
        conn.execute("CREATE DATABASE harness_min")

    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tool_log = Path(tempfile.mkdtemp()) / "tool.log"
    tool_log.touch()
    env = {
        **os.environ,
        "MODEL_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
        "MODEL_NAME": "fake-model",
        "MODEL_API_KEY": "not-a-real-key",
        "DATABASE_URL": DB_URL,
        "TOOL_LOG": str(tool_log),
        "LANGSMITH_TRACING": "false",
    }

    def agent(*args: str, **extra: str) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, str(HERE / "agent.py"), *args],
            env={**env, **extra},
            stdout=subprocess.PIPE,
            text=True,
        )

    def finish(process: subprocess.Popen) -> dict:
        out, _ = process.communicate(timeout=60)
        assert process.returncode == 0, f"종료 코드 {process.returncode}"
        return json.loads(out)

    def tool_runs() -> int:
        return len(tool_log.read_text().splitlines())

    def report(name: str, detail: object) -> None:
        print(f"[통과] {name}: {json.dumps(detail, ensure_ascii=False)}", flush=True)

    # 1. 중단 없이 끝까지
    result = finish(agent("start", "normal", "기획팀 예산 얼마 남았어?"))
    assert "1200만원" in result["last"] and tool_runs() == 1 and len(requests) == 2
    assert {r["path"] for r in requests} == {"/v1/chat/completions"}
    report("모델 → 도구 → 모델", result)
    names = [t["function"]["name"] for t in requests[0]["body"]["tools"]]
    report("모델에 보낸 도구 목록", names)

    # 2. 도구 실행 뒤 강제 종료하고 새 프로세스에서 재개
    requests.clear()
    tool_log.write_text("")
    stall_next_answer.set()
    process = agent("start", "killed", "기획팀 예산 얼마 남았어?")
    assert stalled.wait(60), "두 번째 모델 호출에 이르지 못했다"
    process.kill()
    process.wait()
    assert tool_runs() == 1 and len(requests) == 2
    result = finish(agent("resume", "killed"))
    assert "1200만원" in result["last"] and result["pid"] != process.pid
    assert result["messages"] == ["human", "ai", "tool", "ai"]
    assert tool_runs() == 1, "재개하면서 도구를 다시 실행했다"
    assert len(requests) == 3, "끝난 모델 호출을 되풀이했다"
    report("SIGKILL 뒤 재개", {**result, "tool_runs": tool_runs(), "model_calls": len(requests)})

    # 3. 도구 실행 전에 승인을 기다리며 멈추고, 새 프로세스에서 승인
    requests.clear()
    tool_log.write_text("")
    result = finish(agent("start", "approval", "기획팀 예산은?", REQUIRE_APPROVAL="1"))
    assert result["interrupted"] and tool_runs() == 0
    report("승인 대기", result)
    result = finish(agent("approve", "approval", REQUIRE_APPROVAL="1"))
    assert "1200만원" in result["last"] and tool_runs() == 1 and not result["interrupted"]
    report("승인 뒤 재개", result)

    with psycopg.connect(DB_URL) as conn:
        rows = conn.execute(
            "SELECT thread_id, count(*) FROM checkpoints GROUP BY 1 ORDER BY 1"
        ).fetchall()
    assert {r[0] for r in rows} == {"approval", "killed", "normal"}
    report("PostgreSQL에 남은 체크포인트 수", dict(rows))


if __name__ == "__main__":
    main()
