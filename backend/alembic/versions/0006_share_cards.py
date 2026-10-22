"""分享卡片：share_cards 表（里程碑 8）

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-30

- share_cards：id / dream_id / token / language / created_at（文档「三、1」）；
  token 为 secrets.token_urlsafe(24)（~192bit 熵 ≥ 128bit），链接不含 dream_id；
  dream_id 唯一 → 一个梦境至多一张有效卡片，POST 分享幂等复用同一 token；
  dream 删除（FK CASCADE）→ 卡片同步消失（生命周期规则 3：分享链接即时下架）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "share_cards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dream_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["dream_id"], ["dreams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dream_id", name="uq_share_cards_dream"),
    )
    op.create_index(op.f("ix_share_cards_dream_id"), "share_cards", ["dream_id"], unique=False)
    op.create_index(op.f("ix_share_cards_token"), "share_cards", ["token"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_share_cards_token"), table_name="share_cards")
    op.drop_index(op.f("ix_share_cards_dream_id"), table_name="share_cards")
    op.drop_table("share_cards")
