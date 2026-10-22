"""标签模型（文档「三、1」tags / dream_tags 表）。

预置标签库（is_preset=True，en-US）+ 用户自定义标签（category="custom"）；
dream_tags 为复合主键多对多关联，天然去重。
"""

import uuid

from sqlalchemy import Boolean, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    # 预置库分类：scenario / entity / setting；用户自定义固定 custom
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    is_preset: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DreamTag(Base):
    """梦境-标签多对多关联（复合主键，天然去重）。"""

    __tablename__ = "dream_tags"

    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )


class FragmentTag(Base):
    """片段-关键词多对多关联（复合主键，天然去重）。

    片段关键词复用 tags 实体（预置库 + 用户自定义），不新建独立关键词表。
    """

    __tablename__ = "fragment_tags"

    fragment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dream_fragments.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
