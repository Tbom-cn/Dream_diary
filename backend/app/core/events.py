"""服务端事件写入（服务端埋点为权威数据源，文档「五、4」实现约束）。

去重口径（文档「五、3」）：同一事件在 1 秒内重复上报按 1 次计。
实现：dedup_key = sha256(identity | event_name | occurred_at 截断到秒)，
identity 优先取匿名标识(client_id)，其次 user_id；dedup_key 落 event_logs.dedup_key(unique)，
跨请求/跨批次均生效。
"""

import hashlib
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.event_dictionary import ALLOWED_EVENTS
from app.db.base import to_naive_utc, utc_now
from app.models.event_log import EventLog


def build_dedup_key(identity: str, name: str, occurred_at: datetime) -> str:
    """1 秒窗口去重键：identity + 事件名 + occurred_at（截断到秒）。"""
    second = occurred_at.replace(microsecond=0).isoformat()
    raw = f"{identity}|{name}|{second}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def record_event(
    session: AsyncSession,
    name: str,
    *,
    user_id: uuid.UUID | None = None,
    anonymous_id: uuid.UUID | None = None,
    props: dict | None = None,
    occurred_at: datetime | None = None,
) -> EventLog | None:
    """写入一条事件。

    - 事件名必须在事件字典 allowlist 内，否则抛 ValueError（调用方自行决定 rejected 计数）。
    - 命中 1 秒窗口去重时返回 None（表示 deduplicated）。
    - 服务端写入后立即 flush，保证同一请求内后续去重查询可见。
    """
    if name not in ALLOWED_EVENTS:
        raise ValueError(f"event '{name}' is not in the event dictionary")
    occurred = to_naive_utc(occurred_at or utc_now())
    identity = str(anonymous_id or user_id or "server")
    dedup_key = build_dedup_key(identity, name, occurred)
    existing = await session.scalar(select(EventLog.id).where(EventLog.dedup_key == dedup_key))
    if existing is not None:
        return None
    event = EventLog(
        event_name=name,
        user_id=user_id,
        anonymous_id=anonymous_id,
        occurred_at=occurred,
        props=props or {},
        received_at=utc_now(),
        dedup_key=dedup_key,
    )
    try:
        # SAVEPOINT：并发下两个请求可能同时通过上面的存在性检查（先查后插的竞态），
        # 第二个 INSERT 会撞 dedup_key 唯一约束。只回滚这一次 INSERT，
        # 外层事务与会话对象保持可用；按「1 秒窗口去重」口径返回 None。
        async with session.begin_nested():
            session.add(event)
            await session.flush()
    except IntegrityError:
        return None
    return event
