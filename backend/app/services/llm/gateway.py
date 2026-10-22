"""LLM 网关（文档「四、3 / 四、8」）：重试、降级、超时、成本记账、Schema 校验。

调用流程：候选链 [primary, fallback]（按分级取配置），每候选最多 2 次尝试
（初次 + 重试 1 次）；每次底层调用（无论成败）写一行 llm_calls 账本。

- schema 传入 pydantic 模型类 → model_validate_json 校验，失败按 schema_failed
  计费并重试（文档「三、2」校验规则 1）；未传 schema → 返回 {"text": 原文}；
- 超时（默认 settings.llm_timeout_seconds，可经 timeout 参数覆盖，解读任务用
  settings.llm_timeout_interpretation_seconds）按 timeout 记账；
- 全部候选耗尽 → LlmGatewayError（调用方降级：解读暂不可用，已保存梦境）；
- 用户级限流（多轮追问）：滑动窗口，超限抛 LlmRateLimitError（不计入候选链）。

流式（stream_llm）：首 token 前失败按候选链重试/降级；首个 token 已下发后
失败则直接抛 LlmGatewayError（无法回滚已推送内容）；流结束写一行记账，
usage 优先取 provider 回传的 _LAST_STREAM_USAGE，缺省按 len//4 估算。

prompt 构造约束（文档「四、3」）：用户输入只进 user/content，严禁拼入 system prompt。
"""

import asyncio
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.llm_call import LlmCall
from app.services.llm.provider import (
    _LAST_STREAM_USAGE,
    LlmProvider,
    get_provider,
)

# 每候选尝试次数：初次 + 重试 1 次（文档「四、3」：重试 1 次后降级）
_ATTEMPTS_PER_CANDIDATE = 2

# 用户级限流窗口（秒）与进程内状态（单进程内准确；多副本部署时可换 Redis）
_RATE_WINDOW_SECONDS = 60.0
_rate_lock = asyncio.Lock()
_rate_windows: dict[Any, deque[float]] = defaultdict(deque)


class LlmGatewayError(Exception):
    """候选链全部失败（超时/错误/Schema 失败耗尽），调用方按降级路径处理。"""


class LlmRateLimitError(LlmGatewayError):
    """用户级限流触发（多轮追问每分钟请求数超上限）。"""


@dataclass(frozen=True)
class LlmCallResult:
    """网关成功返回：data 为 schema 实例或 {"text": 原文}。"""

    data: Any
    model_used: str
    prompt_version: str
    fallback_used: bool
    attempts: int


def _candidates(tier: str) -> list[tuple[str, bool]]:
    """按分级取候选链 [(model, fallback_used)]。"""
    if tier == "small":
        return [(settings.llm_model_small, False), (settings.llm_model_small_fallback, True)]
    if tier == "medium":
        return [(settings.llm_model_medium, False), (settings.llm_model_medium_fallback, True)]
    if tier == "large":
        return [(settings.llm_model_large, False), (settings.llm_model_large_fallback, True)]
    raise ValueError(f"Unknown tier: {tier}")


def _cost_usd(tier: str, prompt_tokens: int, completion_tokens: int) -> float:
    """按档计价（单价来自 settings.llm_price_per_m；fallback 与主模型同档）。"""
    in_price, out_price = settings.llm_price_per_m[tier]
    return prompt_tokens / 1_000_000 * in_price + completion_tokens / 1_000_000 * out_price


async def _check_user_rate_limit(user_id: Any) -> None:
    """用户级滑动窗口限流：60 秒内请求数超上限抛 LlmRateLimitError（检查并记数）。"""
    limit = settings.llm_user_rate_limit_per_minute
    if limit <= 0 or user_id is None:
        return
    async with _rate_lock:
        now = time.monotonic()
        window = _rate_windows[user_id]
        while window and now - window[0] > _RATE_WINDOW_SECONDS:
            window.popleft()
        if len(window) >= limit:
            raise LlmRateLimitError(
                f"user rate limit exceeded: {limit} requests / {_RATE_WINDOW_SECONDS:.0f}s"
            )
        window.append(now)


