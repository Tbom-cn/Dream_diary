"""关键词分组收敛：去掉「感受」组，改为 3 组（情景 / 事物·人物 / 环境·地点）

Revision ID: 0013
Revises: 0012
Create Date: 2026-10-06

「感受」组与第一步情绪重复：其中的情绪词（euphoric / anxious / confused）直接删除，
失重 / 无法动弹 / 清醒梦 作为梦境情景归入 scenario。预置标签仍由应用启动幂等写入，
此处只修正既有行：更新分类 + 删除被移除的情绪词（先清关联，避免 SQLite 未开外键级联时留孤儿行）。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 归入情景的预置词 / 删除的预置情绪词
MOVED_TO_SCENARIO = "('weightless', 'paralyzed', 'lucid')"
REMOVED_EMOTIONS = "('euphoric', 'anxious', 'confused')"


def upgrade() -> None:
    op.execute(
        sa.text(
            f"UPDATE tags SET category = 'scenario' "
            f"WHERE name IN {MOVED_TO_SCENARIO} AND is_preset = :p"
        ).bindparams(p=True)
    )
    for table in ("dream_tags", "fragment_tags"):
        op.execute(
            sa.text(
                f"DELETE FROM {table} WHERE tag_id IN "
                f"(SELECT id FROM tags WHERE name IN {REMOVED_EMOTIONS} AND is_preset = :p)"
            ).bindparams(p=True)
        )
    op.execute(
        sa.text(
            f"DELETE FROM tags WHERE name IN {REMOVED_EMOTIONS} AND is_preset = :p"
        ).bindparams(p=True)
    )


def downgrade() -> None:
    # 仅还原分类；被删除的情绪词无法可靠恢复（与 0010 一致，不做回填）
    op.execute(
        sa.text(
            f"UPDATE tags SET category = 'sensation' "
            f"WHERE name IN {MOVED_TO_SCENARIO} AND is_preset = :p"
        ).bindparams(p=True)
    )
