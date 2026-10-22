"""解读内容指纹（dream_analyses 加列）

Revision ID: 0021
Revises: 0020
Create Date: 2026-10-15

- content_hash：解读落库时正文 + 片段拼接的 sha256 快照。GET 解读时与当前内容
  比对，不一致 → is_stale=True（正文/片段在解读后被编辑过，解读基于旧文本）。
可空，既有解读无需回填（NULL 视为不过时，避免打扰历史数据）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dream_analyses",
        sa.Column("content_hash", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("dream_analyses", "content_hash")
