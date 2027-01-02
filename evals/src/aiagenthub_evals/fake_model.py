"""가짜 모델 서버(Chat Completions).

정해 둔 각본대로 도구를 부르고 답한다. 다음 응답은 받은 대화의 단계만 보고 고른다. 서버에
진행 상태가 없으므로 재개하거나 여러 세션이 섞여도 맞게 돈다. 도구 결과의 글은 보지 않는다.

실행: python -m aiagenthub_evals.fake_model --host 0.0.0.0
"""

import asyncio
import json
from typing import Any

import httpx
from jsonschema import Draft202012Validator
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from aiagenthub_evals.secret import Secret
from aiagenthub_evals.serving import main

PORT = 9201

SALES_1 = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
SALES_2 = {**SALES_1, "department": "영업2팀"}


def call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"tool": tool, "arguments": arguments}


# 각본. turns는 질문의 순서다. 질문이 더 많으면 마지막 것을 되풀이한다.
# steps의 한 단계는 모델 응답 하나이고, 그 안의 도구를 한꺼번에 부른다.
# 단계가 끝나면 answer로 답한다. answer_after가 있으면 그 초만큼 기다렸다 답한다.
# error_status가 있으면 모든 요청에 그 상태로 답한다. 받은 키를 오류 글에 되돌려준다.
DEFAULT_SCRIPT: dict[str, Any] = {
    "turns": [
        {
            "steps": [
                [call("get_budget_status", SALES_1)],
                [call("list_expenses", SALES_1)],
                [call("check_expense_policy", SALES_1)],
            ],
            "answer": "집행 6,450,000원, 가용 잔액 -750,000원입니다. 가장 큰 지출은 TR-103 "
            "2,700,000원이고, TR-102의 숙박비가 규정을 150,000원 넘었습니다.",
        },
        {
            "steps": [[call("get_budget_status", SALES_2)]],
            "answer": "영업2팀의 가용 잔액은 3,900,000원입니다.",
        },
    ]
}
SCRIPT_SCHEMA = Draft202012Validator(
    {
        "type": "object",
        "required": ["turns"],
        "additionalProperties": False,
        "properties": {
            "error_status": {"type": "integer", "minimum": 400, "maximum": 599},
            "turns": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["steps", "answer"],
                    "additionalProperties": False,
                    "properties": {
                        "answer": {"type": "string", "minLength": 1},
                        # 하네스는 모델을 120초까지 기다린다.
                        "answer_after": {"type": "number", "minimum": 0, "maximum": 100},
                        "steps": {
                            "type": "array",
                            "items": {
                                "type": "array",
                                "minItems": 1,
                                "items": {
                                    "type": "object",
                                    "required": ["tool", "arguments"],
                                    "additionalProperties": False,
                                    "properties": {
                                        "tool": {"type": "string", "minLength": 1},
                                        "arguments": {"type": "object"},
                                    },
                                },
                            },
                        },
                    },
                },
            },
        },
    }
)


class InvalidRequest(Exception):
    """진짜 엔드포인트라면 400으로 거부할 요청."""


def next_message(script: dict[str, Any], body: Any) -> dict[str, Any]:
    """대화를 보고 각본의 다음 응답을 고른다."""
    messages = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(messages, list) or not all(isinstance(item, dict) for item in messages):
        raise InvalidRequest("messages가 메시지의 목록이 아니다")
    if not isinstance(body.get("model"), str):
        raise InvalidRequest("model이 없다")
    if body.get("stream"):
        raise InvalidRequest("이 가짜 서버는 stream을 지원하지 않는다")
    questions = [index for index, item in enumerate(messages) if item.get("role") == "user"]
    if not questions:
        raise InvalidRequest("사용자 메시지가 없다")
    check_tool_results(messages)

    turn = len(questions) - 1
    scripted = turn_of(script, messages)
    since = messages[questions[-1] + 1 :]
    step = sum(bool(item.get("tool_calls")) for item in since)
    if step >= len(scripted["steps"]):
        return {"role": "assistant", "content": scripted["answer"]}
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_{turn}_{step}_{index}",
                "type": "function",
                "function": {
                    "name": item["tool"],
                    "arguments": json.dumps(item["arguments"], ensure_ascii=False),
                },
            }
            for index, item in enumerate(scripted["steps"][step])
        ],
    }


