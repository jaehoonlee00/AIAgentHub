# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""지점 B. M1의 하네스 구성에 미들웨어 하나를 더해, 요청마다 고른 용어 조각이 모델에 가는지 본다.

    uv run --no-sync python docs/spikes/context-min/b_inject.py

PostgreSQL 18이 떠 있어야 한다(context-check.md의 "돌리는 법"). context_min_b 데이터베이스를 지우고 새로 만든다.
하네스는 고치지 않는다. runtime.create_deep_agent를 감싸 미들웨어 목록에 하나를 끼워 넣는다.
가짜 모델, 가짜 게이트웨이, 스팬 수신기는 하네스의 시험 도구(services/harness/tests/conftest.py)를 빌린다.
"""

import asyncio
import importlib.util
import json
import logging
import os
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from unittest import mock
from uuid import uuid4

import psycopg
import uvicorn
from aiagenthub_harness import HarnessError, RunRequest, open_harness, runtime
from compiler import HERE, load, ref, render, select
from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse
from langchain_core.messages import HumanMessage, SystemMessage

ROOT = HERE.parents[2]
ADMIN_URL = os.environ.get(
    "ADMIN_DATABASE_URL", "postgresql://postgres:local-only@127.0.0.1:55432/postgres"
)
INSTRUCTIONS = "너는 재무 담당자의 예산 문의에 답한다."
spec = importlib.util.spec_from_file_location("fakes", ROOT / "services/harness/tests/conftest.py")
assert spec is not None and spec.loader is not None
fakes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fakes)


class ContextMiddleware(AgentMiddleware):
    """모델을 부를 때마다 패키지를 다시 읽고, 마지막 질문에 맞는 용어만 지침 뒤에 붙인다."""

    def __init__(self, package: Path, picked: list[list[str]]) -> None:
        super().__init__()
        self._package = package
        self._picked = picked

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        package = load(self._package)
        question = [m for m in request.messages if isinstance(m, HumanMessage)][-1].text
        term_ids = select(package, question)
        self._picked.append([ref(package, term_id) for term_id in term_ids])
        if not term_ids:
            return await handler(request)
        base = request.system_message.text if request.system_message else ""
        prompt = SystemMessage(f"{base}\n\n{render(package, term_ids)}")
        return await handler(request.override(system_message=prompt))


def with_context(package: Path, picked: list[list[str]], outside_boundary: bool) -> Any:
    """runtime이 만든 [files, boundary] 목록에 ContextMiddleware를 끼운다."""
    create = runtime.create_deep_agent

    def patched(**options: Any) -> Any:
        files, boundary = options["middleware"]
        context = ContextMiddleware(package, picked)
        order = [files, context, boundary] if outside_boundary else [files, boundary, context]
        return create(**{**options, "middleware": order})

    return mock.patch.object(runtime, "create_deep_agent", patched)


def ask(message: str, after: RunRequest | None = None, resume: bool = False) -> RunRequest:
    run_id = str(uuid4())
    return RunRequest(
        session_id=after.session_id if after else str(uuid4()),
        run_id=run_id,
        message_id=after.message_id if after and resume else run_id,
        message=message,
        agent_id="expense-agent",
        subject="user-1",
        tool_token=lambda: "tool-token",
    )


async def check(model: Any, collector: Any, package: Path) -> None:
    picked: list[list[str]] = []
    terms = load(package)["terms"]

    def line(term_id: str) -> str:
        return f"**{terms[term_id]['name']}**: {terms[term_id]['definition']}"

    def system(body: dict[str, Any]) -> str:
        assert [m["role"] for m in body["messages"]].count("system") == 1
        return body["messages"][0]["content"]

    with with_context(package, picked, outside_boundary=True):
        async with open_harness() as harness:
            first = ask("영업1팀 국내출장비가 얼마나 남았어?")
            [event async for event in harness.run(first)]
            assert len(model.requests) == 4  # 도구 셋을 하나씩 부르고 답한다
            for body in model.requests:
                assert system(body).startswith(INSTRUCTIONS + "\n\n## 이 질문에 쓰는 용어")
                assert line("available_balance") in system(body) and line("committed") in system(
                    body
                )
                assert line("overspent") not in system(body)
                assert [t["function"]["name"] for t in body["tools"]] == fakes.TOOLS
            print(
                "[통과] 질문에 맞는 용어만 지침 뒤에 붙어 실행의 모델 호출 넷에 모두 갔다:",
                picked[0],
            )
            print("[통과] 모델에 보인 도구는 에이전트 정의의 셋 그대로다")
            chats = [s for s in collector.spans() if s.name.startswith("chat ")]
            sent = [s.json("gen_ai.input.messages")[0]["parts"][0]["content"] for s in chats]
            assert len(sent) == 4 and all(line("available_balance") in text for text in sent)
            print("[통과] 경계 미들웨어 앞에 두면 chat 스팬의 입력에도 조각이 남는다")

            model.requests.clear()
            model.reply = lambda body: fakes.answers("초과 집행액은 450,000원입니다.")
            second = ask("그럼 초과 집행액은?", after=first)
            [event async for event in harness.run(second)]
            [body] = model.requests
            assert line("overspent") in system(body) and line("available_balance") not in system(
                body
            )
            earlier = json.dumps(body["messages"][1:], ensure_ascii=False)
            assert "이 질문에 쓰는 용어" not in earlier and len(body["messages"]) > 8
            print(
                "[통과] 같은 세션의 다음 질문에는 다른 조각이 가고, 앞의 조각은 저장된 대화에 없다:",
                picked[-1],
            )

            # 다시 띄우지 않고 패키지와 지침을 고친다.
            before = picked[-1]
            text = package.read_text(encoding="utf-8")
            package.write_text(
                text.replace("약정은 넣지 않는다.", "약정도 넣는다."), encoding="utf-8"
            )
            model.requests.clear()
            [event async for event in harness.run(ask("초과 집행액을 다시 알려 줘", after=first))]
            assert "약정도 넣는다." in system(model.requests[0]) and picked[-1] != before
            print(
                "[통과] 패키지를 고치면 다시 띄우지 않아도 다음 실행에 반영되고 참조가 바뀐다:",
                picked[-1],
            )

            model.requests.clear()
            [event async for event in harness.run(ask("안녕"))]
            assert system(model.requests[0]) == INSTRUCTIONS and picked[-1] == []
            print("[통과] 맞는 용어가 없으면 지침만 간다")

            model.reply = lambda body: None  # 연결을 끊는다
            failed = ask("가용 잔액을 알려 줘")
            try:
                [event async for event in harness.run(failed)]
            except HarnessError as error:
                assert error.code == "model_unavailable"
            else:
                raise AssertionError("실패해야 할 실행이 끝났다")
            model.requests.clear()
            model.reply = lambda body: fakes.answers()
            [event async for event in harness.run(ask(failed.message, after=failed, resume=True))]
            assert line("available_balance") in system(model.requests[0])
            print("[통과] 실패한 실행을 재개해도 조각이 다시 붙는다")

    model.requests.clear()
    before = len(collector.spans())
    with with_context(package, picked, outside_boundary=False):
        async with open_harness() as harness:
            [event async for event in harness.run(ask("가용 잔액을 알려 줘"))]
    assert line("available_balance") in system(model.requests[0])
    [chat] = [s for s in collector.spans()[before:] if s.name.startswith("chat ")]
    assert chat.json("gen_ai.input.messages")[0]["parts"][0]["content"] == INSTRUCTIONS
    print("[통과] 경계 미들웨어 뒤에 두면 모델에는 가지만 chat 스팬의 입력에는 남지 않는다")


async def main() -> None:
    logging.disable(logging.CRITICAL)  # 가짜 서버와 재시도의 로그를 끈다
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS context_min_b WITH (FORCE)")
        admin.execute("CREATE DATABASE context_min_b")
    database_url = ADMIN_URL.rsplit("/", 1)[0] + "/context_min_b"
    with psycopg.connect(database_url, autocommit=True) as owner:
        owner.execute("CREATE SCHEMA checkpoint")

    work = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "packages/agent-defs", work / "agent-defs")
    agents_md = work / "agent-defs/expense-agent/AGENTS.md"
    agents_md.write_text(INSTRUCTIONS, encoding="utf-8")  # 용어를 지침에서 뺀 모습
    package = Path(shutil.copy(HERE / "context.yaml", work))

    model, collector, gateway = fakes.FakeModel(), fakes.SpanCollector(), fakes.FakeGateway()
    config = uvicorn.Config(gateway.app(), host="127.0.0.1", port=0, log_config=None)
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    os.environ.update(
        {
            "DATABASE_URL": database_url,
            "MODEL_BASE_URL": model.url,
            "MODEL_NAME": "fake-model",
            "MODEL_API_KEY": "fake-key",
            "MCP_GATEWAY_URL": f"http://127.0.0.1:{port}/mcp",
            "AGENT_DEFS_DIR": str(work / "agent-defs"),
            "TOOL_CONTRACTS_DIR": str(ROOT / "contracts/tools"),
            "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": collector.url,
            "LANGSMITH_TRACING": "false",
            "LANGSMITH_TRACING_V2": "false",
        }
    )
    try:
        await check(model, collector, package)
    finally:
        server.should_exit = True
        await serving


if __name__ == "__main__":
    asyncio.run(main())
