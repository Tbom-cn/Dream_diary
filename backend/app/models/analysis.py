"""梦境解读模型（文档「三、1」dream_analyses / analysis_feedback，里程碑 6）。

- dream_analyses：多版本解读，is_current 标记当前展示版本（重新生成时切换）；
- status：pending（后台任务进行中）/ ready / failed，支撑异步解读 UX（文档「二」）；
- analysis_feedback：(analysis_id, user_id) 唯一，重复提交覆盖（upsert 语义），
  为帮助性指标（文档「九、1」）提供数据源。
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.language import DEFAULT_LANGUAGE
from app.db.base import Base, utc_now

ANALYSIS_STATUS_PENDING = "pending"
ANALYSIS_STATUS_READY = "ready"
ANALYSIS_STATUS_FAILED = "failed"


class DreamAnalysis(Base):
    __tablename__ = "dream_analyses"
    __table_args__ = (
        UniqueConstraint("dream_id", "version", name="uq_dream_analyses_dream_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # 当前展示版本；重新生成成功后旧版本置 False、新版本置 True
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(16), default=ANALYSIS_STATUS_PENDING, nullable=False, index=True
    )
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    # pending / failed 时为 NULL；ready 时为完整解读 payload（文档「三、2」）
    payload: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    model_used: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    # 逗号拼接的视角集合（默认集合 7 个 lens_id 约 105 字符）；留足余量避免
    # 后续新增视角时超出列宽（PostgreSQL varchar 会因超长直接报错，SQLite 不校验）。
    lens_set: Mapped[str] = mapped_column(String(128), nullable=False)
    # 生成时内容语言快照：异步任务只拿得到 analysis_id，必须凭此构造 prompt，
    # 不受用户之后切换语言影响（与 version / is_current 同属「这一版解读的属性」）
    language: Mapped[str] = mapped_column(
        String(8), default=DEFAULT_LANGUAGE, nullable=False
    )
    # 解读落库时的内容指纹（正文 + 片段 sha256）：与当前内容比对不一致 → 解读过时
    # （is_stale，见 routers/analysis.get_analysis）；可空，存量解读 NULL 视为不过时
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class AnalysisFeedback(Base):
    """解读满意度反馈；(analysis_id, user_id) 唯一，重复提交覆盖。"""

    __tablename__ = "analysis_feedback"
    __table_args__ = (
        UniqueConstraint("analysis_id", "user_id", name="uq_analysis_feedback_analysis_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dream_analyses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    helpful: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # "not_helpful" 时的原因码（如 irrelevant / wrong_tone / offensive），可空
    reason_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class AnalysisMessage(Base):
    """多轮追问消息（文档「三、1」「二」：解读页追问，SSE 流式）。

    - 消息隔离在具体解读版本下；解读/梦境删除随 CASCADE 清除；
    - assistant 消息 safety_flag 记录服务端安全处置（None / language）。
    """

    __tablename__ = "analysis_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dream_analyses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # "user" / "assistant"
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # 服务端安全处置标记：None=通过；"language"=语言校验替换
    safety_flag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
