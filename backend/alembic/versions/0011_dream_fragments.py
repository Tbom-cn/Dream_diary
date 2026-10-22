"""碎片化梦境记录：dream_fragments / fragment_tags

Revision ID: 0011
Revises: 0010
Create Date: 2026-10-05

醒来只记得零散片段时，允许一个梦境挂多个「类型 + 短文本 + 关键词」片段。
片段关键词复用 tags 实体（预置库 + 用户自定义），经 fragment_tags 复合主键关联。
片段随梦境级联删除，不单独软删除。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 枚举列统一 VARCHAR(16) + CHECK（native_enum=False），SQLite / PostgreSQL 双兼容
FRAGMENT_KIND = sa.Enum(
    "scene", "person", "object", "dialogue", "emotion", "other",
    native_enum=False, length=16, name="fragment_kind",
)


def upgrade() -> None:
    # 梦境片段（随梦境级联删除）
    op.create_table(
        "dream_fragments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("kind", FRAGMENT_KIND, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_dream_fragments_dream_id"), "dream_fragments", ["dream_id"], unique=False
    )

    # 片段-关键词多对多（复合主键，天然去重）
    op.create_table(
        "fragment_tags",
        sa.Column("fragment_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["fragment_id"], ["dream_fragments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("fragment_id", "tag_id"),
    )


def downgrade() -> None:
    op.drop_table("fragment_tags")
    op.drop_index(op.f("ix_dream_fragments_dream_id"), table_name="dream_fragments")
    op.drop_table("dream_fragments")
