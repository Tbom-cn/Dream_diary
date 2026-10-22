"""清理 referral_resources 重复种子行

Revision ID: 0018
Revises: 0017
Create Date: 2026-10-07

- 背景：ensure_referral_resources 原用 session.scalars(select(country, name)) 取值，
  该方法只返回首列，导致 (country, name) 幂等判断永真，每次服务启动都重复插入一条
  预置资源（988 热线）。表现为 settings 页出现大量完全相同的记录。
- 修复：服务端种子已改为 session.execute 取两列（见 services/referral_resources.py）。
- 本迁移：对历史重复数据按 (country, name) 去重，每组仅保留 updated_at 最早的一条
  （contact / url 相同，保留哪条等价）。用原生 SQL 逐组处理，兼容 SQLite 与 PostgreSQL。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    duplicates = bind.execute(
        sa.text(
            "SELECT country, name FROM referral_resources "
            "GROUP BY country, name HAVING COUNT(*) > 1"
        )
    ).fetchall()
    for country, name in duplicates:
        ids = bind.execute(
            sa.text(
                "SELECT id FROM referral_resources "
                "WHERE country = :country AND name = :name "
                "ORDER BY updated_at, id"
            ),
            {"country": country, "name": name},
        ).fetchall()
        keep_id = ids[0][0]
        bind.execute(
            sa.text(
                "DELETE FROM referral_resources "
                "WHERE country = :country AND name = :name AND id != :keep"
            ),
            {"country": country, "name": name, "keep": keep_id},
        )


def downgrade() -> None:
    """去重不可逆（被删行内容与保留行一致，无需恢复）。"""
