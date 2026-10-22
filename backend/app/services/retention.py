"""账号注销冷静期到期物理清除（文档「一、6」数据控制 / users.deleted_at）。

注销是软删除：仅置 users.deleted_at，账号可恢复、邮箱保持占用（防冒名抢注）。
本模块提供到期物理清除作业：deleted_at 早于「现在 - 冷静期天数」的账号，连同
其全部个人数据一并物理删除，之后邮箱可重新注册。

删除口径（与各模型 ondelete 语义保持一致）：
- 归属该用户的业务数据全部删除：梦境及其片段/标签/嵌入/解读/追问/反馈、
  社区共鸣/收藏/评论/举报、分享卡片、安全事件、年龄门槛、同意记录、refresh 会话；
- event_logs.user_id 置 NULL（与 ON DELETE SET NULL 同口径，保留匿名统计）；
- llm_calls 保留（无外键，成本账本独立于业务生命周期）。

注意：开发期 SQLite 未启用 PRAGMA foreign_keys，DB 级 ON DELETE CASCADE 不生效，
故此处显式按依赖顺序删除子表（PostgreSQL 生产下同样安全，删除结果一致）。
"""

import argparse
import asyncio
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db.base import utc_now
from app.models import (
    AgeGate,
    AnalysisFeedback,
    AnalysisMessage,
    AuthSession,
    CommunityComment,
    CommunityFavorite,
    CommunityLike,
    CommunityReport,
    Consent,
    Dream,
    DreamAnalysis,
    DreamEmbedding,
    DreamFragment,
    DreamTag,
    EventLog,
    FragmentTag,
    SafetyEvent,
    ShareCard,
    User,
)
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)


async def purge_user_data(session: AsyncSession, user_id: uuid.UUID) -> None:
    """物理删除单个用户的全部个人数据（严格按依赖顺序，先子后父）。

    不 commit，由调用方提交事务；供冷静期到期作业与管理后台「删除用户」复用。
    """
    dream_ids = select(Dream.id).where(Dream.user_id == user_id)
    analysis_ids = select(DreamAnalysis.id).where(DreamAnalysis.dream_id.in_(dream_ids))
    fragment_ids = select(DreamFragment.id).where(DreamFragment.dream_id.in_(dream_ids))
    comment_ids = select(CommunityComment.id).where(
        or_(CommunityComment.user_id == user_id, CommunityComment.dream_id.in_(dream_ids))
    )

    # 1) 社区举报（举报人是该用户，或目标为其梦境/评论）
    await session.execute(
        delete(CommunityReport).where(
            or_(
                CommunityReport.reporter_id == user_id,
                CommunityReport.dream_id.in_(dream_ids),
                CommunityReport.comment_id.in_(comment_ids),
            )
        )
    )
    # 2) 社区评论
    await session.execute(
        delete(CommunityComment).where(
            or_(CommunityComment.user_id == user_id, CommunityComment.dream_id.in_(dream_ids))
        )
    )
    # 3) 共鸣 / 4) 收藏
    await session.execute(
        delete(CommunityLike).where(
            or_(CommunityLike.user_id == user_id, CommunityLike.dream_id.in_(dream_ids))
        )
    )
    await session.execute(
        delete(CommunityFavorite).where(
            or_(CommunityFavorite.user_id == user_id, CommunityFavorite.dream_id.in_(dream_ids))
        )
    )
    # 5) 分享卡片
    await session.execute(delete(ShareCard).where(ShareCard.dream_id.in_(dream_ids)))
    # 6) 安全事件（dream_id 非空，随梦境清除）
    await session.execute(delete(SafetyEvent).where(SafetyEvent.dream_id.in_(dream_ids)))
    # 7) 解读反馈 / 8) 追问消息
    await session.execute(
        delete(AnalysisFeedback).where(
            or_(
                AnalysisFeedback.user_id == user_id,
                AnalysisFeedback.analysis_id.in_(analysis_ids),
            )
        )
    )
    await session.execute(
        delete(AnalysisMessage).where(
            or_(AnalysisMessage.user_id == user_id, AnalysisMessage.analysis_id.in_(analysis_ids))
        )
    )
    # 9) 解读版本
    await session.execute(delete(DreamAnalysis).where(DreamAnalysis.dream_id.in_(dream_ids)))
    # 10) 片段-标签 / 11) 梦境-标签 关联表
    await session.execute(delete(FragmentTag).where(FragmentTag.fragment_id.in_(fragment_ids)))
    await session.execute(delete(DreamTag).where(DreamTag.dream_id.in_(dream_ids)))
    # 12) 片段 / 13) 嵌入 / 14) 梦境本体
    await session.execute(delete(DreamFragment).where(DreamFragment.dream_id.in_(dream_ids)))
    await session.execute(delete(DreamEmbedding).where(DreamEmbedding.dream_id.in_(dream_ids)))
    await session.execute(delete(Dream).where(Dream.user_id == user_id))
    # 15) 年龄门槛 / 16) refresh 会话 / 17) 同意记录
    await session.execute(delete(AgeGate).where(AgeGate.user_id == user_id))
    await session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    await session.execute(delete(Consent).where(Consent.user_id == user_id))
    # 18) 埋点：user_id 置空（与 ON DELETE SET NULL 同口径，保留匿名统计）
    await session.execute(update(EventLog).where(EventLog.user_id == user_id).values(user_id=None))
    # 19) 用户本体
    await session.execute(delete(User).where(User.id == user_id))
    # llm_calls：保留（账本独立于业务删除，无外键）


async def purge_expired_accounts(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    grace_days: int | None = None,
    now: datetime | None = None,
) -> int:
    """物理清除冷静期已过期的注销账号，返回本次清除的账号数。

    grace_days / now 可注入，供测试与 dev 手动触发覆盖（默认取配置与当前时间）。
    """
    if session_factory is None:
        import app.db.session as db_session_mod  # 延迟导入：支持测试替换会话工厂

        session_factory = db_session_mod.AsyncSessionLocal
    days = settings.account_deletion_grace_days if grace_days is None else grace_days
    threshold = (now or utc_now()) - timedelta(days=days)
    async with session_factory() as session:
        user_ids = list(
            await session.scalars(
                select(User.id).where(User.deleted_at.is_not(None), User.deleted_at < threshold)
            )
        )
        for user_id in user_ids:
            await purge_user_data(session, user_id)
        await session.commit()
    if user_ids:
        logger.info("purged %d expired deleted account(s)", len(user_ids))
    return len(user_ids)


@register_task("purge_expired_deleted_accounts")
async def purge_expired_deleted_accounts(
    ctx: dict, session_factory: async_sessionmaker[AsyncSession] | None = None
) -> None:
    """后台任务：物理清除冷静期已过期的注销账号（生产由 ARQ cron 每日触发）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev / 手动触发传 {}），下同。
    """
    await purge_expired_accounts(session_factory=session_factory)


def _main() -> None:
    """dev 手动触发入口：`python -m app.services.retention [--grace-days N]`。

    例：立即清除全部已注销账号（跳过冷静期，仅开发期验证用）——
        python -m app.services.retention --grace-days 0
    """
    parser = argparse.ArgumentParser(description="物理清除冷静期已过期的注销账号")
    parser.add_argument(
        "--grace-days",
        type=int,
        default=None,
        help="覆盖冷静期天数（默认取配置 account_deletion_grace_days）",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    count = asyncio.run(purge_expired_accounts(grace_days=args.grace_days))
    logger.info("purge done: %d account(s) removed", count)


if __name__ == "__main__":
    _main()
