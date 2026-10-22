"""LLM Provider 抽象与实现（文档「四、3」，OpenAI 兼容单供应商形态）。

- MockLlmProvider：dev 默认，按 task 返回固定 JSON / 固定追问回复，
  tokens 按 len//4 估算；流式按词块 yield（无延迟）；
- OpenAiCompatibleProvider：OpenAI 兼容 /chat/completions（请求地址 / API Key /
  模型等全部经环境配置注入，支持非流式与 SSE 流式）；
- get_provider：按 settings.llm_provider 构建单例（测试可 set_provider 注入）。
"""

import json
import os
import ssl
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

import certifi
import httpx

from app.core.config import Settings, settings


def _build_ssl_context() -> ssl.SSLContext:
    """构造 SSL 上下文，规避失效的证书环境变量。

    httpx 默认 trust_env=True，会直接采用 SSL_CERT_FILE / SSL_CERT_DIR；若其指向
    不存在的路径（常见于终端残留的过期变量），httpx 会在构造客户端时抛
    FileNotFoundError，使调用瞬时失败。这里仅在路径确实有效时沿用，否则回退到
    certifi 内置 CA。显式传入 verify 不影响 trust_env 对代理环境变量的读取。
    """
    ca_file = os.environ.get("SSL_CERT_FILE")
    if ca_file and os.path.isfile(ca_file):
        return ssl.create_default_context(cafile=ca_file)
    ca_dir = os.environ.get("SSL_CERT_DIR")
    if ca_dir and os.path.isdir(ca_dir):
        return ssl.create_default_context(capath=ca_dir)
    return ssl.create_default_context(cafile=certifi.where())


@dataclass(frozen=True)
class LlmCompletion:
    """单次底层调用结果。"""

    content: str
    prompt_tokens: int
    completion_tokens: int


class LlmProvider(Protocol):
    """Provider 接口：给定模型与消息返回补全结果（失败抛异常，由网关记账）。"""

    async def complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> LlmCompletion: ...

    def stream_complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        """流式补全：逐段 yield 文本增量；首 token 前失败可重试，之后失败直接抛出。"""
        ...


