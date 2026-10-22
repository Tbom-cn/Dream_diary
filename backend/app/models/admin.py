"""管理审计日志模型（文档「三、1」admin_audit_logs 表，里程碑 9）。

管理后台所有写操作（下架 / 封禁 / 配置调整 / 举报处置）必须留痕；
仅追加、不可修改：业务代码只 INSERT，永不 UPDATE/DELETE。
detail JSON 存前后值快照与来源 IP（「十、3」写操作审计要求）。
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utc_now

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # 单管理员场景固定 "admin"；保留字段以备多管理员扩展
    admin_user: Mapped[str] = mapped_column(String(64), nullable=False)
    # 动作码：ban_user / unban_user / hide_dream / report_resolve / report_dismiss /
    # report_rereview / knowledge_create / knowledge_update / knowledge_delete /
    # referral_create / referral_update / referral_delete / eval_run / webhook_test
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    # 目标类型：user / dream / comment / report / knowledge_entry / referral_resource / system
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # 目标标识（UUID 字符串或资源名）；系统级动作可为 NULL
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 前后值快照 + 来源 IP（{"before": ..., "after": ..., "ip": ...}）
    detail: Mapped[dict[str, Any]] = mapped_column(JSON_VARIANT, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
