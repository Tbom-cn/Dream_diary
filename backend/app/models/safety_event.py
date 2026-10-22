"""安全事件模型（文档「三、1」safety_events 表）。

L2 高风险梦境触发安全链路时落库一行；转介展示率/确认率的唯一权威数据源。
analysis_id（关联解读）由里程碑 6 迁移加列：L2 中断解读时回填。
source 区分触发链路：dream = 梦境主体链路（创建/编辑/解读中断，计入展示率与
红线 1）；followup = 追问链路（不计入展示率与红线 1，仅登记安全事件）。
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now

# 触发链路常量（见 migration 0017）
SAFETY_SOURCE_DREAM = "dream"
SAFETY_SOURCE_FOLLOWUP = "followup"


class SafetyEvent(Base):
    __tablename__ = "safety_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    dream_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dreams.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # 安全标志：distress / self_harm / trauma / violence（文档「三、2」payload flag 枚举）
    flag_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # 触发链路：dream（梦境主体，计入展示率/红线 1）/ followup（追问链路，不计入）
    source: Mapped[str] = mapped_column(
        String(16), default=SAFETY_SOURCE_DREAM, nullable=False
    )
    # 危机转介是否已展示 / 已确认（GET /referrals 首次展示置 shown；ack 接口置 ack）
    referral_shown: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    referral_ack: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 触发本次安全事件的解读（L2 中断解读时回填；解读被删时置空避免悬空）
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dream_analyses.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