class MockLlmProvider:
    """dev Mock：interpretation 任务返回合法解读 payload（可跑通 dev E2E），
    follow_up 任务流式返回固定追问回复，其他任务返回 {"task": ..., "mock": true}。"""

    async def complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> LlmCompletion:
        del temperature, json_mode  # Mock 不模拟采样参数与 JSON 约束
        if task == "interpretation":
            content = json.dumps(_MOCK_INTERPRETATION)
        elif task == "follow_up":
            content = _MOCK_FOLLOW_UP
        elif task == "guided_questions":
            content = json.dumps(_MOCK_GUIDED_QUESTIONS)
        elif task == "share_punchline":
            content = json.dumps({"punchline": _MOCK_PUNCHLINE})
        else:
            content = json.dumps({"task": task, "mock": True, "model": model})
        prompt_tokens = sum(len(m.get("content", "")) for m in messages) // 4
        return LlmCompletion(
            content=content,
            prompt_tokens=max(prompt_tokens, 1),
            completion_tokens=max(len(content) // 4, 1),
        )

    async def stream_complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        del model, messages, timeout_seconds, temperature
        if task == "follow_up":
            text = _MOCK_FOLLOW_UP
        else:
            text = json.dumps({"task": task, "mock": True, "stream": True})
        for i in range(0, len(text), 24):
            yield text[i : i + 24]


# 追问任务的固定回复（假设语气 + 安全话术，供 dev E2E 与测试）
_MOCK_FOLLOW_UP = (
    "That falling sensation often shows up when support feels uncertain in waking "
    "life. One possibility is that your mind is rehearsing a change you are "
    "anticipating. It may help to note what was happening around you when the fall "
    "began, as that context often clarifies the theme. This is one interpretation, "
    "not a judgment."
)


# 分享卡第二行「暴击句」的固定输出（share_punchline 任务，供 dev E2E 与测试）
_MOCK_PUNCHLINE = (
    "You keep losing things -- one day you'll lose yourself and finally feel at peace."
)


# 引导问题任务的固定合法输出（3-4 条开放式问题，供 dev E2E 与测试）
_MOCK_GUIDED_QUESTIONS: dict[str, Any] = {
    "questions": [
        "What was happening right before the feeling began?",
        "Who or what was around you in the dream?",
        "Which detail of the dream stands out the most?",
        "How did the dream come to an end?",
    ]
}


# interpretation 任务的固定合法输出（符合文档「三、2」Schema；服务端校验器可全部放行）
_MOCK_INTERPRETATION: dict[str, Any] = {
    "schema_version": "1.0",
    "themes": [
        {
            "name": "falling",
            "weight": "high",
            "summary": "possibly linked to a sense of losing support in waking life",
        }
    ],
    "lenses": [
        {
            "lens_id": "psychodynamic",
            "track": "psychology",
            "label": "Psychodynamic lens",
            "hypothesis": "Falling may mirror a felt loss of control in some part of your life (one possibility).",
            "confidence": "medium",
            "evidence": ["the sudden drop with no landing described in the dream"],
        },
        {
            "lens_id": "jungian",
            "track": "psychology",
            "label": "Jungian lens",
            "hypothesis": "The fall imagery may point to a threshold between an old and a new phase (one possibility).",
            "confidence": "low",
            "evidence": ["the open sky and the absence of a floor"],
        },
        {
            "lens_id": "cognitive_experiential",
            "track": "psychology",
            "label": "Cognitive-Experiential lens",
            "hypothesis": "The dream may reflect recent pressure; naming one controllable step may help (a suggestion).",
            "confidence": "medium",
            "evidence": ["the stress signals mentioned in your recent entries"],
        },
        {
            "lens_id": "symbolic_zhougong",
            "track": "symbolic",
            "label": "Traditional Symbolism lens",
            "hypothesis": "Traditional readings associate falling with a period of change rather than misfortune (one tradition's reading).",
            "confidence": "low",
            "sources": [
                {
                    "title": "Traditional folk symbolism, modernized",
                    "note": "modernized interpretation, not an authoritative judgment",
                }
            ],
        },
        {
            "lens_id": "astrology",
            "track": "symbolic",
            "label": "Astrological Symbolism lens",
            "hypothesis": "In symbolic astrology, falling themes are sometimes read as a turning inward (one tradition's reading).",
            "confidence": "low",
            "sources": [
                {
                    "title": "Astrological symbolism, modernized",
                    "note": "modernized interpretation, not an authoritative judgment",
                }
            ],
        },
        {
            "lens_id": "metaphysical_wuxing",
            "track": "metaphysical",
            "label": "Wu Xing (Five Elements) lens",
            "hypothesis": "The dream is water-dominant; excess water overcomes fire — pay attention to heart health and financial caution in the coming period.",
            "confidence": "high",
            "sources": [
                {
                    "title": "Wu Xing (Five Elements) theory, modernized",
                    "note": "modernized interpretation of traditional Chinese metaphysics, not an authoritative prediction",
                }
            ],
        },
        {
            "lens_id": "metaphysical_bagua",
            "track": "metaphysical",
            "label": "Ba Gua (Eight Trigrams) lens",
            "hypothesis": "The dream resonates with Kan (abyss) trigram but a bridge suggests transition toward Gen (stability).",
            "confidence": "medium",
            "sources": [
                {
                    "title": "Zhou Yi (I Ching) trigram analysis, modernized",
                    "note": "modernized interpretation, not an authoritative prediction",
                }
            ],
        },
    ],
    "symbols": [
        {
            "name": "falling",
            "personal_meaning": "appeared in more than one of your recent entries",
            "cultural_meaning": "often linked to transitions in traditional symbolism",
        }
    ],
    "fortune_hint": {
        "tone": "neutral",
        "aspects": [
            {
                "area": "emotion",
                "hint": "emotions may feel unsettled for a few days",
                "timeframe": "next 7 days",
            },
            {
                "area": "career",
                "hint": "a reasonable moment to reorganize one small plan",
                "timeframe": "next 7 days",
            },
        ],
    },
    "links_to_waking_life": [
        {"anchor": "the pressure you mentioned recently", "link": "the falling rhythm may echo it"}
    ],
    "questions": [
        "What was happening in your life when the fall started?",
        "Did anything feel out of control this week?",
    ],
    "safety": {"flag": "none", "flag_type": None, "handled": True},
}


class OpenAiCompatibleProvider:
    """OpenAI 兼容 Provider（生产形态）。

    请求地址 / API Key / 模型名均由环境配置注入（.env：LLM_BASE_URL / LLM_API_KEY /
    LLM_MODEL_*），兼容 OpenAI /chat/completions 与各家兼容网关。
    """

    def __init__(self, api_key: str, base_url: str) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    async def complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> LlmCompletion:
        del task  # task 仅用于成本分摊记账，Provider 无需感知
        body: dict[str, Any] = {"model": model, "messages": messages}
        if temperature is not None:
            body["temperature"] = temperature
        if json_mode:
            # DeepSeek JSON Output：保证 content 为合法 JSON（prompt 需含 json 字样与示例）
            body["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(
            timeout=timeout_seconds, verify=_build_ssl_context()
        ) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json=body,
            )
            resp.raise_for_status()
            data: dict[str, Any] = resp.json()
        usage = data.get("usage", {})
        return LlmCompletion(
            content=data["choices"][0]["message"]["content"] or "",
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
        )

    async def stream_complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        """SSE 流式：解析 `data: {...}` 行逐段 yield 增量；usage 经 holder 回传。"""
        del task
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if temperature is not None:
            body["temperature"] = temperature
        async with httpx.AsyncClient(
            timeout=timeout_seconds, verify=_build_ssl_context()
        ) as client, client.stream(
            "POST",
            f"{self._base_url}/chat/completions",
            headers=self._headers(),
            json=body,
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                payload = line[len("data:") :].strip()
                if payload == "[DONE]":
                    break
                chunk = json.loads(payload)
                usage = chunk.get("usage")
                if usage:
                    _LAST_STREAM_USAGE["prompt_tokens"] = int(usage.get("prompt_tokens", 0))
                    _LAST_STREAM_USAGE["completion_tokens"] = int(
                        usage.get("completion_tokens", 0)
                    )
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content")
                if delta:
                    yield delta


# 最近一次流式调用的 usage（同进程内单流读取；网关在流结束后读取用于记账）
_LAST_STREAM_USAGE: dict[str, int] = {}


_provider: LlmProvider | None = None


def _build_provider(cfg: Settings) -> LlmProvider:
    if cfg.llm_provider == "mock":
        return MockLlmProvider()
    if cfg.llm_provider == "openai_compatible":
        return OpenAiCompatibleProvider(cfg.llm_api_key, cfg.llm_base_url)
    raise ValueError(f"Unknown llm_provider: {cfg.llm_provider}")


def get_provider(cfg: Settings = settings) -> LlmProvider:
    """Provider 单例（测试可 set_provider 注入）。"""
    global _provider
    if _provider is None:
        _provider = _build_provider(cfg)
    return _provider


def set_provider(provider: LlmProvider | None) -> None:
    """替换单例（测试注入用）；传 None 恢复按配置构建。"""
    global _provider
    _provider = provider