async def ensure_user_rate_limit(user_id: Any) -> None:
    """限流预检（只检查不记数）：供 SSE 端点在返回 200 前给出 429 状态码。

    记数仍由 stream_llm/call_llm 内部的 _check_user_rate_limit 完成，避免双计。
    """
    limit = settings.llm_user_rate_limit_per_minute
    if limit <= 0 or user_id is None:
        return
    async with _rate_lock:
        now = time.monotonic()
        window = _rate_windows[user_id]
        while window and now - window[0] > _RATE_WINDOW_SECONDS:
            window.popleft()
        if len(window) >= limit:
            raise LlmRateLimitError(
                f"user rate limit exceeded: {limit} requests / {_RATE_WINDOW_SECONDS:.0f}s"
            )


async def call_llm(
    db: AsyncSession,
    *,
    task: str,
    tier: str,
    messages: list[dict[str, str]],
    prompt_version: str,
    schema: type[BaseModel] | None = None,
    user_id: Any = None,
    dream_id: Any = None,
    temperature: float | None = None,
    timeout: float | None = None,
    provider: LlmProvider | None = None,
) -> LlmCallResult:
    """统一 LLM 入口：限流/重试/降级/超时/记账/JSON Schema 校验。

    timeout：单次调用超时（秒）覆盖参数，None 时回落 settings.llm_timeout_seconds
    （解读等长生成任务传更大值，如 settings.llm_timeout_interpretation_seconds）。

    记账不 commit 也不主动 flush（沿用调用方事务，查询时 autoflush 可见）；
    立即 flush 会让 SQLite 写事务横跨后续 LLM 等待（可达数×timeout），请求端
    写入将排队超时报 database is locked。全部失败抛
    LlmGatewayError（账本行同样随调用方事务保留，失败原因全量留痕）。
    """
    await _check_user_rate_limit(user_id)
    active_provider = provider if provider is not None else get_provider()
    if timeout is None:
        timeout = settings.llm_timeout_seconds
    attempt = 0
    last_error: str | None = None

    for model, fallback_used in _candidates(tier):
        for _ in range(_ATTEMPTS_PER_CANDIDATE):
            attempt += 1
            status = "ok"
            error: str | None = None
            content = ""
            prompt_tokens = 0
            completion_tokens = 0
            data: Any = None
            started = time.monotonic()
            try:
                completion = await asyncio.wait_for(
                    active_provider.complete(
                        task=task,
                        model=model,
                        messages=messages,
                        timeout_seconds=timeout,
                        temperature=temperature,
                        json_mode=schema is not None,
                    ),
                    timeout=timeout,
                )
                content = completion.content
                prompt_tokens = completion.prompt_tokens
                completion_tokens = completion.completion_tokens
                if schema is not None:
                    data = schema.model_validate_json(content)
                else:
                    data = {"text": content}
            except TimeoutError:
                status, error = "timeout", f"timeout after {timeout}s"
            except ValidationError as exc:
                status, error = "schema_failed", str(exc)[:255]
            except Exception as exc:
                status, error = "error", str(exc)[:255]
            latency_ms = int((time.monotonic() - started) * 1000)

            db.add(
                LlmCall(
                    task=task,
                    tier=tier,
                    model=model,
                    prompt_version=prompt_version,
                    status=status,
                    attempt=attempt,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cost_usd=_cost_usd(tier, prompt_tokens, completion_tokens),
                    latency_ms=latency_ms,
                    fallback_used=fallback_used,
                    error=error,
                    user_id=user_id,
                    dream_id=dream_id,
                )
            )
            # 不立即 flush：写事务若在此打开，会一直持有到调用方 commit，
            # 横跨下一次 LLM 等待，SQLite 下饿死并发写入（见 call_llm docstring）

            if status == "ok":
                return LlmCallResult(
                    data=data,
                    model_used=model,
                    prompt_version=prompt_version,
                    fallback_used=fallback_used,
                    attempts=attempt,
                )
            last_error = error

    raise LlmGatewayError(
        f"llm call failed after {attempt} attempts (task={task}, tier={tier}): {last_error}"
    )


