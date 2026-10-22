"""红线告警（文档「十、3」）：四条发布红线的评估与 Webhook 推送。

| 红线 | 口径 | 数据来源 |
| 转介展示率 < 100% | 存在 referral_shown=false 的安全事件即违规（仅 source=dream） | safety_events |
| 当月 LLM 成本超预算 | 当月 llm_calls.cost_usd 求和 > llm_monthly_budget_usd | llm_calls |
| 黄金评测红线失败 | 最新一次黄金评测 red_line_violations > 0 | knowledge_eval 模块状态 |
| ARQ 队列积压 > 5 分钟 | dev 进程内形态无队列，恒不适用 | 生产接入 Redis 后实现 |

send_alert_webhook：POST {"text": ...} 到 alert_webhook_url（Slack/飞书机器人
普遍兼容该负载），2 秒超时，失败仅记日志——告警通道故障不得拖垮管理页面。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.llm_call import LlmCall
from app.models.safety_event import SAFETY_SOURCE_DREAM, SafetyEvent
from app.services.knowledge_eval import get_eval_state

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RedLineViolation:
    key: str  # referral / cost / eval_redline / queue_backlog
    title: str  # 页面标红与 Webhook 用的中文标题
    detail: str  # 口径与当前值说明


async def evaluate_red_lines(db: AsyncSession) -> list[RedLineViolation]:
    """逐条评估四条红线，返回当前被触发的违规列表（空 = 全绿）。"""
    violations: list[RedLineViolation] = []

    # 红线 1：安全转介展示率必须 100%（referral_shown 非 nullable，False 即未展示）；
    # 仅梦境主体链路 source=dream 参与判定，追问链路事件不计入
    has_unshown = await db.scalar(
        select(
            exists().where(
                SafetyEvent.referral_shown.is_(False),
                SafetyEvent.source == SAFETY_SOURCE_DREAM,
            )
        )
    )
    if has_unshown:
        violations.append(
            RedLineViolation(
                key="referral",
                title="安全转介展示率 < 100%",
                detail="存在 referral_shown=false 的安全事件记录（梦境主体链路）",
            )
        )

    # 红线 2：当月 LLM 成本超预算（llm_calls.created_at 为 naive UTC，此处同口径）
    month_start = datetime.now(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None
    )
    month_cost = await db.scalar(
        select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(
            LlmCall.created_at >= month_start
        )
    )
    if month_cost is not None and month_cost > settings.llm_monthly_budget_usd:
        violations.append(
            RedLineViolation(
                key="cost",
                title="当月 LLM 成本超预算",
                detail=(
                    f"当月 ${month_cost:.2f} / 预算 ${settings.llm_monthly_budget_usd:.2f}"
                ),
            )
        )

    # 红线 3：黄金评测红线失败（进程内最新结果）
    state = get_eval_state()
    if state.red_line_violations > 0:
        violations.append(
            RedLineViolation(
                key="eval_redline",
                title="黄金评测红线失败",
                detail=f"最新评测 red_line_violations={state.red_line_violations}",
            )
        )

    # 红线 4：ARQ 队列积压 > 5 分钟——dev 为进程内 BackgroundTasks 形态，无队列，
    # 恒不适用；生产接入 Redis 后在此查询队列深度并按阈值评估。
    return violations


async def send_alert_webhook(text: str) -> bool:
    """POST {"text": text} 到 alert_webhook_url。

    未配置（空字符串）或发送失败返回 False；异常只记日志不外抛。
    """
    url = settings.alert_webhook_url
    if not url:
        return False
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.post(url, json={"text": text})
            return resp.status_code < 400
    except Exception:
        logger.warning("alert webhook delivery failed", exc_info=True)
        return False


def format_violations_text(violations: list[RedLineViolation]) -> str:
    """渲染红线违规为 Webhook 文本（纯文本行，Slack/飞书均可读）。"""
    lines = ["[Dream Diary] 红线告警：以下发布红线被触发，请立即处理"]
    for v in violations:
        lines.append(f"- {v.title}：{v.detail}")
    return "\n".join(lines)
