"""内容语言：users.language + dream_analyses.language（Phase 1）

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-02

- users.language：用户默认内容语言（AI 解读/追问的输出语言），请求未指定 language 时回退；
- dream_analyses.language：生成时语言快照，异步任务据此构造 prompt，
  避免用户之后切换语言导致历史解读语义错位。
既有行统一回填 'en-US'（server_default），行为与改造前一致。
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en-US"),
    )
    op.add_column(
        "dream_analyses",
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en-US"),
    )


def downgrade() -> None:
    op.drop_column("dream_analyses", "language")
    op.drop_column("users", "language")
