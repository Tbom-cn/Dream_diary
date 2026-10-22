"""分享卡片模型（文档「三、1」share_cards 表，里程碑 8）。

- token：secrets.token_urlsafe(24)（~192bit 熵 ≥ 128bit 要求），链接只含 token，
  禁止 dream_id 拼接（防止枚举他人梦境）；
- dream_id 唯一：一个梦境至多一张卡片，POST 分享幂等复用同一 token；
- 打开次数不以本表计数，权威口径为 event_logs.share_link_open（文档「三、1」）。
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.language import DEFAULT_LANGUAGE
from app.db.base import Base, utc_now

# 分享卡片默认主题（暖金），与前端 ThemeId 对齐
DEFAULT_SHARE_THEME = "warm"


class ShareCard(Base):
    __tablename__ = "share_cards"
    __table_args__ = (UniqueConstraint("dream_id", name="uq_share_cards_dream"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    # 生成时内容语言快照（与 dream_analyses.language 同源）：分享卡片文案
    # 按此列本地化，保证「生成时是什么语言，分享出去就是什么语言」。
    language: Mapped[str] = mapped_column(
        String(8), default=DEFAULT_LANGUAGE, nullable=False
    )
    # 生成时主题快照（warm | cool）：落地页按此列着色，保证
    # 「生成时是什么主题，分享出去就是什么主题」。
    theme: Mapped[str] = mapped_column(
        String(8), default=DEFAULT_SHARE_THEME, nullable=False
    )
    # 第二行「暴击句」：LLM 基于「标题 + 全部关键词」生成，按素材指纹缓存复用。
    # punchline 为空表示生成失败/无可素材（降级只渲染第一行）；此时
    # punchline_source_hash 保持 NULL，下次请求会重新尝试生成。
    punchline: Mapped[str | None] = mapped_column(String(120), nullable=True)
    punchline_source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 卡片图素材指纹：覆盖所有影响 PNG 的输入（语言 + 标题 + 全部关键词 +
    # 情绪 + 强度 + 落款日期 + 暴击句）。指纹不变即复用已渲染的 PNG、跳过 resvg
    # 转码；素材或暴击句变化（后台抽标签、标题掩码、编辑）才重渲染。
    # 为 NULL（旧卡片）时下次请求必重渲染一次补齐。
    render_source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 最近一次「实际渲染」时间：既记录重渲染的落库痕迹，
    # 也用作 image_url 的 ?v= 版本号（规避浏览器/CDN 缓存脏图）。
    rendered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
