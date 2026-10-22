"""管理后台：admin_audit_logs + knowledge_entries 表（里程碑 9）

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-30

- admin_audit_logs：管理后台全部写操作留痕（仅追加，文档「三、1」/「十、1」）；
  detail JSON 含前后值快照与来源 IP；
- knowledge_entries：RAG 内容库统一存储（文档「三、1」，模块 6 管理对象）。
  embedding 列 MVP 以 JSON 占位（无向量检索；生产 PostgreSQL 切 pgvector），
  eval_score 由黄金评测集回归回填（文档「九、6」）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.models.community import JSON_VARIANT

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "admin_audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("admin_user", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=True),
        sa.Column("detail", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_admin_audit_logs_created_at"), "admin_audit_logs", ["created_at"], unique=False
    )

    op.create_table(
        "knowledge_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("lens_id", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("version", sa.String(length=16), nullable=False, server_default="v1"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("eval_score", sa.Float(), nullable=True),
        sa.Column("embedding", JSON_VARIANT, nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "source_type IN ('cultural_symbol', 'psych_framework')",
            name="ck_knowledge_entries_source_type",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'retired')", name="ck_knowledge_entries_status"
        ),
    )
    op.create_index(
        op.f("ix_knowledge_entries_lens_id"), "knowledge_entries", ["lens_id"], unique=False
    )
    op.create_index(
        op.f("ix_knowledge_entries_status"), "knowledge_entries", ["status"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_knowledge_entries_status"), table_name="knowledge_entries")
    op.drop_index(op.f("ix_knowledge_entries_lens_id"), table_name="knowledge_entries")
    op.drop_table("knowledge_entries")
    op.drop_index(op.f("ix_admin_audit_logs_created_at"), table_name="admin_audit_logs")
    op.drop_table("admin_audit_logs")
