"""记录来源枚举收敛：清理遗留 guided 取值（文档「一、3」）

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-03

「引导记录」已并入默认记录流，RecordSource 彻底删除 guided（仅保留 manual / voice）。
早期开发库可能残留 source='guided' 的历史行，SQLAlchemy 读取时会因枚举反序列化失败
抛 LookupError 导致梦境列表 / 情绪热力图 500，此处统一回填为 manual。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE dreams SET source = 'manual' WHERE source = 'guided'")
    )


def downgrade() -> None:
    # 单向收敛：无可靠方式还原哪些行原为 guided，降级不做回退
    pass
