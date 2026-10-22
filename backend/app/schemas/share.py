"""分享与统计的请求/响应契约（里程碑 8，API 错误信息英文）。"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.dream import DreamOut


class ShareCreateIn(BaseModel):
    """创建分享请求（channel 用于 share_card_create 埋点归因；theme 用于落地页着色）。"""

    channel: Literal["copy_link", "social", "other"] = "copy_link"
    theme: str | None = None


class ShareCardOut(BaseModel):
    """分享卡片响应：share_url 为公开落地页（只含 token，不含 dream_id）。"""

    id: uuid.UUID
    dream_id: uuid.UUID
    token: str
    language: str
    theme: str
    share_url: str
    image_url: str
    created_at: datetime


class HeatmapDay(BaseModel):
    """单日聚合：按用户时区把 occurred_at 归到自然日后聚合。"""

    date: date
    count: int
    avg_intensity: float
    max_intensity: int
    dominant_emotion: str | None


class HeatmapOut(BaseModel):
    """情绪热力图响应（日历热力图数据源）。"""

    timezone: str
    start_date: date
    end_date: date
    days: list[HeatmapDay]


class HeatmapDayDetailOut(BaseModel):
    """热力图下钻：某自然日的梦境列表（本人）。"""

    date: date
    total: int
    dreams: list[DreamOut]
