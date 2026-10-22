"""年龄门槛记录模型（文档「三、1」age_gates 表）。

合规证据链：每次通过年龄门槛都落一条记录（出生年份 + 国家 + 通过时间）。
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class AgeGate(Base):
    __tablename__ = "age_gates"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    birth_year: Mapped[int] = mapped_column(nullable=False)
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    passed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
