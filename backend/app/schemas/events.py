"""事件埋点批量上报契约（匿名允许，单批最多 50 条）。"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class EventIn(BaseModel):
    """单条事件：事件名必须在服务端事件字典 allowlist 内。"""

    event: str = Field(min_length=1, max_length=64)
    # 匿名上报时的客户端标识（前端生成的 UUID）；登录态可省略
    anonymous_id: uuid.UUID | None = None
    # 事件发生时间（ISO 8601，可带时区，服务端统一归一化 naive UTC）；缺省用服务器时间
    occurred_at: datetime | None = None
    props: dict = Field(default_factory=dict)


class EventBatchIn(BaseModel):
    events: list[EventIn] = Field(max_length=50)


class EventBatchOut(BaseModel):
    """202 响应：分类计数（accepted 写入 / duplicated 去重命中 / rejected 非法事件名）。"""

    accepted: int = 0
    duplicated: int = 0
    rejected: int = 0
