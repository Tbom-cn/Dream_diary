"""分享卡片落地页主题快照（share_cards 加 theme 列）

Revision ID: 0020
Revises: 0019
Create Date: 2026-10-09

- theme：分享生成时的主题快照（warm | cool），落地页按此列着色；
  既有卡片默认 warm。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "share_cards",
        sa.Column("theme", sa.String(length=8), nullable=False, server_default="warm"),
    )


def downgrade() -> None:
    op.drop_column("share_cards", "theme")