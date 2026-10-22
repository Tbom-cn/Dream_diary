"""社区 Pydantic 模型（请求/响应契约，API 错误信息英文）。"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.dream import Emotion

# 举报原因码 allowlist（前端选项与服务端校验共用）
REPORT_REASON_CODES: tuple[str, ...] = (
    "spam",
    "abuse",
    "sexual_content",
    "violence",
    "privacy",
    "other",
)

FeedTab = Literal["latest", "most_liked", "favorites"]


class CommunityCardOut(BaseModel):
    """社区卡片：只展示脱敏摘要与互动计数，不含原文、解读全文与账号信息（文档「三、3」）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID  # dream id
    title: str | None
    summary_blurred: str
    emotion_primary: Emotion
    emotion_intensity: int
    tags: list[str] = []
    author_alias: str
    created_at: datetime
    like_count: int
    favorite_count: int
    comment_count: int
    liked_by_me: bool
    favorited_by_me: bool
    # 「有 N 人做过类似的梦」：全站同情绪公开梦境的独立作者数（去掉卡片作者本人）
    resonance_count: int


class CommunityFeedOut(BaseModel):
    """社区信息流分页响应。"""

    items: list[CommunityCardOut]
    total: int
    page: int
    page_size: int


class CommentOut(BaseModel):
    """社区评论（仅 normal 状态对外展示）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    content: str
    author_alias: str
    created_at: datetime


class CommentCreateIn(BaseModel):
    """发表评论请求。"""

    content: str = Field(min_length=1, max_length=1000)


class CommentCreateOut(CommentOut):
    """评论创建响应：附审核状态（pending_review 表示命中待复审，不公开展示）。"""

    status: str


class CommunityCardDetailOut(CommunityCardOut):
    """卡片详情：卡片字段 + 完整脱敏正文 + 评论列表（仅 normal）。"""

    # 完整脱敏正文（PII 掩码、不截断，正文为空时回退片段拼接）：详情页完整展示梦境原文；
    # 信息流列表仍只带 summary_blurred 摘要（保持卡片轻量与既有契约）
    content_blurred: str = ""
    comments: list[CommentOut] = []


class ReportIn(BaseModel):
    """举报请求：目标为梦境卡片或评论，二选一。"""

    target_type: Literal["dream", "comment"]
    dream_id: uuid.UUID | None = None
    comment_id: uuid.UUID | None = None
    reason_code: str
    reason_detail: str | None = Field(default=None, max_length=2000)

    @field_validator("reason_code")
    @classmethod
    def _validate_reason(cls, v: str) -> str:
        if v not in REPORT_REASON_CODES:
            raise ValueError("invalid reason_code")
        return v


class ReportOut(BaseModel):
    """举报受理响应：status=open，处置结果由后台 AI 复审异步写入。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str


class CommunitySettingsOut(BaseModel):
    """社区设置：全局默认可见性 + 展示身份。"""

    community_default_public: bool
    display_name: str | None
    anonymous_alias: str
    alias_rotated_at: datetime | None


class CommunitySettingsIn(BaseModel):
    """社区设置更新（PATCH 语义，全部可选）。

    community_default_public 关闭时批量下架历史公开卡片；开启只影响新记录默认值。
    """

    community_default_public: bool | None = None
    display_name: str | None = Field(default=None, max_length=64)
