"""LLM 调用账本模型（文档「四、3 / 四、8」成本记账与可观测）。

网关每次底层调用（无论成败）写一行：重试/降级/超时/Schema 失败/成本全量留痕，
供成本月度聚合与预算告警使用。
user_id / dream_id 为无外键的 Uuid（账本不随业务数据删除而失联）。
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class LlmCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # 业务任务标识（如 dream_record_analysis / interpretation），用于成本分摊
    task: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    # 模型分级：small / medium / large（文档「四、3」）
    tier: Mapped[str] = mapped_column(String(16), nullable=False)
    # 实际使用的模型名（候选链降级后为 fallback 模型）
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    # ok / schema_failed / timeout / error
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # 本次底层调用是候选链内的第几次尝试（1 起）
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 该次调用是否来自降级候选（fallback 模型）
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 失败原因摘要（超时/连接错误/Schema 失败详情），成功为 NULL
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 无外键：账本独立于业务生命周期
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True, nullable=True)
    dream_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