def turn_of(script: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    """마지막 질문에 답하는 각본의 차례."""
    asked = sum(item.get("role") == "user" for item in messages)
    return script["turns"][min(asked, len(script["turns"])) - 1]


def check_tool_results(messages: list[dict[str, Any]]) -> None:
    """도구 호출마다 결과가 바로 뒤에 있어야 한다. 재개가 결과를 잃어버리면 여기서 드러난다."""
    waiting: list[str] = []
    for item in messages:
        if item.get("role") == "tool":
            if item.get("tool_call_id") not in waiting:
                raise InvalidRequest("부르지 않은 도구의 결과가 있다")
            waiting.remove(item["tool_call_id"])
            continue
        if waiting:
            raise InvalidRequest("결과가 없는 도구 호출이 있다")
        waiting = [made.get("id") for made in item.get("tool_calls") or []]
    if waiting:
        raise InvalidRequest("결과가 없는 도구 호출이 있다")


def create_app() -> Starlette:
    script = DEFAULT_SCRIPT
    requests: list[dict[str, Any]] = []

    async def model(request: Request) -> Response:
        """/_test/ 밖의 모든 요청. 다른 경로로 온 것도 적어 두어야 잘못 부른 것이 드러난다."""
        raw = await request.body()
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw.decode("utf-8", "replace")
        authorization = request.headers.get("authorization")
        status, content = respond(request, body, authorization)
        requests.append(
            {
                "method": request.method,
                "path": request.url.path,
                "query": request.url.query,
                "headers": dict(request.headers),
                "authorization": authorization,
                "body": body,
                "status": status,
            }
        )
        answered = status == 200 and "tool_calls" not in content["choices"][0]["message"]
        if answered and isinstance(body, dict):
            await asyncio.sleep(turn_of(script, body["messages"]).get("answer_after", 0))
        # openai 클라이언트의 재시도가 시험을 늦추지 않게 한다.
        return JSONResponse(content, status, headers={"retry-after-ms": "1"})

    def respond(request: Request, body: Any, authorization: str | None) -> tuple[int, Any]:
        if (request.method, request.url.path) != ("POST", "/v1/chat/completions"):
            return 404, error("그런 경로가 없다")
        if status := script.get("error_status"):
            key = (authorization or "").removeprefix("Bearer ")
            return status, error(f"Incorrect API key provided: {key}")
        try:
            message = next_message(script, body)
        except InvalidRequest as problem:
            return 400, error(str(problem))
        choice = {
            "index": 0,
            "message": message,
            "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
        }
        return 200, {
            "id": f"chatcmpl-{len(requests)}",
            "object": "chat.completion",
            "created": 0,
            "model": body["model"],
            "choices": [choice],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

    async def read_requests(_: Request) -> Response:
        return JSONResponse(requests)

    async def write_script(request: Request) -> Response:
        nonlocal script
        try:
            new = await request.json()
        except ValueError:
            return JSONResponse(error("JSON이 아니다"), 400)
        problems = [f"{item.json_path}: {item.message}" for item in SCRIPT_SCHEMA.iter_errors(new)]
        if problems:
            return JSONResponse(error("; ".join(problems)), 400)
        script = new
        return Response(status_code=204)

    async def reset(_: Request) -> Response:
        nonlocal script
        script = DEFAULT_SCRIPT
        requests.clear()
        return Response(status_code=204)

    methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
    return Starlette(
        routes=[
            Route("/_test/requests", read_requests, methods=["GET"]),
            Route("/_test/script", write_script, methods=["PUT"]),
            Route("/_test/reset", reset, methods=["POST"]),
            Route("/{path:path}", model, methods=methods),
        ]
    )


def error(message: str) -> dict[str, Any]:
    return {"error": {"message": message, "type": "fake_model_error", "param": None, "code": None}}


class FakeModel:
    """시험이 가짜 모델 서버를 다루는 쪽."""

    def __init__(self, url: str) -> None:
        self.base_url = f"{url}/v1"  # MODEL_BASE_URL에 넣는 모양
        self._http = httpx.Client(base_url=url, trust_env=False, timeout=10)

    def requests(self) -> list[dict[str, Any]]:
        """받은 요청. method, path, query, headers, authorization, body, status(돌려준 상태).

        authorization에는 모델 키가 들어 있어 Secret으로 준다. headers에서는 뺐다. 견줄 때는
        bearer(키)와 견준다.
        """
        received = self._http.get("/_test/requests").raise_for_status().json()
        for request in received:
            request["headers"].pop("authorization", None)
            if request["authorization"] is not None:
                request["authorization"] = Secret(request["authorization"])
        return received

    def script(
        self,
        steps: list[list[dict[str, Any]]] | None = None,
        answer: str = "확인했습니다.",
        *,
        error_status: int | None = None,
    ) -> None:
        """질문마다 같은 단계를 도는 각본으로 바꾼다."""
        new: dict[str, Any] = {"turns": [{"steps": steps or [], "answer": answer}]}
        if error_status is not None:
            new["error_status"] = error_status
        self.write_script(new)

    def write_script(self, script: dict[str, Any]) -> None:
        response = self._http.put("/_test/script", json=script)
        if response.status_code == 400:
            raise ValueError(response.json()["error"]["message"])
        response.raise_for_status()

    def reset(self) -> None:
        """받은 요청을 지우고 기본 각본으로 되돌린다."""
        self._http.post("/_test/reset").raise_for_status()


if __name__ == "__main__":
    main(create_app(), "aiagenthub_evals.fake_model", PORT)
