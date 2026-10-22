"""危机转介资源模型（文档「三、1」referral_resources 表）。

按国家匹配展示；种子数据由 ensure_referral_resources 幂等写入（988 热线等）。
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class ReferralResource(Base):
    __tablename__ = "referral_resources"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # ISO 3166-1 alpha-2 国家码（如 US），匹配键
    country: Mapped[str] = mapped_column(String(8), index=True, nullable=False)
    # 地区展示名（如 United States）
    region_label: Mapped[str] = mapped_column(String(64), nullable=False)
    # 资源名称（如 988 Suicide & Crisis Lifeline）
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    # 联系方式（热线号码 / 短信）
    contact: Mapped[str] = mapped_column(String(64), nullable=False)
    url: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
