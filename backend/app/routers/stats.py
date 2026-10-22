"""统计路由（里程碑 8）：情绪热力图。

- GET /api/v1/stats/emotion-heatmap?months=3：按 users.timezone 把 occurred_at
  归到自然日聚合（count / avg_intensity / max_intensity / dominant_emotion），
  供日历热力图渲染（文档「一、7」：按日期 × 情绪强度渲染）；
- GET /api/v1/stats/heatmap/{day}：下钻某自然日的本人梦境列表。
"""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import to_naive_utc
from app.db.session import get_db
from app.models import Dream, User
from app.routers.auth import get_current_user
from app.schemas.dream import DreamOut
from app.schemas.share import HeatmapDay, HeatmapDayDetailOut, HeatmapOut

router = APIRouter(prefix="/api/v1/stats", tags=["stats"])


def _resolve_tz(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("UTC")


def _local_date(occurred_at: datetime, tz: ZoneInfo):
    """occurred_at（naive UTC）→ 用户时区自然日。"""
    return occurred_at.replace(tzinfo=UTC).astimezone(tz).date()


@router.get("/emotion-heatmap", response_model=HeatmapOut)
async def emotion_heatmap(
    months: int = Query(default=3, ge=1, le=12),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HeatmapOut:
    """近 N 个月的情绪热力图（按用户时区自然日聚合）。"""
    tz = _resolve_tz(current_user.timezone)
    now_local = datetime.now(tz)
    end_date = now_local.date()
    start_date = end_date - timedelta(days=30 * months)
    start_utc = to_naive_utc(datetime(start_date.year, start_date.month, start_date.day, tzinfo=tz))

    rows = (
        await db.scalars(
            select(Dream).where(
                Dream.user_id == current_user.id,
                Dream.deleted_at.is_(None),
                Dream.occurred_at >= start_utc,
            )
        )
    ).all()

    buckets: dict = {}
    for dream in rows:
        day = _local_date(dream.occurred_at, tz)
        bucket = buckets.setdefault(
            day, {"count": 0, "intensities": [], "emotions": Counter(), "max": 0}
        )
        bucket["count"] += 1
        bucket["intensities"].append(dream.emotion_intensity)
        bucket["max"] = max(bucket["max"], dream.emotion_intensity)
        bucket["emotions"][dream.emotion_primary.value] += 1

    days = [
        HeatmapDay(
            date=day,
            count=bucket["count"],
            avg_intensity=round(sum(bucket["intensities"]) / bucket["count"], 1),
            max_intensity=bucket["max"],
            # 并列时取先出现者（Counter 保序），保证同数据稳定输出
            dominant_emotion=bucket["emotions"].most_common(1)[0][0]
            if bucket["emotions"]
            else None,
        )
        for day, bucket in sorted(buckets.items())
    ]
    return HeatmapOut(
        timezone=current_user.timezone,
        start_date=start_date,
        end_date=end_date,
        days=days,
    )


@router.get("/heatmap/{day}", response_model=HeatmapDayDetailOut)
async def heatmap_day_detail(
    day: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HeatmapDayDetailOut:
    """下钻某自然日（用户时区）的本人梦境列表。"""
    tz = _resolve_tz(current_user.timezone)
    day_start_local = datetime(day.year, day.month, day.day, tzinfo=tz)
    start_utc = to_naive_utc(day_start_local)
    end_utc = to_naive_utc(day_start_local + timedelta(days=1))

    rows = (
        await db.scalars(
            select(Dream).where(
                Dream.user_id == current_user.id,
                Dream.deleted_at.is_(None),
                Dream.occurred_at >= start_utc,
                Dream.occurred_at < end_utc,
            )
        )
    ).all()

    return HeatmapDayDetailOut(
        date=day,
        total=len(rows),
        dreams=[DreamOut.model_validate(d) for d in rows],
    )
