"""片段记忆去掉片段类型：drop dream_fragments.kind

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-06

片段本身就是碎片化、模糊的记忆，按类型（场景/人物/物件/对白/感受/其他）分类实际使用太繁琐，
故移除片段类型，片段只保留「短文本 + 可选关键词」。既有行的 kind 值随列删除一并丢弃。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 与 0011 保持一致：枚举列统一 VARCHAR(16) + CHECK（native_enum=False）
FRAGMENT_KIND = sa.Enum(
    "scene", "person", "object", "dialogue", "emotion", "other",
    native_enum=False, length=16, name="fragment_kind",
)


def upgrade() -> None:
    # render_as_batch=True：SQLite 下自动以重建表方式删除列
    op.drop_column("dream_fragments", "kind")


def downgrade() -> None:
    # 回退时既有行无类型信息，统一回填 other；NOT NULL 需 server_default 兜底后保留
    op.add_column(
        "dream_fragments",
        sa.Column("kind", FRAGMENT_KIND, nullable=False, server_default="other"),
    )
