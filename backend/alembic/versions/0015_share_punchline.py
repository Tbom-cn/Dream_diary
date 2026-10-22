"""分享卡片第二行暴击句与重渲染版本号（share_cards 加列）

Revision ID: 0015
Revises: 0014
Create Date: 2026-10-06

- punchline：LLM 基于「标题 + 全部关键词」生成的第二行暴击句；
- punchline_source_hash：暴击句素材指纹（语言 + 标题 + 全部关键词），
  指纹不变即复用同一句，素材变化才重新调用 LLM；生成失败时保持 NULL 以便重试；
- rendered_at：最近一次渲染时间，兼作 image_url 的 ?v= 防缓存版本号。
三列均可空，既有卡片无需回填（下次打开分享弹窗会按新逻辑重渲染并补齐）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "share_cards", sa.Column("punchline", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "share_cards",
        sa.Column("punchline_source_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "share_cards", sa.Column("rendered_at", sa.DateTime(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("share_cards", "rendered_at")
    op.drop_column("share_cards", "punchline_source_hash")
    op.drop_column("share_cards", "punchline")
