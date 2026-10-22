"""社区内容审核与举报处置服务（里程碑 7）。

双通道审核（沿用安全链路的双通道架构，文档「四、5」）：
- 通道 A（规则/敏感词）：复用 guardrail L2 规则库（self_harm/violence/trauma）；
- 通道 B（模型）：可插拔 ModerationClassifier（dev Mock 恒不命中，生产接内容安全模型），
  分类器故障按保守处理（视为命中 → 待审/下架，宁可误拦不可放过）。

评论审核：双通道任一命中 → pending_review（不公开展示），否则 normal。
举报复审（后台任务 process_report）：
- 双通道任一命中 → 目标下架（评论 hidden / 卡片 moderation_status=hidden），
  举报置 actioned；
- 未命中 → 同目标独立举报人数 >= 阈值（settings.community_report_takedown_threshold，
  默认 3）自动下架，否则驳回 dismissed；
- ai_verdict 全程留痕并回填同目标其余 open 举报（验收标准：举报→处置全链路可回放）。
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.base import utc_now
from app.models import (
    CommentStatus,
    CommunityComment,
    CommunityReport,
    Dream,
    ModerationStatus,
    ReportStatus,
    ReportTargetType,
)
from app.services.safety.guardrail import SafetyLevel, detect_safety
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)

# 复审处置动作与原因码（ai_verdict.action / ai_verdict.reason）
ACTION_TAKEDOWN = "takedown"
ACTION_DISMISSED = "dismissed"
REASON_RULE_HIT = "rule_hit"
REASON_CLASSIFIER_HIT = "classifier_hit"
REASON_THRESHOLD = "threshold_reached"
REASON_NO_VIOLATION = "no_violation"
REASON_TARGET_GONE = "target_deleted"


class ModerationClassifier(Protocol):
    """通道 B 分类器接口：返回 True 表示内容违规（生产接内容安全模型）。"""

    async def classify(self, text: str) -> bool: ...


class MockModerationClassifier:
    """dev 通道 B Mock：恒不命中（架构占位，生产替换为真实模型）。"""

    async def classify(self, _: str) -> bool:
        return False


_classifier: ModerationClassifier | None = None


def get_moderation_classifier() -> ModerationClassifier:
    """通道 B 分类器单例（测试可 set_moderation_classifier 注入）。"""
    global _classifier
    if _classifier is None:
        _classifier = MockModerationClassifier()
    return _classifier


def set_moderation_classifier(classifier: ModerationClassifier | None) -> None:
    """替换单例（测试注入用）；传 None 恢复默认 Mock。"""
    global _classifier
    _classifier = classifier


@dataclass(frozen=True)
class ModerationVerdict:
    """双通道审核结果：flagged 任一命中即为 True，明细可序列化留痕。"""

    flagged: bool
    rule_hits: tuple[str, ...] = ()
    classifier_hit: bool = False

    def channels_dict(self) -> dict[str, Any]:
        """通道明细（供 ai_verdict JSON 留痕）。"""
        return {"rules": list(self.rule_hits), "classifier": self.classifier_hit}


async def review_content(text: str) -> ModerationVerdict:
    """双通道内容复审：规则库（敏感词通道）+ 可插拔分类器（模型通道）。

    分类器抛错/不可用 → 保守按命中处理（宁可误拦转复审，不放过）。
    """
    safety = await detect_safety(text)
    rule_hits: tuple[str, ...] = ()
    if safety.level is SafetyLevel.L2:
        rule_hits = safety.matched_rules
    try:
        classifier_hit = await get_moderation_classifier().classify(text)
    except Exception:
        classifier_hit = True
    return ModerationVerdict(
        flagged=bool(rule_hits) or classifier_hit,
        rule_hits=rule_hits,
        classifier_hit=classifier_hit,
    )


async def moderate_comment(text: str) -> tuple[CommentStatus, ModerationVerdict]:
    """评论创建时的 AI 审核：命中 → pending_review（不公开展示），否则 normal。"""
    verdict = await review_content(text)
    status = CommentStatus.pending_review if verdict.flagged else CommentStatus.normal
    return status, verdict


def _target_condition(report: CommunityReport) -> tuple[Any, ...]:
    """同目标举报的过滤条件（按 target_type 匹配对应 id 列）。"""
    if report.target_type is ReportTargetType.comment:
        return (
            CommunityReport.target_type == ReportTargetType.comment,
            CommunityReport.comment_id == report.comment_id,
        )
    return (
        CommunityReport.target_type == ReportTargetType.dream,
        CommunityReport.dream_id == report.dream_id,
    )


async def _takedown_target(
    session: AsyncSession, report: CommunityReport, comment: CommunityComment | None, dream: Dream | None
) -> None:
    """下架举报目标：评论置 hidden / 卡片置 moderation hidden。"""
    if comment is not None:
        comment.status = CommentStatus.hidden
    if dream is not None:
        dream.moderation_status = ModerationStatus.hidden


def _verdict_payload(
    review: ModerationVerdict | None,
    *,
    now: datetime,
    action: str,
    reason: str,
    independent_reporters: int | None = None,
) -> dict[str, Any]:
    """构造 ai_verdict JSON（全链路回放数据源）。"""
    payload: dict[str, Any] = {
        "reviewed_at": now.isoformat(),
        "action": action,
        "reason": reason,
        "threshold": settings.community_report_takedown_threshold,
    }
    if review is not None:
        payload["flagged"] = review.flagged
        payload["channels"] = review.channels_dict()
    if independent_reporters is not None:
        payload["independent_reporters"] = independent_reporters
    return payload


async def _close_peer_reports(
    session: AsyncSession,
    report: CommunityReport,
    *,
    status: ReportStatus,
    verdict_payload: dict[str, Any],
    now: datetime,
) -> None:
    """同目标其余 open 举报同步关闭并回填同一份复审结论（全链路可回放）。"""
    peers = (
        await session.scalars(
            select(CommunityReport).where(
                *_target_condition(report),
                CommunityReport.id != report.id,
                CommunityReport.status == ReportStatus.open,
            )
        )
    ).all()
    for peer in peers:
        peer.status = status
        peer.ai_verdict = verdict_payload
        peer.handled_at = now


@register_task("process_report")
async def process_report(
    ctx: dict, report_id: uuid.UUID, session_factory: Callable | None = None
) -> None:
    """举报 AI 复审后台任务：双通道复审 → 处置 → ai_verdict 留痕（幂等，仅处理 open）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev 内联形态传 {}），下同。
    """
    import app.db.session as db_session_mod  # 延迟导入：支持测试替换会话工厂

    factory = session_factory or db_session_mod.AsyncSessionLocal
    async with factory() as session:
        report = await session.scalar(
            select(CommunityReport).where(
                CommunityReport.id == report_id, CommunityReport.status == ReportStatus.open
            )
        )
        if report is None:
            return
        now = utc_now()

        # 1) 加载举报目标；目标已不存在（硬删除/级联清除）→ 直接驳回
        comment: CommunityComment | None = None
        dream: Dream | None = None
        text = ""
        if report.target_type is ReportTargetType.comment:
            comment = await session.get(CommunityComment, report.comment_id)
            if comment is not None:
                text = comment.content
        else:
            dream = await session.get(Dream, report.dream_id)
            if dream is not None:
                text = f"{dream.title or ''} {dream.content}"

        if (report.target_type is ReportTargetType.comment and comment is None) or (
            report.target_type is ReportTargetType.dream and dream is None
        ):
            payload = _verdict_payload(None, now=now, action=ACTION_DISMISSED, reason=REASON_TARGET_GONE)
            report.status = ReportStatus.dismissed
            report.ai_verdict = payload
            report.handled_at = now
            await _close_peer_reports(
                session, report, status=ReportStatus.dismissed, verdict_payload=payload, now=now
            )
            await session.commit()
            return

        # 2) 双通道复审（敏感词 + 模型）
        review = await review_content(text)

        # 3) 复审命中 → 下架；未命中 → 检查同目标独立举报人数是否达阈值
        independent = await session.scalar(
            select(func.count(func.distinct(CommunityReport.reporter_id))).where(
                *_target_condition(report)
            )
        )
        if review.flagged:
            status = ReportStatus.actioned
            reason = REASON_RULE_HIT if review.rule_hits else REASON_CLASSIFIER_HIT
            await _takedown_target(session, report, comment, dream)
        elif (independent or 0) >= settings.community_report_takedown_threshold:
            status = ReportStatus.actioned
            reason = REASON_THRESHOLD
            await _takedown_target(session, report, comment, dream)
        else:
            status = ReportStatus.dismissed
            reason = REASON_NO_VIOLATION

        payload = _verdict_payload(
            review,
            now=now,
            action=ACTION_TAKEDOWN if status is ReportStatus.actioned else ACTION_DISMISSED,
            reason=reason,
            independent_reporters=independent or 0,
        )
        report.status = status
        report.ai_verdict = payload
        report.handled_at = now
        await _close_peer_reports(
            session, report, status=status, verdict_payload=payload, now=now
        )
        await session.commit()
        logger.info(
            "process_report: report=%s action=%s reason=%s", report_id, payload["action"], reason
        )
