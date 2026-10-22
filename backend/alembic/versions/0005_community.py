"""社区：users 社区字段 + community_likes/favorites/comments/reports + dreams.moderation_status（里程碑 7）

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-30

- users：display_name、anonymous_alias（30 天轮换）、community_default_public（全局默认可见性）、
  alias_rotated_at（上次轮换时间，惰性轮换依据）；
- community_likes / community_favorites：(dream_id, user_id) 唯一，toggle 幂等；
- community_comments：status 三态（normal/pending_review/hidden），AI 审核结果留痕 ai_verdict；
- community_reports：目标为梦境或评论，状态机 open/dismissed/actioned + ai_verdict 复审留痕
  （验收标准：举报→处置全链路可回放）；
- dreams.moderation_status：举报处置后下架为 hidden（visible/hidden）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_VARIANT = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # users：社区展示与匿名标识字段（文档「三、1」）
    op.add_column("users", sa.Column("display_name", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("anonymous_alias", sa.String(length=64), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "community_default_public", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )
    op.add_column("users", sa.Column("alias_rotated_at", sa.DateTime(), nullable=True))

    # dreams：举报处置状态（举报复审命中或独立举报数达阈值后置 hidden）
    op.add_column(
        "dreams",
        sa.Column(
            "moderation_status", sa.String(length=16), nullable=False, server_default="visible"
        ),
    )

    # 共鸣（点赞）：一个用户对一个梦境至多一条，toggle 幂等
    op.create_table(
        "community_likes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dream_id", "user_id", name="uq_community_likes_dream_user"),
    )
    op.create_index(
        op.f("ix_community_likes_dream_id"), "community_likes", ["dream_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_likes_user_id"), "community_likes", ["user_id"], unique=False
    )

    # 收藏：结构与点赞一致
    op.create_table(
        "community_favorites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dream_id", "user_id", name="uq_community_favorites_dream_user"),
    )
    op.create_index(
        op.f("ix_community_favorites_dream_id"), "community_favorites", ["dream_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_favorites_user_id"), "community_favorites", ["user_id"], unique=False
    )

    # 评论：AI 审核三态；命中敏感内容 → pending_review/hidden，不公开展示
    op.create_table(
        "community_comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("ai_verdict", JSON_VARIANT, nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('normal', 'pending_review', 'hidden')", name="ck_community_comments_status"
        ),
    )
    op.create_index(
        op.f("ix_community_comments_dream_id"), "community_comments", ["dream_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_comments_user_id"), "community_comments", ["user_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_comments_status"), "community_comments", ["status"], unique=False
    )

    # 举报：同举报人对同目标唯一（防重复刷举报）；status 状态机 + ai_verdict 复审留痕
    op.create_table(
        "community_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=True),
        sa.Column("comment_id", sa.Uuid(), nullable=True),
        sa.Column("reason_code", sa.String(length=32), nullable=False),
        sa.Column("reason_detail", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("ai_verdict", JSON_VARIANT, nullable=True),
        sa.Column("handled_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["comment_id"], ["community_comments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('open', 'dismissed', 'actioned')", name="ck_community_reports_status"
        ),
        sa.CheckConstraint(
            "target_type IN ('dream', 'comment')", name="ck_community_reports_target_type"
        ),
    )
    op.create_index(
        op.f("ix_community_reports_reporter_id"), "community_reports", ["reporter_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_reports_dream_id"), "community_reports", ["dream_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_reports_comment_id"), "community_reports", ["comment_id"], unique=False
    )
    op.create_index(
        op.f("ix_community_reports_status"), "community_reports", ["status"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_community_reports_status"), table_name="community_reports")
    op.drop_index(op.f("ix_community_reports_comment_id"), table_name="community_reports")
    op.drop_index(op.f("ix_community_reports_dream_id"), table_name="community_reports")
    op.drop_index(op.f("ix_community_reports_reporter_id"), table_name="community_reports")
    op.drop_table("community_reports")
    op.drop_index(op.f("ix_community_comments_status"), table_name="community_comments")
    op.drop_index(op.f("ix_community_comments_user_id"), table_name="community_comments")
    op.drop_index(op.f("ix_community_comments_dream_id"), table_name="community_comments")
    op.drop_table("community_comments")
    op.drop_index(op.f("ix_community_favorites_user_id"), table_name="community_favorites")
    op.drop_index(op.f("ix_community_favorites_dream_id"), table_name="community_favorites")
    op.drop_table("community_favorites")
    op.drop_index(op.f("ix_community_likes_user_id"), table_name="community_likes")
    op.drop_index(op.f("ix_community_likes_dream_id"), table_name="community_likes")
    op.drop_table("community_likes")
    op.drop_column("dreams", "moderation_status")
    op.drop_column("users", "alias_rotated_at")
    op.drop_column("users", "community_default_public")
    op.drop_column("users", "anonymous_alias")
    op.drop_column("users", "display_name")
