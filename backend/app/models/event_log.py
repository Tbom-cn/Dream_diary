"""埋点事件日志模型（文档「三、1」event_logs 表 + 「五、4」事件字典落地）。"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class EventLog(Base):
    __tablename__ = "event_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    event_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    # 登录用户事件：user_id；匿名事件：anonymous_id（前端生成的 client_id）
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    anonymous_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True, nullable=True)
    # 事件发生时间（客户端可传，缺省用服务器时间）；统一 naive UTC
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    props: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    # 1 秒窗口去重键（sha256），同键唯一约束；服务端生成的事件可为 NULL
    dedup_key: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
