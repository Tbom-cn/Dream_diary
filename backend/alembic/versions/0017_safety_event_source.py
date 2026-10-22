"""安全事件触发链路来源（safety_events 加列）

Revision ID: 0017
Revises: 0016
Create Date: 2026-10-07

- source：区分触发链路。dream = 梦境主体链路（创建 / 编辑 / 解读中断），参与
  转介展示率与红线 1；followup = 追问链路（追问命中 L2 被拦截），仅登记安全事件、
  不参与展示率与红线 1（追问命中后前端会渲染转介卡片，但展示率口径按梦境主体记录）。
- 回填：历史追问链路事件此前未置 is_high_risk，故「analysis_id 非空且梦境非高风险」
  的行只可能来自追问链路，统一回填为 followup，使其自动移出展示率与红线 1。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "safety_events",
        sa.Column(
            "source",
            sa.String(length=16),
            nullable=False,
            server_default="dream",
        ),
    )
    op.execute(
        sa.text(
            "UPDATE safety_events SET source = 'followup' "
            "WHERE analysis_id IS NOT NULL "
            "AND dream_id IN (SELECT id FROM dreams WHERE NOT is_high_risk)"
        )
    )


def downgrade() -> None:
    op.drop_column("safety_events", "source")
