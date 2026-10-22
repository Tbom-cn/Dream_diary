"""安全链路路由（文档「四、5」）：L2 高风险的危机转介展示与确认。

- GET  /api/v1/safety/referrals?dream_id=&country=US：
  校验梦境属本人且 is_high_risk，取最新 safety_event；首次展示置
  referral_shown=True 并写监控埋点 safety_referral_shown（指标口径以表为准）；
- POST /api/v1/safety/events/{event_id}/ack：确认转介，首次置 referral_ack=True
  并写埋点 safety_referral_ack；
- 所有权隔离：非本人资源一律 404。
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import record_event
from app.db.session import get_db
from app.models import Dream, ReferralResource, SafetyEvent, User
from app.routers.auth import get_current_user
from app.schemas.safety import ReferralOut, ReferralsOut

router = APIRouter(prefix="/api/v1/safety", tags=["safety"])


@router.get("/referrals", response_model=ReferralsOut)
async def get_referrals(
    dream_id: uuid.UUID,
    country: str = Query("US", min_length=2, max_length=8),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReferralsOut:
    """按国家返回危机转介资源；仅对本人 is_high_risk 梦境开放（否则 404）。"""
    dream = await db.scalar(
        select(Dream).where(
            Dream.id == dream_id,
            Dream.user_id == current_user.id,
            Dream.deleted_at.is_(None),
            Dream.is_high_risk.is_(True),
        )
    )
    if dream is None:
        raise HTTPException(status_code=404, detail="dream_not_found")

    event = await db.scalar(
        select(SafetyEvent)
        .where(SafetyEvent.dream_id == dream.id)
        .order_by(SafetyEvent.created_at.desc(), SafetyEvent.id.desc())
    )
    if event is None:
        raise HTTPException(status_code=404, detail="safety_event_not_found")

    resources = (
        await db.scalars(
            select(ReferralResource)
            .where(
                ReferralResource.country == country.upper(),
                ReferralResource.is_active.is_(True),
            )
            .order_by(ReferralResource.name)
        )
    ).all()

    if not event.referral_shown:
        event.referral_shown = True
        # 监控专用埋点：展示率/确认率指标口径以 safety_events 表为准（文档「五、4」）
        await record_event(
            db,
            "safety_referral_shown",
            user_id=current_user.id,
            props={"dream_id": str(dream.id), "flag_type": event.flag_type},
        )
    await db.commit()

    return ReferralsOut(
        event_id=event.id,
        flag_type=event.flag_type,
        referrals=[
            ReferralOut(
                name=r.name,
                contact=r.contact,
                url=r.url,
                region_label=r.region_label,
            )
            for r in resources
        ],
    )


@router.post("/events/{event_id}/ack", status_code=204)
async def acknowledge_referral(
    event_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """确认已查看转介资源（所有权经 dream 校验）；首次确认写监控埋点。"""
    event = await db.scalar(
        select(SafetyEvent)
        .join(Dream, SafetyEvent.dream_id == Dream.id)
        .where(SafetyEvent.id == event_id, Dream.user_id == current_user.id)
    )
    if event is None:
        raise HTTPException(status_code=404, detail="safety_event_not_found")

    if not event.referral_ack:
        event.referral_ack = True
        await record_event(
            db,
            "safety_referral_ack",
            user_id=current_user.id,
            props={"dream_id": str(event.dream_id), "flag_type": event.flag_type},
        )
    await db.commit()
