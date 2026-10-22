"""加宽 dream_analyses.lens_set 列（varchar 64 → 128）

Revision ID: 0019
Revises: 0018
Create Date: 2026-10-08

- 背景：新增 symbolic_zhougong / astrology 两个默认视角后，default_lens_ids()
  拼出的默认集合为
  "psychodynamic,jungian,cognitive_experiential,symbolic_zhougong,astrology"
  共 72 字符，超过原 varchar(64)。SQLite 不校验长度故测试与本地无感，生产
  PostgreSQL 在 POST /dreams/{id}/analysis 的 INSERT 阶段直接抛
  DBAPIError: value too long for type character varying(64) → 前端 500。
- 修复：列宽扩至 128，覆盖当前最大集合（72）并为后续视角留余量。
  仅改列宽、不改数据，既有行无需回填。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # SQLite 不支持 ALTER COLUMN，统一走 batch 模式（copy-and-move）。
    with op.batch_alter_table("dream_analyses") as batch_op:
        batch_op.alter_column(
            "lens_set",
            existing_type=sa.String(length=64),
            type_=sa.String(length=128),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("dream_analyses") as batch_op:
        batch_op.alter_column(
            "lens_set",
            existing_type=sa.String(length=128),
            type_=sa.String(length=64),
            existing_nullable=False,
        )
