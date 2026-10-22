"""梦境记录数据模型：dreams / tags / dream_tags（里程碑 4 记录链路）

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-29

预置标签种子不进迁移，由应用启动 lifespan 幂等写入（ensure_preset_tags）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 枚举列统一 VARCHAR(16) + CHECK（native_enum=False），SQLite / PostgreSQL 双兼容
DREAM_EMOTION = sa.Enum(
    "happy", "calm", "confused", "anxious", "sad", "angry", "fearful", "surreal",
    native_enum=False, length=16, name="dream_emotion",
)
RECORD_SOURCE = sa.Enum(
    "manual", "voice", native_enum=False, length=16, name="record_source",
)
DREAM_VISIBILITY = sa.Enum(
    "private", "community", native_enum=False, length=16, name="dream_visibility",
)


def upgrade() -> None:
    # 梦境记录（content 明文，不应用层加密；软删除 deleted_at）
    op.create_table(
        "dreams",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("summary_blurred", sa.String(length=255), nullable=False),
        sa.Column("emotion_primary", DREAM_EMOTION, nullable=False),
        sa.Column("emotion_intensity", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("source", RECORD_SOURCE, nullable=False),
        sa.Column("visibility", DREAM_VISIBILITY, nullable=False),
        sa.Column("is_high_risk", sa.Boolean(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_dreams_user_id"), "dreams", ["user_id"], unique=False)
    op.create_index(op.f("ix_dreams_occurred_at"), "dreams", ["occurred_at"], unique=False)

    # 标签库（预置 en-US + 用户自定义）
    op.create_table(
        "tags",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("is_preset", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tags_name"), "tags", ["name"], unique=True)

    # 梦境-标签多对多（复合主键，天然去重）
    op.create_table(
        "dream_tags",
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("dream_id", "tag_id"),
    )


def downgrade() -> None:
    op.drop_table("dream_tags")
    op.drop_table("tags")
    op.drop_table("dreams")
