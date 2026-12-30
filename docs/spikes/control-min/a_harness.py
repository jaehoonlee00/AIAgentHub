# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""승인 대기, 재개해도 바뀌지 않는 키, 호출 수 상한을 하네스 쪽에서 본다.

    uv run --no-sync python docs/spikes/control-min/a_harness.py

PostgreSQL 18이 떠 있어야 한다(control-check.md의 "돌리는 법"). control_min_a 데이터베이스를 지우고 새로 만든다.
하네스는 고치지 않는다. runtime.create_deep_agent를 감싸 미들웨어 목록에 하나를 끼워 넣는다.
하네스는 실행마다 새 프로세스(이 파일의 child)로 돌린다. 그래서 "재개"는 언제나 다른 프로세스가 한다.
가짜 모델과 가짜 게이트웨이는 하네스의 시험 도구(services/harness/tests/conftest.py)를 빌려 부모 프로세스에 둔다.
"""

import asyncio
import importlib.util
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from unittest import mock
from uuid import uuid4

import psycopg
import uvicorn

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:local-only@127.0.0.1:55432/postgres"
)
TRANSFER = "request_budget_transfer"
READ = "get_budget_status"
REJECTED = "승인권자가 거절했다. 전용은 실행되지 않았다."


# ---------------------------------------------------------------- child: 하네스 한 번


def child(arguments: list[str]) -> None:
    from aiagenthub_harness import HarnessError, RunRequest, open_harness, runtime
    from langchain.agents.middleware import AgentMiddleware, ToolCallLimitMiddleware
    from langchain.agents.middleware.types import ModelRequest, ModelResponse, ToolCallRequest
    from langchain_core.messages import AIMessage, ToolMessage
    from langgraph.types import interrupt

    session_id, message_id, mode = arguments
    database_url = os.environ["DATABASE_URL"]

    def say(kind: str, **fields: Any) -> None:
        print(json.dumps({"kind": kind, **fields}, ensure_ascii=False), flush=True)

    class ApprovalMiddleware(AgentMiddleware):
        """승인이 필요한 도구면 DB의 승인 줄을 보고, 없으면 만들고 멈춘다(interrupt)."""

        async def awrap_tool_call(
            self,
            request: ToolCallRequest,
            handler: Callable[[ToolCallRequest], Awaitable[Any]],
        ) -> Any:
            call = request.tool_call
            if call["name"] != TRANSFER:
                return await handler(request)
            messages = request.state["messages"]
            [position] = [
                i
                for i, m in enumerate(messages)
                if isinstance(m, AIMessage) and any(c["id"] == call["id"] for c in m.tool_calls)
            ][-1:]
            message = messages[position]
            index = [c["id"] for c in message.tool_calls].index(call["id"])
            # 재개해도 바뀌지 않는 키의 후보. 모두 체크포인트에 든 값에서 나온다.
            key = f"{session_id}:{position}:{index}"
            config = request.runtime.config or {}
            say(
                "key",
                position_key=key,
                tool_call_id=call["id"],
                ai_message_id=message.id,
                task_id=(config.get("configurable") or {}).get("__pregel_task_id"),
                checkpoint_ns=(config.get("metadata") or {}).get("langgraph_checkpoint_ns"),
            )
            with psycopg.connect(database_url, autocommit=True) as db:
                db.execute(
                    "INSERT INTO spike.approvals (key, tool, arguments) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                    (key, call["name"], json.dumps(call["args"], ensure_ascii=False)),
                )
                [status] = db.execute(
                    "SELECT status FROM spike.approvals WHERE key = %s", (key,)
                ).fetchone() or [None]
            say("approval", key=key, status=status)
            if status == "pending":
                answer = interrupt({"approval": key})
                # 입력 없이 재개하면 위의 interrupt가 다시 멈추므로 여기에 오지 않는다.
                say("resumed_with", value=answer)
                status = answer
            if status == "rejected":
                return ToolMessage(
                    content=REJECTED, name=call["name"], tool_call_id=call["id"], status="error"
                )
            return await handler(request)

    class CapMiddleware(AgentMiddleware):
        """응답 하나에 든 도구 호출이 상한을 넘으면 하나도 실행하지 않고 실행을 끝낸다."""

        async def awrap_model_call(
            self,
            request: ModelRequest[Any],
            handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
        ) -> ModelResponse[Any]:
            response = await handler(request)
            asked = len(response.result[-1].tool_calls)
            if asked > 2:
                say("cap", asked=asked, limit=2)
                raise HarnessError("step_limit")  # 진짜로는 새 코드가 필요하다
            return response

    create = runtime.create_deep_agent

    def patched(**options: Any) -> Any:
        files, boundary = options["middleware"]
        extra: list[Any] = {
            "approval": [ApprovalMiddleware()],
            "cap": [CapMiddleware()],
            # 내장 미들웨어. 실행 하나에서 둘까지만 실행하고 나머지는 오류 결과로 돌려준다.
            "builtin-cap": [ToolCallLimitMiddleware(run_limit=2, exit_behavior="continue")],
            "plain": [],
        }[mode]
        # 앞에 있는 것이 바깥을 감싼다. 경계 미들웨어(스팬, 이벤트, 게이트웨이 호출)보다 바깥에 둔다.
        return create(**{**options, "middleware": [files, *extra, boundary]})

    async def run() -> None:
        request = RunRequest(
            session_id=session_id,
            run_id=str(uuid4()),
            message_id=message_id,
            message="영업1팀 국내출장비 부족분을 영업2팀에서 전용 신청해 줘",
            agent_id="expense-agent",
            subject="finance-01",
            tool_token=lambda: "tool-token",
        )
        with mock.patch.object(runtime, "create_deep_agent", patched):
            async with open_harness() as harness:
                try:
                    async for event in harness.run(request):
                        say("event", type=event.type, data=event.data)
                except HarnessError as error:
                    say("end", outcome="HarnessError", code=error.code)
                else:
                    say("end", outcome="ok")

    logging.disable(logging.CRITICAL)
    asyncio.run(run())


# ---------------------------------------------------------------- parent


def load_fakes() -> Any:
    spec = importlib.util.spec_from_file_location(
        "fakes", ROOT / "services/harness/tests/conftest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Runs:
    def __init__(self, env: dict[str, str]) -> None:
        self._env = env

    def start(self, session_id: str, message_id: str, mode: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [sys.executable, __file__, "child", session_id, message_id, mode],
            env=self._env,
            stdout=subprocess.PIPE,
            text=True,
        )

    async def finish(self, session_id: str, message_id: str, mode: str) -> list[dict[str, Any]]:
        process = self.start(session_id, message_id, mode)
        out, _ = await asyncio.to_thread(process.communicate, None, 120)
        return [json.loads(line) for line in out.splitlines() if line.startswith("{")]


def kinds(lines: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [line for line in lines if line["kind"] == kind]


def events(lines: list[dict[str, Any]]) -> list[str]:
    return [line["type"] for line in kinds(lines, "event")]


async def check(fakes: Any, model: Any, gateway: Any, runs: Runs, database_url: str) -> None:
    def decide(key: str, status: str) -> None:
        with psycopg.connect(database_url, autocommit=True) as db:
            db.execute("UPDATE spike.approvals SET status = %s WHERE key = %s", (status, key))

    def together(body: dict[str, Any]) -> Any:
        """조회 하나와 전용 하나를 한 응답에 부르고, 결과를 받으면 답한다."""
        done = sum(m["role"] == "tool" for m in fakes.since_question(body))
        return fakes.calls(READ, TRANSFER) if done == 0 else fakes.answers("전용을 신청했습니다.")

    model.reply = together

    # 1. 승인 전에는 실행되지 않는다. 기다리는 프로세스는 없다.
    session, message = str(uuid4()), str(uuid4())
    first = await runs.finish(session, message, "approval")
    [key] = [line["key"] for line in kinds(first, "approval")]
    print("[1] 승인 줄이 없을 때의 실행")
    print("    이벤트:", events(first))
    print("    끝:", kinds(first, "end")[0])
    print(f"    게이트웨이가 받은 호출: 조회 {gateway.count(READ)}, 전용 {gateway.count(TRANSFER)}")
    assert gateway.count(TRANSFER) == 0 and gateway.count(READ) == 1

    # 2. 승인 없이 입력 없이 재개하면 다시 멈춘다. 조회는 다시 나가지 않는다.
    again = await runs.finish(session, message, "approval")
    print("[2] 아직 pending일 때 입력 없이 재개(새 프로세스)")
    print("    이벤트:", events(again), "끝:", kinds(again, "end")[0])
    print(f"    게이트웨이가 받은 호출: 조회 {gateway.count(READ)}, 전용 {gateway.count(TRANSFER)}")
    assert gateway.count(TRANSFER) == 0 and gateway.count(READ) == 1
    print("    모델 호출 수(누적):", len(model.requests))

    # 3. 승인 줄을 approved로 바꾸고 입력 없이 재개한다. 실행 중에 프로세스를 죽인다.
    hang = asyncio.Event()

    async def held() -> str:
        await hang.wait()
        return "recorded"

    gateway.behavior[TRANSFER] = held
    decide(key, "approved")
    process = runs.start(session, message, "approval")
    while gateway.count(TRANSFER) == 0:
        await asyncio.sleep(0.05)
    process.send_signal(signal.SIGKILL)
    out, _ = await asyncio.to_thread(process.communicate)
    killed = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    print("[3] 승인 뒤 재개, 전용이 MCP 서버에서 도는 동안 kill -9")
    print("    이벤트:", events(killed))
    print(f"    게이트웨이가 받은 호출: 조회 {gateway.count(READ)}, 전용 {gateway.count(TRANSFER)}")
    hang.set()

    # 4. 다시 재개한다. 전용이 한 번 더 나간다. 키는 같고 call_id는 다르다.
    gateway.behavior.pop(TRANSFER)
    last = await runs.finish(session, message, "approval")
    print("[4] 죽은 뒤 입력 없이 재개")
    print("    이벤트:", events(last), "끝:", kinds(last, "end")[0])
    print(f"    게이트웨이가 받은 호출: 조회 {gateway.count(READ)}, 전용 {gateway.count(TRANSFER)}")
    call_ids = [h["x-tool-call-id"] for name, h in gateway.received if name == TRANSFER]
    print("    전용 두 번의 X-Tool-Call-Id가 같은가:", call_ids[0] == call_ids[1])
    for name in ("position_key", "tool_call_id", "ai_message_id", "task_id", "checkpoint_ns"):
        seen = [kinds(lines, "key")[0][name] for lines in (first, again, killed, last)]
        print(f"    {name}: 네 프로세스에서 같은가 {len(set(seen)) == 1} ({seen[0]})")
    assert gateway.count(TRANSFER) == 2 and gateway.count(READ) == 1

    # 5. 거절.
    gateway.received.clear()
    session, message = str(uuid4()), str(uuid4())
    waiting = await runs.finish(session, message, "approval")
    decide(kinds(waiting, "approval")[0]["key"], "rejected")
    rejected = await runs.finish(session, message, "approval")
    tool_message = [m for m in model.requests[-1]["messages"] if m["role"] == "tool"][-1]
    print("[5] 거절한 뒤 재개")
    print("    이벤트:", events(rejected), "끝:", kinds(rejected, "end")[0])
    print("    모델이 받은 전용의 결과:", tool_message["content"])
    print(f"    게이트웨이가 받은 호출: 전용 {gateway.count(TRANSFER)}")
    assert gateway.count(TRANSFER) == 0

    # 6. 같은 세션의 다음 질문. 가짜 모델은 tool_call id를 다시 쓴다(call_0, call_1).
    model.reply = together
    follow = str(uuid4())
    later = await runs.finish(session, follow, "approval")
    print("[6] 같은 세션에서 새 질문으로 전용을 또 신청")
    print("    키:", {k: v for k, v in kinds(later, "key")[0].items() if k != "kind"})
    print("    앞 질문의 키:", {k: v for k, v in kinds(waiting, "key")[0].items() if k != "kind"})
    print("    승인 줄의 상태:", kinds(later, "approval")[0]["status"])

    # 7. 호출 수 상한.
    def many(body: dict[str, Any]) -> Any:
        done = sum(m["role"] == "tool" for m in fakes.since_question(body))
        return fakes.calls(*[READ] * 5) if done == 0 else fakes.answers("끝")

    model.reply = many
    for mode in ("plain", "cap", "builtin-cap"):
        gateway.received.clear()
        lines = await runs.finish(str(uuid4()), str(uuid4()), mode)
        statuses = [
            e["data"]["status"] for e in kinds(lines, "event") if e["type"] == "tool.completed"
        ]
        print(f"[7] 응답 하나에 도구 호출 다섯, {mode}")
        print(
            f"    게이트웨이가 받은 호출: {gateway.count(READ)}, tool.completed: {statuses}, 끝: {kinds(lines, 'end')[0]}"
        )


async def main() -> None:
    logging.disable(logging.CRITICAL)
    fakes = load_fakes()
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS control_min_a WITH (FORCE)")
        admin.execute("CREATE DATABASE control_min_a")
    database_url = ADMIN_URL.rsplit("/", 1)[0] + "/control_min_a"
    with psycopg.connect(database_url, autocommit=True) as owner:
        owner.execute("CREATE SCHEMA checkpoint")
        owner.execute((ROOT / "contracts/db/app.sql").read_text(encoding="utf-8").encode())
        owner.execute("CREATE SCHEMA spike")
        owner.execute(
            "CREATE TABLE spike.approvals (key text PRIMARY KEY, tool text, arguments text, status text NOT NULL DEFAULT 'pending')"
        )
    work = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "services/harness/tests/agent-defs", work / "agent-defs")
    with (work / "agent-defs/expense-agent/agent.yaml").open("a", encoding="utf-8") as spec:
        spec.write(f"  - {TRANSFER}\n")
    model, gateway = fakes.FakeModel(), fakes.FakeGateway()
    config = uvicorn.Config(gateway.app(), host="127.0.0.1", port=0, log_config=None)
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    env = {
        "PATH": os.environ["PATH"],
        "DATABASE_URL": database_url,
        "MODEL_BASE_URL": model.url,
        "MODEL_NAME": "fake-model",
        "MODEL_API_KEY": "fake-key",
        "MCP_GATEWAY_URL": f"http://127.0.0.1:{port}/mcp",
        "AGENT_DEFS_DIR": str(work / "agent-defs"),
        "TOOL_CONTRACTS_DIR": str(ROOT / "contracts/tools"),
        "CONTEXT_PACKAGES_DIR": str(ROOT / "packages/context"),
        "LANGSMITH_TRACING": "false",
        "LANGSMITH_TRACING_V2": "false",
    }
    try:
        await check(fakes, model, gateway, Runs(env), database_url)
    finally:
        server.should_exit = True
        await serving


if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        child(sys.argv[2:])
    else:
        asyncio.run(main())
