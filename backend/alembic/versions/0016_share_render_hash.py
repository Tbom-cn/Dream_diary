"""分享卡片图素材指纹（share_cards 加列）

Revision ID: 0016
Revises: 0015
Create Date: 2026-10-06

- render_source_hash：卡片图素材指纹（语言 + 标题 + 全部关键词 + 情绪 + 强度 +
  落款日期 + 暴击句），覆盖 render_card_svg 的全部输入。指纹不变即复用已渲染的
  PNG、跳过 resvg 转码省 CPU；素材或暴击句变化才重渲染并刷新 rendered_at
  （即 image_url 的 ?v= 版本号）。
可空，既有卡片无需回填（render_source_hash 为 NULL 时下次请求会重渲染一次补齐）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "share_cards",
        sa.Column("render_source_hash", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("share_cards", "render_source_hash")
