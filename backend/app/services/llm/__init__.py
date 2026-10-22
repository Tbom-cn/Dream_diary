"""LLM 网关包（文档「四、3」）：统一入口 call_llm + Provider 抽象。"""

from app.services.llm.gateway import LlmCallResult, LlmGatewayError, call_llm
from app.services.llm.provider import (
    LlmCompletion,
    LlmProvider,
    MockLlmProvider,
    OpenAiCompatibleProvider,
    get_provider,
    set_provider,
)

__all__ = [
    "LlmCallResult",
    "LlmCompletion",
    "LlmGatewayError",
    "LlmProvider",
    "MockLlmProvider",
    "OpenAiCompatibleProvider",
    "call_llm",
    "get_provider",
    "set_provider",
]
