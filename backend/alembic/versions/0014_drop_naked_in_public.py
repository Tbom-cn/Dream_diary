"""删除预置关键词「在公共场合赤身」(naked in public)

Revision ID: 0014
Revises: 0013
Create Date: 2026-10-06

新增的预置词（friend / doctor / mirror / key / mountain / beach / office / cave）
由应用启动时的幂等种子写入，不进迁移；此处仅删除既有库中不再保留的 naked in public
（先清 dream_tags / fragment_tags 关联，避免 SQLite 未开外键级联时留孤儿行）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REMOVED = "('naked in public')"


def upgrade() -> None:
    for table in ("dream_tags", "fragment_tags"):
        op.execute(
            sa.text(
                f"DELETE FROM {table} WHERE tag_id IN "
                f"(SELECT id FROM tags WHERE name IN {REMOVED} AND is_preset = :p)"
            ).bindparams(p=True)
        )
    op.execute(
        sa.text(
            f"DELETE FROM tags WHERE name IN {REMOVED} AND is_preset = :p"
        ).bindparams(p=True)
    )


def downgrade() -> None:
    """删除不可逆（与 0010 / 0013 一致，不重建被删词）。"""
