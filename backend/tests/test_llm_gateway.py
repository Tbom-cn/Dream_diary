"""LLM 网关测试：重试/降级/超时/成本记账/Schema 校验（文档「四、3」）。"""

import asyncio
import uuid
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.models import LlmCall
from app.services.llm.gateway import LlmGatewayError, call_llm
from app.services.llm.provider import LlmCompletion

MESSAGES = [{"role": "user", "content": "hello"}]


class FakeProvider:
    """按脚本逐项返回或抛错，并记录底层调用顺序（model 依次入列）。"""

    def __init__(self, responses: list[LlmCompletion | Exception]) -> None:
        self.responses = list(responses)
        self.calls: list[str] = []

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
        self.calls.append(model)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class SlowProvider:
    """永远慢于超时阈值的 Provider（用于 timeout 记账路径）。"""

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
        await asyncio.sleep(1)
        raise AssertionError("should have been cancelled by gateway timeout")  # pragma: no cover


async def _ledger_rows(session: Any) -> list[LlmCall]:
    return list((await session.scalars(select(LlmCall).order_by(LlmCall.attempt))).all())


async def test_gateway_ok_no_schema(session_factory: async_sessionmaker) -> None:
    """无 schema 成功路径：data={"text": ...}、单次尝试、单行 ok 账本 + 成本公式。"""
    provider = FakeProvider(
        [LlmCompletion(content="hi", prompt_tokens=100, completion_tokens=50)]
    )
    user_id, dream_id = uuid.uuid4(), uuid.uuid4()
    async with session_factory() as session:
        result = await call_llm(
            session,
            task="interpret",
            tier="small",
            messages=MESSAGES,
            prompt_version="v1",
            user_id=user_id,
            dream_id=dream_id,
            provider=provider,
        )
        assert result.data == {"text": "hi"}
        assert result.model_used == settings.llm_model_small
        assert result.prompt_version == "v1"
        assert result.fallback_used is False
        assert result.attempts == 1

        rows = await _ledger_rows(session)
        assert len(rows) == 1
        row = rows[0]
        assert row.task == "interpret"
        assert row.tier == "small"
        assert row.model == settings.llm_model_small
        assert row.status == "ok"
        assert row.attempt == 1
        assert row.prompt_tokens == 100
        assert row.completion_tokens == 50
        assert row.cost_usd == pytest.approx(100 / 1_000_000 * 0.10 + 50 / 1_000_000 * 0.40)
        assert row.fallback_used is False
        assert row.error is None
        assert row.user_id == user_id
        assert row.dream_id == dream_id


async def test_gateway_schema_failed_then_ok(session_factory: async_sessionmaker) -> None:
    """Schema 校验失败 → 计 schema_failed 并重试，第二次通过后返回实例。"""

    class _Summary(BaseModel):
        summary: str

    provider = FakeProvider(
        [
            LlmCompletion(content="not json", prompt_tokens=10, completion_tokens=10),
            LlmCompletion(content='{"summary": "ok"}', prompt_tokens=10, completion_tokens=10),
        ]
    )
    async with session_factory() as session:
        result = await call_llm(
            session,
            task="interpret",
            tier="small",
            messages=MESSAGES,
            prompt_version="v1",
            schema=_Summary,
            provider=provider,
        )
        assert result.data.summary == "ok"
        assert result.attempts == 2

        rows = await _ledger_rows(session)
        assert [r.status for r in rows] == ["schema_failed", "ok"]
        assert rows[0].error is not None


async def test_gateway_all_candidates_exhausted(session_factory: async_sessionmaker) -> None:
    """全候选耗尽（每候选 2 次）→ LlmGatewayError；账本 4 行、降级标记与调用序全量留痕。"""
    provider = FakeProvider([ValueError("boom")] * 4)
    async with session_factory() as session:
        with pytest.raises(LlmGatewayError, match="boom"):
            await call_llm(
                session,
                task="interpret",
                tier="small",
                messages=MESSAGES,
                prompt_version="v1",
                provider=provider,
            )
        rows = await _ledger_rows(session)
        assert len(rows) == 4
        assert all(r.status == "error" for r in rows)
        assert [r.fallback_used for r in rows] == [False, False, True, True]
        assert provider.calls == [
            settings.llm_model_small,
            settings.llm_model_small,
            settings.llm_model_small_fallback,
            settings.llm_model_small_fallback,
        ]


async def test_gateway_timeout_marks_and_exhausts(
    session_factory: async_sessionmaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """超时按 timeout 记账并走完候选链，最终抛 LlmGatewayError。"""
    monkeypatch.setattr(settings, "llm_timeout_seconds", 0.01)
    provider = SlowProvider()
    async with session_factory() as session:
        with pytest.raises(LlmGatewayError):
            await call_llm(
                session,
                task="interpret",
                tier="small",
                messages=MESSAGES,
                prompt_version="v1",
                provider=provider,
            )
        rows = await _ledger_rows(session)
        assert len(rows) == 4
        assert all(r.status == "timeout" for r in rows)


class RecordingProvider:
    """记录每次调用的 timeout_seconds 后立即成功（断言超时覆盖参数传递）。"""

    def __init__(self) -> None:
        self.timeouts: list[float] = []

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
        self.timeouts.append(timeout_seconds)
        return LlmCompletion(content="ok", prompt_tokens=1, completion_tokens=1)


async def test_gateway_timeout_override_passed_to_provider(
    session_factory: async_sessionmaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """timeout 覆盖参数透传给 provider；未传时回落 settings.llm_timeout_seconds。"""
    monkeypatch.setattr(settings, "llm_timeout_seconds", 33.0)
    provider = RecordingProvider()
    async with session_factory() as session:
        await call_llm(
            session,
            task="interpret",
            tier="small",
            messages=MESSAGES,
            prompt_version="v1",
            timeout=120.0,
            provider=provider,
        )
        assert provider.timeouts == [120.0]

        await call_llm(
            session,
            task="interpret",
            tier="small",
            messages=MESSAGES,
            prompt_version="v1",
            provider=provider,
        )
        assert provider.timeouts == [120.0, 33.0]


async def test_gateway_timeout_override_bounds_wait(
    session_factory: async_sessionmaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """覆盖超时对 asyncio.wait_for 生效：全局 60s 配置下按覆盖值掐断并记账。"""
    monkeypatch.setattr(settings, "llm_timeout_seconds", 60.0)
    provider = SlowProvider()
    async with session_factory() as session:
        with pytest.raises(LlmGatewayError):
            await call_llm(
                session,
                task="interpret",
                tier="small",
                messages=MESSAGES,
                prompt_version="v1",
                timeout=0.01,
                provider=provider,
            )
        rows = await _ledger_rows(session)
        assert len(rows) == 4
        assert all(r.status == "timeout" for r in rows)


async def test_gateway_medium_tier_candidates(session_factory: async_sessionmaker) -> None:
    """medium 分级取 medium 候选链。"""
    provider = FakeProvider([LlmCompletion(content="hi", prompt_tokens=1, completion_tokens=1)])
    async with session_factory() as session:
        result = await call_llm(
            session,
            task="interpret",
            tier="medium",
            messages=MESSAGES,
            prompt_version="v1",
            provider=provider,
        )
        assert result.model_used == settings.llm_model_medium
        assert result.fallback_used is False
        assert provider.calls == [settings.llm_model_medium]
