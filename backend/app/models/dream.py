"""梦境记录模型（文档「三、1」dreams 表）。

- content 明文落库，不做应用层加密（v3.2 修订 3：与 RAG 检索、标签抽取、PII 检测冲突）；
- 时间统一 naive UTC（文档「三、1」通用约束）；
- 软删除 deleted_at：删除请求 30 天内可恢复，查询一律过滤（文档「三、1」通用约束）。
"""

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.tag import Tag


class Emotion(str, enum.Enum):
    """主情绪枚举（文档「六、2」3 步记录：情绪 + 强度 1–5，热力图一等字段）。"""

    happy = "happy"
    calm = "calm"
    confused = "confused"
    anxious = "anxious"
    sad = "sad"
    angry = "angry"
    fearful = "fearful"
    surreal = "surreal"
    excited = "excited"
    grateful = "grateful"
    loved = "loved"
    proud = "proud"
    lonely = "lonely"
    helpless = "helpless"
    guilty = "guilty"
    disgusted = "disgusted"
    ashamed = "ashamed"
    jealous = "jealous"
    surprised = "surprised"
    numb = "numb"
    awe = "awe"
    curious = "curious"
    detached = "detached"
    determined = "determined"


class RecordSource(str, enum.Enum):
    """记录来源：手动 / 语音转文字（对应 record_start.entry 与 source）。"""

    manual = "manual"
    voice = "voice"


class DreamVisibility(str, enum.Enum):
    """可见性：默认匿名公开到社区（consents.community_public），可随时切回私有。"""

    private = "private"
    community = "community"


class ModerationStatus(str, enum.Enum):
    """社区处置状态（里程碑 7）：举报触发 AI 复审命中或独立举报数达阈值后置 hidden 下架。"""

    visible = "visible"
    hidden = "hidden"


class Dream(Base):
    __tablename__ = "dreams"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # 明文正文，不做应用层加密（v3.2 修订 3）
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # 社区展示用脱敏摘要；里程碑 4 为朴素截断占位，里程碑 5 接入 PII 检测 + 小模型摘要
    summary_blurred: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    emotion_primary: Mapped[Emotion] = mapped_column(
        Enum(Emotion, native_enum=False, length=16, name="dream_emotion"), nullable=False
    )
    emotion_intensity: Mapped[int] = mapped_column(nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, index=True, nullable=False)
    source: Mapped[RecordSource] = mapped_column(
        Enum(RecordSource, native_enum=False, length=16, name="record_source"),
        default=RecordSource.manual,
        nullable=False,
    )
    visibility: Mapped[DreamVisibility] = mapped_column(
        Enum(DreamVisibility, native_enum=False, length=16, name="dream_visibility"),
        default=DreamVisibility.community,
        nullable=False,
    )
    # 高风险标记：里程碑 5/6 安全链路（L0–L2）写入；高风险梦境永不进入社区
    is_high_risk: Mapped[bool] = mapped_column(default=False, nullable=False)
    # 里程碑 7：举报处置状态，hidden 表示因举报被下架，社区侧一律过滤
    moderation_status: Mapped[ModerationStatus] = mapped_column(
        Enum(ModerationStatus, native_enum=False, length=16, name="dream_moderation_status"),
        default=ModerationStatus.visible,
        nullable=False,
    )
    # 软删除：删除请求 30 天内可恢复，超过后物理清除
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )

    # 多对多标签（selectin 预加载，适配 asyncio；按名称稳定排序）
    tags: Mapped[list["Tag"]] = relationship(
        secondary="dream_tags", lazy="selectin", order_by="Tag.name"
    )

    # 碎片化片段（selectin 预加载；按记录顺序排序）：醒来只记得零散片段时的结构化记录单位
    fragments: Mapped[list["DreamFragment"]] = relationship(
        lazy="selectin", order_by="DreamFragment.position", cascade="all, delete-orphan"
    )


class DreamFragment(Base):
    """梦境片段（dream_fragments 表）：短文本 + 关键词（关键词经 fragment_tags 关联 Tag）。

    片段是梦境下的子记录，随梦境内嵌读写；不单独软删除（随梦境软删除/恢复）。
    """

    __tablename__ = "dream_fragments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # 记录顺序（列表内位置，0 起）
    position: Mapped[int] = mapped_column(default=0, nullable=False)

    # 片段关键词（多对多 Tag；selectin 预加载，按名称稳定排序）
    keywords: Mapped[list["Tag"]] = relationship(
        secondary="fragment_tags", lazy="selectin", order_by="Tag.name"
    )
