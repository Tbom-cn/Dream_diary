"""用户同意记录模型（文档「三、1」consents 表，合规证据链）。"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now


class ConsentType(str, enum.Enum):
    """三类强制同意项：服务条款 / 隐私政策 / 年龄声明。"""

    terms_of_service = "terms_of_service"
    privacy_policy = "privacy_policy"
    age_declaration = "age_declaration"


class Consent(Base):
    __tablename__ = "consents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    consent_type: Mapped[ConsentType] = mapped_column(
        Enum(ConsentType, native_enum=False, length=32, name="consent_type"), nullable=False
    )
    accepted: Mapped[bool] = mapped_column(nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
