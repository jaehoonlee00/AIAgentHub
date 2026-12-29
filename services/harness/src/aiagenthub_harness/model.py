"""OpenAI 호환 엔드포인트(Chat Completions)를 부르는 모델."""

from typing import Any

import openai
from langchain.agents.middleware.types import ModelResponse
from langchain_core.language_models import LangSmithParams
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI

from aiagenthub_harness.settings import Settings

PROVIDER = "aiagenthub"


class CompatibleModel(ChatOpenAI):
    """제공자 이름만 바꾼 ChatOpenAI.

    deepagents는 제공자와 모델의 이름으로 프로필을 고른다. "openai"로 두면 MODEL_NAME에 따라
    내장 프로필이 지침을 덧붙이고 게이트웨이를 거치지 않는 도구를 더한다.
    """

    def _get_ls_params(self, stop: list[str] | None = None, **kwargs: Any) -> LangSmithParams:
        return {**super()._get_ls_params(stop=stop, **kwargs), "ls_provider": PROVIDER}


def build_model(settings: Settings) -> CompatibleModel:
    return CompatibleModel(
        base_url=settings.model_base_url,
        model=settings.model_name,
        api_key=settings.model_api_key,
        timeout=settings.model_timeout,
        max_retries=2,
        # 끄지 않으면 호환 서버에 없는 Responses API가 쓰일 수 있다.
        use_responses_api=False,
    )


def error_code(error: Exception) -> str:
    """모델 호출의 예외를 실행의 실패 코드로 바꾼다(contracts/harness/README.md의 표)."""
    if isinstance(error, openai.APIStatusError):
        if error.status_code in (401, 403):
            return "model_auth_failed"
        # 408은 서버가 알린 시간 초과다.
        if error.status_code in (408, 429) or error.status_code >= 500:
            return "model_unavailable"
    elif isinstance(error, openai.APIConnectionError):  # 시간 초과도 여기에 든다
        return "model_unavailable"
    return "model_error"


def is_usable(response: ModelResponse[Any]) -> bool:
    """도구 호출이나 답으로 읽을 수 있는 응답인지 본다."""
    message = response.result[-1] if response.result else None
    if not isinstance(message, AIMessage) or message.invalid_tool_calls:
        return False
    # 길이 제한에 잘린 글을 완성된 답으로 내보내지 않는다.
    if message.response_metadata.get("finish_reason") == "length":
        return False
    if message.tool_calls:
        return all(call["id"] for call in message.tool_calls)
    return bool(message.text.strip())
