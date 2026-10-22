"""认证会话模型（文档「三、1」auth_sessions 表）。

refresh token 轮换：明文 token 只返回给客户端，服务端仅存 sha256 哈希；
登出 / 轮换时写 revoked_at，旧 token 立即失效。
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # 只存 refresh token 的 sha256 哈希（64 个十六进制字符）
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    @property
    def is_valid(self) -> bool:
        """会话是否仍可用：未撤销且未过期（比较统一用 naive UTC）。"""
        if self.revoked_at is not None:
            return False
        return self.expires_at > utc_now()
