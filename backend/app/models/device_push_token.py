"""设备推送令牌模型（iOS / Android 远程推送）。

- 每台设备的 Expo Push Token 全局唯一（token 唯一索引）：同一台设备换账号登录时，
  令牌归属直接改判到新用户，避免旧账号继续收到新设备持有者的推送；
- 只存令牌与少量设备元信息，不落任何内容数据；
- 登出时按 token + user_id 删除（不误删同设备其他账号的历史行）。
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class DevicePushToken(Base):
    __tablename__ = "device_push_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Expo Push Token（形如 ExponentPushToken[xxxx]），全局唯一
    token: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # 平台标识：ios | android
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    # 设备标识（可选，前端当前传 null）
    device_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # 客户端版本号（可选，用于排查旧版客户端推送异常）
    app_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
