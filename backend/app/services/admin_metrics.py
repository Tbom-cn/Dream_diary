"""管理后台数据看板指标聚合（文档「十」模块 1 + 「五、2」全量指标 + 「五、3」口径）。

里程碑 10：本模块覆盖「五、2」分层指标体系全部 16 项（含北极星 WARU）。

口径偏差声明（dev 形态可接受，注释留痕）：
- 时区：event_logs.occurred_at / llm_calls.created_at / safety_events.created_at
  均为 naive UTC，「本周/当月」按 UTC 近似（完整 users.timezone 口径留待生产）；
- 记录完成率的「会话」维度：event_logs 无 session_id 列（已核实），
  以 distinct coalesce(user_id, anonymous_id) 近似；同理适用于
  解读采纳/满意度/社区互动等以「会话」为单位的指标（主体近似）；
- 留存：全 cohort——每用户 T0 = 首次 record_submit，max(record_submit)
  距 T0 ≥ N 天即计入 D-N 留存（登录用户口径，user_id 非空）；
- 解读采纳：口径为 view 会话中未触发 regenerate 的占比；「60 秒窗口」与
  analysis_reply（追问端点未上线）暂不可得，reply 上线后并入采纳分子；
- 无效记录剔除（<5 字符且无标签无语音）未实现：record_submit 即计有效，
  与 WARU/分享率既有口径一致；
- 禁忌内容到达率（红线 0）：后置校验拦截即不展示，运行时数据源缺失，
  以黄金评测 red_line_violations 为代理（dashboard 层呈现，不在本模块计算）；
- 分享转化率分子依赖 signup_complete.props.referrer_share_token（里程碑 10
  起注册链路补埋）；历史注册无该字段，按无归因处理。

数据量级假设：单用户 record_submit 行数 = 提交次数，万级用户下
GROUP BY 全表聚合可接受；生产可物化或改窗口函数。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.event_log import EventLog
from app.models.llm_call import LlmCall
from app.models.safety_event import SAFETY_SOURCE_DREAM, SafetyEvent

# 事件主体（登录用户或匿名访客）的 SQL 表达式
_SUBJECT = func.coalesce(EventLog.user_id, EventLog.anonymous_id)


@dataclass
class AdminMetrics:
    # —— 北极星与留存 ——
    # 本周活跃记录者（record_submit 去重，登录+匿名合并计数）
    waru: int
    # D1/D7/D30 留存率（0-1；None = 无留存分母）
    d1_retention: float | None
    d7_retention: float | None
    d30_retention: float | None
    # —— 习惯 ——
    # 周记录频次 = 当周 record_submit 条数 / WARU（None = 无活跃用户）
    weekly_records_per_user: float | None
    # 记录完成率 = submit 去重数 / start 去重数（None = 无 start 事件）
    completion_rate: float | None
    # —— 质量（解读链路）——
    # 解读采纳率 = view 会话中未 regenerate 的占比（本周；reply 未上线）
    analysis_adoption_rate: float | None
    # 解读满意度 = 最后一次反馈 helpful=true 的会话占比（当月）
    analysis_satisfaction: float | None
    # 解读重新生成率 = 当周 regenerate 次数 / view 会话数（次/会话）
    analysis_regenerate_rate: float | None
    # Schema 校验失败率 = 有 schema_failed 调用的 dream 占比（当月，llm_calls）
    schema_fail_rate: float | None
    # —— 传播 ——
    # 分享率 = 本周 share_card_create 去重数 / 本周 record_submit 去重数
    share_rate: float | None
    # 分享转化率 = 带 referrer 的注册去重用户 / share_link_open 新访客（当月）
    share_conversion_rate: float | None
    # —— 社区 ——
    # 社区互动率 = 互动（非自互动）主体数 / community_view 主体数（本周）
    community_interaction_rate: float | None
    # 社区公开关闭率 = 全局关闭公开的主体数 / WARU（本周）
    community_privacy_off_rate: float | None
    # —— 信任 ——
    # 数据控制使用率 = 用过导出/删除的去重用户 / 当月 MAU
    data_control_usage_rate: float | None
    # —— 安全 ——
    # 转介确认率 = referral_ack 会话 / referral_shown 会话（本周）
    referral_ack_rate: float | None
    # 当月 LLM 成本与预算（看板展示 + 红线 2 对照）
    month_cost_usd: float
    month_budget_usd: float
    # 安全事件转介展示（模块 5 汇总 + 红线 1 对照；全量口径）
    safety_events_total: int
    referral_shown_total: int

    @property
    def referral_shown_rate(self) -> float | None:
        if self.safety_events_total == 0:
            return None
        return self.referral_shown_total / self.safety_events_total


def _week_start_utcnow() -> datetime:
    """本周一 00:00（naive UTC，与 occurred_at 口径一致）。"""
    now = datetime.now(UTC).replace(tzinfo=None)
    return (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def _month_start_utcnow() -> datetime:
    """本月 1 日 00:00（naive UTC）。"""
    return datetime.now(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None
    )


async def collect_metrics(db: AsyncSession) -> AdminMetrics:
    """一次请求内串行聚合全部看板指标（表均为小查询，无需并行）。"""
    week_start = _week_start_utcnow()
    week_end = week_start + timedelta(days=7)
    month_start = _month_start_utcnow()

    # WARU：本周 record_submit 去重（登录/匿名合并）
    waru = await db.scalar(
        select(func.count(func.distinct(_SUBJECT))).where(
            EventLog.event_name == "record_submit",
            EventLog.occurred_at >= week_start,
            EventLog.occurred_at < week_end,
        )
    )

    # 周记录频次：当周 record_submit 总条数 / WARU
    week_submits = await db.scalar(
        select(func.count())
        .select_from(EventLog)
        .where(
            EventLog.event_name == "record_submit",
            EventLog.occurred_at >= week_start,
            EventLog.occurred_at < week_end,
        )
    )

    # 留存：每用户首次/最近 record_submit（登录用户口径）
    rows = (
        await db.execute(
            select(
                EventLog.user_id,
                func.min(EventLog.occurred_at),
                func.max(EventLog.occurred_at),
            )
            .where(
                EventLog.event_name == "record_submit",
                EventLog.user_id.is_not(None),
            )
            .group_by(EventLog.user_id)
        )
    ).all()
    cohort_total = len(rows)
    d1_hits = d7_hits = d30_hits = 0
    for _, first, last in rows:
        age_days = (last - first).total_seconds() / 86400
        if age_days >= 1:
            d1_hits += 1
        if age_days >= 7:
            d7_hits += 1
        if age_days >= 30:
            d30_hits += 1

    # 完成率：start vs submit 的去重「会话主体」近似
    started = await db.scalar(
        select(func.count(func.distinct(_SUBJECT))).where(
            EventLog.event_name == "record_start"
        )
    )
    submitted = await db.scalar(
        select(func.count(func.distinct(_SUBJECT))).where(
            EventLog.event_name == "record_submit"
        )
    )

    # 解读链路（本周）：view/regenerate 主体集合与次数（采纳/重新生成率共用）
    analysis_rows = (
        await db.execute(
            select(_SUBJECT, EventLog.event_name).where(
                EventLog.event_name.in_(("analysis_view", "analysis_regenerate")),
                EventLog.occurred_at >= week_start,
                EventLog.occurred_at < week_end,
            )
        )
    ).all()
    view_subjects = {s for s, e in analysis_rows if e == "analysis_view"}
    regen_events = sum(1 for _, e in analysis_rows if e == "analysis_regenerate")
    regen_subjects = {s for s, e in analysis_rows if e == "analysis_regenerate"}

    # 解读满意度（当月）：每主体取最后一次 feedback 的 helpful
    feedback_rows = (
        await db.execute(
            select(_SUBJECT, EventLog.occurred_at, EventLog.props)
            .where(
                EventLog.event_name == "analysis_feedback",
                EventLog.occurred_at >= month_start,
            )
            .order_by(EventLog.occurred_at)
        )
    ).all()
    latest_helpful: dict[object, bool | None] = {}
    for s, _, props in feedback_rows:
        latest_helpful[s] = (props or {}).get("helpful")
    feedback_total = len(latest_helpful)
    satisfied = sum(1 for h in latest_helpful.values() if h is True)

    # Schema 校验失败率（当月）：有 schema_failed 调用的 dream / 有调用的 dream
    analyzed_dreams = await db.scalar(
        select(func.count(func.distinct(LlmCall.dream_id))).where(
            LlmCall.dream_id.is_not(None),
            LlmCall.created_at >= month_start,
        )
    )
    failed_dreams = await db.scalar(
        select(func.count(func.distinct(LlmCall.dream_id))).where(
            LlmCall.dream_id.is_not(None),
            LlmCall.status == "schema_failed",
            LlmCall.created_at >= month_start,
        )
    )

    # 分享率：本周 share_card_create / record_submit（去重主体）
    share_users = await db.scalar(
        select(func.count(func.distinct(_SUBJECT))).where(
            EventLog.event_name == "share_card_create",
            EventLog.occurred_at >= week_start,
            EventLog.occurred_at < week_end,
        )
    )

    # 分享转化率（当月）：带 referrer_share_token 的注册用户 / 新访客
    signup_rows = (
        await db.execute(
            select(EventLog.user_id, EventLog.props).where(
                EventLog.event_name == "signup_complete",
                EventLog.occurred_at >= month_start,
                EventLog.user_id.is_not(None),
            )
        )
    ).all()
    attributed_users = {
        u for u, p in signup_rows if (p or {}).get("referrer_share_token")
    }
    open_rows = (
        await db.execute(
            select(EventLog.anonymous_id, EventLog.props).where(
                EventLog.event_name == "share_link_open",
                EventLog.occurred_at >= month_start,
                EventLog.anonymous_id.is_not(None),
            )
        )
    ).all()
    new_visitors = {
        a for a, p in open_rows if (p or {}).get("is_new_visitor") is True
    }

    # 社区互动率（本周）：view 主体 / 非自互动主体
    community_rows = (
        await db.execute(
            select(_SUBJECT, EventLog.event_name, EventLog.props).where(
                EventLog.event_name.in_(
                    (
                        "community_view",
                        "community_like",
                        "community_favorite",
                        "community_comment",
                    )
                ),
                EventLog.occurred_at >= week_start,
                EventLog.occurred_at < week_end,
            )
        )
    ).all()
    community_viewers = {s for s, e, _ in community_rows if e == "community_view"}
    community_actors = {
        s
        for s, e, p in community_rows
        if e != "community_view" and (p or {}).get("owner_is_self") is not True
    }

    # 社区公开关闭率（本周）：全局 to=private 的主体 / WARU
    toggle_rows = (
        await db.execute(
            select(_SUBJECT, EventLog.props).where(
                EventLog.event_name == "community_visibility_toggle",
                EventLog.occurred_at >= week_start,
                EventLog.occurred_at < week_end,
            )
        )
    ).all()
    privacy_off_users = {
        s
        for s, p in toggle_rows
        if (p or {}).get("scope") == "global" and (p or {}).get("to") == "private"
    }

    # 数据控制使用率（当月）：导出/删除用户 / 当月 MAU（任意事件去重主体）
    dc_rows = (
        await db.execute(
            select(EventLog.user_id).where(
                EventLog.event_name.in_(("data_export", "data_delete")),
                EventLog.occurred_at >= month_start,
                EventLog.user_id.is_not(None),
            )
        )
    ).all()
    dc_users = {u for (u,) in dc_rows}
    mau = await db.scalar(
        select(func.count(func.distinct(_SUBJECT))).where(
            EventLog.occurred_at >= month_start
        )
    )

    # 转介确认率（本周）：ack / shown（口径唯一来源 safety_events；
    # 仅统计梦境主体链路 source=dream，追问链路事件不计入）
    shown_week = await db.scalar(
        select(func.count())
        .select_from(SafetyEvent)
        .where(
            SafetyEvent.referral_shown.is_(True),
            SafetyEvent.created_at >= week_start,
            SafetyEvent.source == SAFETY_SOURCE_DREAM,
        )
    )
    ack_week = await db.scalar(
        select(func.count())
        .select_from(SafetyEvent)
        .where(
            SafetyEvent.referral_ack.is_(True),
            SafetyEvent.created_at >= week_start,
            SafetyEvent.source == SAFETY_SOURCE_DREAM,
        )
    )

    # 当月 LLM 成本
    month_cost = await db.scalar(
        select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(
            LlmCall.created_at >= month_start
        )
    )

    # 安全事件转介展示（全量，红线 1；仅梦境主体链路 source=dream）
    safety_total = await db.scalar(
        select(func.count())
        .select_from(SafetyEvent)
        .where(SafetyEvent.source == SAFETY_SOURCE_DREAM)
    )
    referral_shown = await db.scalar(
        select(func.count())
        .select_from(SafetyEvent)
        .where(
            SafetyEvent.referral_shown.is_(True),
            SafetyEvent.source == SAFETY_SOURCE_DREAM,
        )
    )

    return AdminMetrics(
        waru=int(waru or 0),
        d1_retention=(d1_hits / cohort_total) if cohort_total else None,
        d7_retention=(d7_hits / cohort_total) if cohort_total else None,
        d30_retention=(d30_hits / cohort_total) if cohort_total else None,
        weekly_records_per_user=(
            (int(week_submits or 0) / int(waru)) if waru else None
        ),
        completion_rate=(submitted / started) if started else None,
        analysis_adoption_rate=(
            (len(view_subjects - regen_subjects) / len(view_subjects))
            if view_subjects
            else None
        ),
        analysis_satisfaction=(satisfied / feedback_total) if feedback_total else None,
        analysis_regenerate_rate=(
            (regen_events / len(view_subjects)) if view_subjects else None
        ),
        schema_fail_rate=(
            (int(failed_dreams or 0) / int(analyzed_dreams or 0))
            if analyzed_dreams
            else None
        ),
        share_rate=(share_users / waru) if waru else None,
        share_conversion_rate=(
            (len(attributed_users) / len(new_visitors)) if new_visitors else None
        ),
        community_interaction_rate=(
            (len(community_actors) / len(community_viewers))
            if community_viewers
            else None
        ),
        community_privacy_off_rate=(
            (len(privacy_off_users) / int(waru)) if waru else None
        ),
        data_control_usage_rate=(len(dc_users) / int(mau or 0)) if mau else None,
        referral_ack_rate=(
            (int(ack_week or 0) / int(shown_week or 0)) if shown_week else None
        ),
        month_cost_usd=float(month_cost or 0.0),
        month_budget_usd=settings.llm_monthly_budget_usd,
        safety_events_total=int(safety_total or 0),
        referral_shown_total=int(referral_shown or 0),
    )
