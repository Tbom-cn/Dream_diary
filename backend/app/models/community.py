"""社区模型（文档「三、1」community_likes/favorites/comments/reports，里程碑 7）。

- 共鸣/收藏：(dream_id, user_id) 唯一，toggle 幂等；
- 评论：AI 审核三态 normal/pending_review/hidden（文档「一、6」），ai_verdict 留痕；
- 举报：同举报人同目标唯一；status 状态机 open/dismissed/actioned，
  AI 复审结果写入 ai_verdict，全链路可回放（里程碑 7 验收标准）。
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class CommentStatus(str, enum.Enum):
    """评论状态机：normal（展示）→ pending_review（AI 审核命中待复审）→ hidden（下架）。"""

    normal = "normal"
    pending_review = "pending_review"
    hidden = "hidden"


class ReportTargetType(str, enum.Enum):
    """举报目标类型：梦境卡片或评论。"""

    dream = "dream"
    comment = "comment"


class ReportStatus(str, enum.Enum):
    """举报状态机：open（待处置）→ dismissed（复审未命中）→ actioned（复审命中已处置）。"""

    open = "open"
    dismissed = "dismissed"
    actioned = "actioned"


class CommunityLike(Base):
    __tablename__ = "community_likes"
    __table_args__ = (
        UniqueConstraint("dream_id", "user_id", name="uq_community_likes_dream_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class CommunityFavorite(Base):
    __tablename__ = "community_favorites"
    __table_args__ = (
        UniqueConstraint("dream_id", "user_id", name="uq_community_favorites_dream_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class CommunityComment(Base):
    __tablename__ = "community_comments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('normal', 'pending_review', 'hidden')", name="ck_community_comments_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[CommentStatus] = mapped_column(
        Enum(CommentStatus, native_enum=False, length=16, name="comment_status"),
        default=CommentStatus.normal,
        nullable=False,
    )
    # AI 审核留痕：双通道结果（敏感词通道 + 模型通道），供举报复审与全链路回放
    ai_verdict: Mapped[dict | None] = mapped_column(JSON_VARIANT, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )


class CommunityReport(Base):
    __tablename__ = "community_reports"
    __table_args__ = (
        UniqueConstraint("reporter_id", "target_type", "dream_id", name="uq_reports_dream_target"),
        UniqueConstraint(
            "reporter_id", "target_type", "comment_id", name="uq_reports_comment_target"
        ),
        CheckConstraint(
            "status IN ('open', 'dismissed', 'actioned')", name="ck_community_reports_status"
        ),
        CheckConstraint(
            "target_type IN ('dream', 'comment')", name="ck_community_reports_target_type"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    target_type: Mapped[ReportTargetType] = mapped_column(
        Enum(ReportTargetType, native_enum=False, length=16, name="report_target_type"),
        nullable=False,
    )
    # 二选一：举报梦境卡片或具体评论；评论举报同时冗余 dream_id 便于按卡片聚合
    dream_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=True
    )
    comment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("community_comments.id", ondelete="CASCADE"), index=True, nullable=True
    )
    reason_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ReportStatus] = mapped_column(
        Enum(ReportStatus, native_enum=False, length=16, name="report_status"),
        default=ReportStatus.open,
        nullable=False,
    )
    # AI 复审留痕：双通道命中结果 + 处置动作，验收标准「举报→处置全链路可回放」
    ai_verdict: Mapped[dict | None] = mapped_column(JSON_VARIANT, nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
