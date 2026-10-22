"""安全链路与 LLM 账本：safety_events / referral_resources / llm_calls（里程碑 5）

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-29

referral_resources 种子（988 热线等）不进迁移，由应用启动 lifespan 幂等写入
（ensure_referral_resources）；safety_events.analysis_id 留待里程碑 6 解读落地时加列。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 安全事件：L2 高风险触发安全链路的权威记录（转介展示率/确认率唯一数据源）
    op.create_table(
        "safety_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("flag_type", sa.String(length=32), nullable=False),
        sa.Column("referral_shown", sa.Boolean(), nullable=False),
        sa.Column("referral_ack", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_safety_events_dream_id"), "safety_events", ["dream_id"], unique=False)

    # 危机转介资源：按国家匹配展示
    op.create_table(
        "referral_resources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("country", sa.String(length=8), nullable=False),
        sa.Column("region_label", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("contact", sa.String(length=64), nullable=False),
        sa.Column("url", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_referral_resources_country"), "referral_resources", ["country"], unique=False
    )

    # LLM 调用账本：每次底层调用一行（重试/降级/超时/成本留痕）；user_id/dream_id 无外键
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task", sa.String(length=64), nullable=False),
        sa.Column("tier", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("fallback_used", sa.Boolean(), nullable=False),
        sa.Column("error", sa.String(length=255), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("dream_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_llm_calls_task"), "llm_calls", ["task"], unique=False)
    op.create_index(op.f("ix_llm_calls_user_id"), "llm_calls", ["user_id"], unique=False)
    op.create_index(op.f("ix_llm_calls_dream_id"), "llm_calls", ["dream_id"], unique=False)


def downgrade() -> None:
    op.drop_table("llm_calls")
    op.drop_table("referral_resources")
    op.drop_table("safety_events")
