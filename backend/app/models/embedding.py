"""梦境嵌入向量存储（RAG 检索，文档「三、1」「四、3」）。

- MVP 以 JSON 数组存 float 列表（跨 SQLite/PostgreSQL 通用），相似度用 Python
  余弦计算；生产 PostgreSQL 可切换 pgvector（仅换存储与本模块查询实现）；
- dream_id 唯一：重复嵌入任务覆盖旧向量（幂等）。
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now
from app.models.community import JSON_VARIANT


class DreamEmbedding(Base):
    __tablename__ = "dream_embeddings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    # 嵌入模型名（如 text-embedding-3-small），不同模型向量不混算
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[list] = mapped_column(JSON_VARIANT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