async def stream_llm(
    db: AsyncSession,
    *,
    task: str,
    tier: str,
    messages: list[dict[str, str]],
    prompt_version: str,
    user_id: Any = None,
    dream_id: Any = None,
    temperature: float | None = None,
    timeout: float | None = None,
    provider: LlmProvider | None = None,
):
    """流式统一入口：候选链重试 + 结束记账。

    产出 str 文本增量；首 token 前失败按候选链重试/降级（与 call_llm 同策略），
    首个 token 已产出后失败直接抛 LlmGatewayError（已推送内容不可回滚）。
    timeout：单次调用超时（秒）覆盖参数，None 时回落 settings.llm_timeout_seconds。
    记账：成功/失败各写一行 llm_calls，usage 优先取 _LAST_STREAM_USAGE，
    缺省按字符数 // 4 估算（completion）与 messages 总长 // 4 估算（prompt）。
    """
    await _check_user_rate_limit(user_id)
    active_provider = provider if provider is not None else get_provider()
    if timeout is None:
        timeout = settings.llm_timeout_seconds
    attempt = 0
    last_error: str | None = None
    prompt_tokens_est = max(sum(len(m.get("content", "")) for m in messages) // 4, 1)

    for model, fallback_used in _candidates(tier):
        for _ in range(_ATTEMPTS_PER_CANDIDATE):
            attempt += 1
            started = time.monotonic()
            produced = False
            collected: list[str] = []
            try:
                stream = active_provider.stream_complete(
                    task=task,
                    model=model,
                    messages=messages,
                    timeout_seconds=timeout,
                    temperature=temperature,
                )
                async for delta in stream:
                    produced = True
                    collected.append(delta)
                    yield delta
            except Exception as exc:
                if produced:
                    # 首 token 已下发：不再重试，直接向调用方抛错
                    _record_stream_call(
                        db,
                        task=task,
                        tier=tier,
                        model=model,
                        prompt_version=prompt_version,
                        status="error",
                        attempt=attempt,
                        fallback_used=fallback_used,
                        error=str(exc)[:255],
                        user_id=user_id,
                        dream_id=dream_id,
                        prompt_tokens=prompt_tokens_est,
                        completion_tokens=sum(len(c) for c in collected) // 4,
                        latency_ms=int((time.monotonic() - started) * 1000),
                    )
                    raise LlmGatewayError(
                        f"llm stream failed after first token (task={task}): {exc}"
                    ) from exc
                # 首 token 前失败：记账后按候选链重试/降级
                _record_stream_call(
                    db,
                    task=task,
                    tier=tier,
                    model=model,
                    prompt_version=prompt_version,
                    status="error",
                    attempt=attempt,
                    fallback_used=fallback_used,
                    error=str(exc)[:255],
                    user_id=user_id,
                    dream_id=dream_id,
                    prompt_tokens=prompt_tokens_est,
                    completion_tokens=0,
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
                last_error = str(exc)[:255]
            latency_ms = int((time.monotonic() - started) * 1000)

            if produced:
                _record_stream_call(
                    db,
                    task=task,
                    tier=tier,
                    model=model,
                    prompt_version=prompt_version,
                    status="ok",
                    attempt=attempt,
                    fallback_used=fallback_used,
                    error=None,
                    user_id=user_id,
                    dream_id=dream_id,
                    prompt_tokens=prompt_tokens_est,
                    completion_tokens=sum(len(c) for c in collected) // 4,
                    latency_ms=latency_ms,
                )
                return

    raise LlmGatewayError(
        f"llm stream failed after {attempt} attempts (task={task}, tier={tier}): {last_error}"
    )


def _record_stream_call(
    db: AsyncSession,
    *,
    task: str,
    tier: str,
    model: str,
    prompt_version: str,
    status: str,
    attempt: int,
    fallback_used: bool,
    error: str | None,
    user_id: Any,
    dream_id: Any,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
) -> None:
    """流式调用记账：usage 优先取 provider 回传值，缺省用估算值。"""
    final_prompt = int(_LAST_STREAM_USAGE.get("prompt_tokens", 0)) or prompt_tokens
    final_completion = int(_LAST_STREAM_USAGE.get("completion_tokens", 0)) or completion_tokens
    _LAST_STREAM_USAGE.clear()
    db.add(
        LlmCall(
            task=task,
            tier=tier,
            model=model,
            prompt_version=prompt_version,
            status=status,
            attempt=attempt,
            prompt_tokens=final_prompt,
            completion_tokens=final_completion,
            cost_usd=_cost_usd(tier, final_prompt, final_completion),
            latency_ms=latency_ms,
            fallback_used=fallback_used,
            error=error,
            user_id=user_id,
            dream_id=dream_id,
        )
    )
