"""用户模型（文档「三、1」users 表）。"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.language import DEFAULT_LANGUAGE
from app.db.base import Base, utc_now


class UserStatus(str, enum.Enum):
    """用户状态机：待邮箱验证 → 激活；违规 → 封禁。"""

    pending_verification = "pending_verification"
    active = "active"
    banned = "banned"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # 只存 argon2 哈希，绝不存明文（文档「六、1」安全要求）
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, native_enum=False, length=32, name="user_status"),
        default=UserStatus.pending_verification,
        nullable=False,
    )
    # 年龄门槛字段：注册时必须提供 birth_year，服务端校验满 18 岁
    birth_year: Mapped[int] = mapped_column(nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    # 内容语言（AI 解读/追问的输出语言）默认值：请求未指定 language 时回退到此值
    language: Mapped[str] = mapped_column(
        String(8), default=DEFAULT_LANGUAGE, nullable=False
    )
    # 里程碑 7：社区展示名（用户自定义，空表示未设置，展示时回退匿名标识）
    display_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 匿名标识 "Anonymous Dreamer #NNNN"：社区对外唯一可见身份，30 天惰性轮换（文档「三、1」）
    anonymous_alias: Mapped[str | None] = mapped_column(String(64), nullable=True)
    alias_rotated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 全局默认可见性：新记录默认是否公开到社区（文档「一、6」，用户可全局关闭）
    community_default_public: Mapped[bool] = mapped_column(default=True, nullable=False)
    # 账号注销（软删除）：置位后登录与全部 API 立即拒绝；名下梦境强制私有、
    # 分享卡片删除（社区/分享即时下架）；数据保留 30 天冷静期后物理清除
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
