"""匿名标识服务（文档「三、1」：社区对外只展示匿名标识，30 天轮换）。

- 格式 "Anonymous Dreamer #NNNN"（en-US，不泄露任何账号信息）；
- 首次进入社区展示场景时惰性分配；
- 距上次分配/轮换超过 30 天时惰性轮换（feed/详情/评论展示时触发）；
- 卡片不缓存旧名，查询时实时取 user.anonymous_alias，轮换后历史卡片同步更新。
"""

import random
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utc_now
from app.models.user import User

ALIAS_ROTATION_DAYS = 30
_MAX_RETRIES = 5


def _random_alias() -> str:
    return f"Anonymous Dreamer #{random.randint(1000, 9999)}"


async def _allocate_alias(session: AsyncSession) -> str:
    """分配一个当前未被占用的匿名标识；连续撞号时加随机后缀兜底。"""
    for _ in range(_MAX_RETRIES):
        candidate = _random_alias()
        occupied = await session.scalar(
            select(User.id).where(User.anonymous_alias == candidate)
        )
        if occupied is None:
            return candidate
    return f"{_random_alias()}-{random.randint(100, 999)}"


async def ensure_alias(session: AsyncSession, user: User) -> str:
    """获取用户的匿名标识，必要时（首次或超 30 天）轮换并写回 user 行。

    变更仅 flush 不 commit（沿用调用方事务）；展示型调用方需在响应前 commit。
    """
    now = utc_now()
    needs_rotate = (
        user.anonymous_alias is None
        or user.alias_rotated_at is None
        or (now - user.alias_rotated_at) >= timedelta(days=ALIAS_ROTATION_DAYS)
    )
    if not needs_rotate:
        assert user.anonymous_alias is not None
        return user.anonymous_alias
    alias = await _allocate_alias(session)
    user.anonymous_alias = alias
    user.alias_rotated_at = now
    await session.flush()
    return alias
