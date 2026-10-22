"""梦境解读：dream_analyses / analysis_feedback + safety_events.analysis_id（里程碑 6）

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-30

- dream_analyses：多版本解读（(dream_id, version) 唯一），is_current 标记当前版本，
  status 支撑异步解读（pending/ready/failed，文档「二」）；
- analysis_feedback：(analysis_id, user_id) 唯一，重复提交覆盖（帮助性数据源）；
- safety_events.analysis_id：里程碑 5 预留的加列，L2 中断解读时回填。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 解读多版本表：payload 为文档「三、2」Schema 的 JSONB（SQLite 兼容为 JSON）
    op.create_table(
        "dream_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("payload", sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"), nullable=True),
        sa.Column("model_used", sa.String(length=64), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("lens_set", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dream_id", "version", name="uq_dream_analyses_dream_version"),
    )
    op.create_index(
        op.f("ix_dream_analyses_dream_id"), "dream_analyses", ["dream_id"], unique=False
    )
    op.create_index(
        op.f("ix_dream_analyses_is_current"), "dream_analyses", ["is_current"], unique=False
    )
    op.create_index(
        op.f("ix_dream_analyses_status"), "dream_analyses", ["status"], unique=False
    )

    # 解读满意度反馈：帮助性指标数据源（文档「九、1」）
    op.create_table(
        "analysis_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("helpful", sa.Boolean(), nullable=False),
        sa.Column("reason_code", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"], ["dream_analyses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("analysis_id", "user_id", name="uq_analysis_feedback_analysis_user"),
    )
    op.create_index(
        op.f("ix_analysis_feedback_analysis_id"),
        "analysis_feedback",
        ["analysis_id"],
        unique=False,
    )

    # 里程碑 5 预留：safety_events 关联回填解读
    # SQLite 不支持 ALTER 直接加 FK 约束，统一走 batch 模式（copy-and-move 策略）。
    # batch 重建要求约束必须有名字，故显式命名，否则抛 ValueError: Constraint must have a name。
    with op.batch_alter_table("safety_events") as batch_op:
        batch_op.add_column(
            sa.Column(
                "analysis_id",
                sa.Uuid(),
                sa.ForeignKey(
                    "dream_analyses.id",
                    ondelete="SET NULL",
                    name="fk_safety_events_analysis_id_dream_analyses",
                ),
                nullable=True,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("safety_events") as batch_op:
        batch_op.drop_column("analysis_id")
    op.drop_index(op.f("ix_analysis_feedback_analysis_id"), table_name="analysis_feedback")
    op.drop_table("analysis_feedback")
    op.drop_index(op.f("ix_dream_analyses_status"), table_name="dream_analyses")
    op.drop_index(op.f("ix_dream_analyses_is_current"), table_name="dream_analyses")
    op.drop_index(op.f("ix_dream_analyses_dream_id"), table_name="dream_analyses")
    op.drop_table("dream_analyses")
