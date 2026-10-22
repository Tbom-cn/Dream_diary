"""数据控制 + 多轮追问 + 嵌入存储（A/B 级修复）

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-30

- users.deleted_at：账号注销软删除标记（登录/API 立即拒绝，社区/分享即时下架）；
- analysis_messages：解读页多轮追问消息（SSE 流式，user/assistant 两角色）；
- dream_embeddings：梦境嵌入向量（JSON 数组占位，生产可切 pgvector）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.models.community import JSON_VARIANT

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(), nullable=True))

    op.create_table(
        "analysis_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "analysis_id",
            sa.Uuid(),
            sa.ForeignKey("dream_analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("safety_flag", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_analysis_messages_analysis_id"), "analysis_messages", ["analysis_id"]
    )
    op.create_index(op.f("ix_analysis_messages_user_id"), "analysis_messages", ["user_id"])

    op.create_table(
        "dream_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "dream_id",
            sa.Uuid(),
            sa.ForeignKey("dreams.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("embedding", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dream_id", name="uq_dream_embeddings_dream"),
    )
    op.create_index(op.f("ix_dream_embeddings_dream_id"), "dream_embeddings", ["dream_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_dream_embeddings_dream_id"), table_name="dream_embeddings")
    op.drop_table("dream_embeddings")
    op.drop_index(op.f("ix_analysis_messages_user_id"), table_name="analysis_messages")
    op.drop_index(op.f("ix_analysis_messages_analysis_id"), table_name="analysis_messages")
    op.drop_table("analysis_messages")
    op.drop_column("users", "deleted_at")
