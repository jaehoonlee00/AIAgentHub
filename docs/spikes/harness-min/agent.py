"""Deep Agents 에이전트 하나. 모델은 OpenAI 호환 엔드포인트, 상태는 PostgreSQL에 둔다.

환경 변수: MODEL_BASE_URL, MODEL_NAME, MODEL_API_KEY, DATABASE_URL, TOOL_LOG

    python agent.py start  스레드ID "질문"   새 메시지로 시작한다
    python agent.py resume 스레드ID          중단된 자리에서 이어 간다
    python agent.py approve 스레드ID         승인 대기 중인 도구 호출을 승인한다
"""

import json
import os
import sys

from deepagents import create_deep_agent  # ty: ignore[unresolved-import]
from langchain_openai import ChatOpenAI  # ty: ignore[unresolved-import]
from langgraph.checkpoint.postgres import PostgresSaver  # ty: ignore[unresolved-import]
from langgraph.types import Command  # ty: ignore[unresolved-import]


def lookup_budget(department: str) -> str:
    """부서의 남은 예산을 조회한다."""
    # 몇 번 실행됐는지 밖에서 세려고 실행할 때마다 한 줄을 남긴다.
    with open(os.environ["TOOL_LOG"], "a") as log:
        log.write(json.dumps({"tool": "lookup_budget", "pid": os.getpid()}) + "\n")
    return f"{department} 남은 예산: 1200만원"


def main() -> None:
    command, thread_id = sys.argv[1], sys.argv[2]
    model = ChatOpenAI(
        base_url=os.environ["MODEL_BASE_URL"],
        model=os.environ["MODEL_NAME"],
        api_key=os.environ["MODEL_API_KEY"],
        # 끄지 않으면 vLLM 같은 호환 서버에 없는 Responses API가 쓰일 수 있다.
        use_responses_api=False,
        max_retries=0,
    )
    approval = os.environ.get("REQUIRE_APPROVAL") == "1"
    with PostgresSaver.from_conn_string(os.environ["DATABASE_URL"]) as checkpointer:
        checkpointer.setup()
        agent = create_deep_agent(
            model=model,
            tools=[lookup_budget],
            system_prompt="예산 질문에는 lookup_budget으로 조회한 값만 답한다.",
            interrupt_on={"lookup_budget": True} if approval else None,
            checkpointer=checkpointer,
        )
        config = {"configurable": {"thread_id": thread_id}}
        if command == "start":
            payload = {"messages": [{"role": "user", "content": sys.argv[3]}]}
        elif command == "resume":
            payload = None
        else:
            payload = Command(resume={"decisions": [{"type": "approve"}]})
        # sync: 다음 단계로 가기 전에 체크포인트를 쓴다. 기본값(async)은 비정상 종료 때 잃을 수 있다.
        agent.invoke(payload, config, durability=os.environ.get("DURABILITY", "sync"))
        state = agent.get_state(config)
        print(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "messages": [m.type for m in state.values["messages"]],
                    "last": state.values["messages"][-1].text,
                    "next": list(state.next),
                    "interrupted": bool(state.interrupts),
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
