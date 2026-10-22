"""隐私兜底任务：对梦境对外暴露字段做 PII 二次复核。

摘要（summary_blurred）与标题是社区/分享卡片唯一暴露面。同步生成摘要时
build_summary 已做第一道掩码；本任务作为第二道兜底：创建/更新后异步复核
title 与 summary_blurred，若仍有 PII 残留（历史数据、规则演化）则掩码修复。
"""

import logging
import uuid

from sqlalchemy import select

from app.models import Dream
from app.services.safety.pii import redact_pii
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)


@register_task("sanitize_dream")
async def sanitize_dream(ctx: dict, dream_id: uuid.UUID, session_factory=None) -> None:
    """后台任务：复核 title/summary_blurred 的 PII 残留并掩码（幂等）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev 内联形态传 {}），下同。
    """
    import app.db.session as db_session_mod  # 延迟导入：支持测试替换会话工厂

    factory = session_factory or db_session_mod.AsyncSessionLocal
    async with factory() as session:
        dream = await session.scalar(
            select(Dream).where(Dream.id == dream_id, Dream.deleted_at.is_(None))
        )
        if dream is None:
            return
        changed = False
        if dream.title:
            new_title, title_hit = redact_pii(dream.title)
            if title_hit:
                dream.title = new_title
                changed = True
        new_summary, summary_hit = redact_pii(dream.summary_blurred)
        if summary_hit:
            dream.summary_blurred = new_summary
            changed = True
        if changed:
            await session.commit()
            logger.warning("sanitize_dream redacted PII: dream=%s", dream_id)
