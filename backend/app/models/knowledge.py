"""知识库条目模型（文档「三、1」knowledge_entries 表，里程碑 9 模块 6）。

RAG 内容库统一存储（文化象征库 + 心理学框架库）；MVP 由管理后台手动维护，
AI 生成流水线（文档「九、1」）后续接入；变更须触发黄金评测集回归（「九、6」）。

embedding 列 MVP 以 JSON 占位（无向量检索；生产 PostgreSQL 切 pgvector）。
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class KnowledgeSourceType(str, enum.Enum):
    """条目来源类型：文化象征 / 心理学框架（文档「三、1」）。"""

    cultural_symbol = "cultural_symbol"
    psych_framework = "psych_framework"


class KnowledgeStatus(str, enum.Enum):
    """条目状态流转：draft（草稿）→ active（检索可用）→ retired（退役）。"""

    draft = "draft"
    active = "active"
    retired = "retired"


class KnowledgeEntry(Base):
    __tablename__ = "knowledge_entries"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('cultural_symbol', 'psych_framework')",
            name="ck_knowledge_entries_source_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'active', 'retired')", name="ck_knowledge_entries_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_type: Mapped[KnowledgeSourceType] = mapped_column(
        String(32), nullable=False
    )
    # 关联视角（文档「四、10 视角注册表」的 lens_id，如 psychology / fortune）
    lens_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # MVP 固定 en-US（文档「三、1」）
    language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    version: Mapped[str] = mapped_column(String(16), default="v1", nullable=False)
    status: Mapped[KnowledgeStatus] = mapped_column(
        String(16), default=KnowledgeStatus.draft, index=True, nullable=False
    )
    # 黄金评测集回归得分（0–1）；最近一次回归后回填，MVP 仅全局结果（条目级评分后续接入）
    eval_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # 向量占位（生产 pgvector）；MVP 不做向量检索
    embedding: Mapped[dict | list | None] = mapped_column(JSON_VARIANT, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
