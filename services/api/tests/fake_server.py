"""가짜 하네스를 끼운 진입 API. 시험이 하위 프로세스로 띄운다.

하네스가 할 일은 메시지로 고른다. 받은 요청과 토큰은 작업 디렉터리의 requests.jsonl에 적는다.
"""

import asyncio
import json
import os
import sys
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from aiagenthub_api import app, config, logs, server
from aiagenthub_harness import HarnessError, HarnessEvent, RunRequest


class FakeHarness:
    def has_agent(self, agent_id: str) -> bool:
        if agent_id == "broken-agent":
            raise RuntimeError("SECRET-EXCEPTION")
        return agent_id in ("expense-agent", "expense-tester")

    async def run(self, request: RunRequest) -> AsyncIterator[HarnessEvent]:
        seen = {k: v for k, v in vars(request).items() if k != "tool_token"}
        with open("requests.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps({**seen, "token": request.tool_token()}) + "\n")
        yield HarnessEvent("run.started", {"trace_id": uuid4().hex})
        if request.message.startswith("again:"):  # 적은 초만큼 뒤에 도구 토큰을 한 번 더 받는다
            await asyncio.sleep(float(request.message.removeprefix("again:")))
            with open("requests.jsonl", "a", encoding="utf-8") as file:
                file.write(json.dumps({**seen, "token": request.tool_token()}) + "\n")

        action, _, argument = request.message.partition(":")
        if action == "fail":
            raise HarnessError(argument)
        if action == "crash":
            raise RuntimeError("SECRET-EXCEPTION")

        if action == "submit":
            # 접수하고 끝나는 도구의 결과. 번호를 쉼표로 나눠 받는다. 같은 번호가 둘일 수 있다.
            for request_id in argument.split(","):
                call = {"call_id": str(uuid4()), "tool": "request_budget_transfer"}
                yield HarnessEvent("tool.started", {**call, "arguments": {}})
                result = json.dumps({"request_id": request_id, "status": "pending"})
                yield HarnessEvent("tool.completed", {**call, "status": "ok", "result": result})
            # 번호가 있어도 실패한 호출의 결과는 접수가 아니다.
            failed = {"call_id": str(uuid4()), "tool": "request_budget_transfer"}
            yield HarnessEvent("tool.started", {**failed, "arguments": {}})
            result = json.dumps({"request_id": "TRQ-FAILED", "status": "pending"})
            yield HarnessEvent(
                "tool.completed",
                {**failed, "status": "error", "error_kind": "call_failed", "result": result},
            )

        if action == "deny":  # 경계가 거부한 호출. 까닭의 이름이 없으면 M3에서 저장된 꼴이다
            denied = {"call_id": str(uuid4()), "tool": "request_budget_transfer"}
            yield HarnessEvent("tool.started", {**denied, "arguments": {}})
            denied |= {"status": "error", "error_kind": "boundary_denied", "result": "거부됐다."}
            yield HarnessEvent(
                "tool.completed", denied | ({"denial": argument} if argument else {})
            )

        call = {"call_id": str(uuid4()), "tool": "get_budget_status"}
        yield HarnessEvent(
            "tool.started", {**call, "arguments": {"department": "영업1팀", "limit": float("nan")}}
        )
        while action == "hold" and not Path(f"release-{request.session_id}").exists():
            await asyncio.sleep(0.01)
        yield HarnessEvent("tool.completed", {**call, "status": "ok", "result": "a\0b\u2028c"})
        yield HarnessEvent("message.assistant", {"text": f"답: {request.message}"})


@asynccontextmanager
async def open_fake() -> AsyncGenerator[FakeHarness]:
    yield FakeHarness()


if __name__ == "__main__":
    app.KEEP_ALIVE_SECONDS = 1
    logs.setup()
    asyncio.run(server.serve(config.load(os.environ), open_fake, "127.0.0.1", int(sys.argv[1])))
