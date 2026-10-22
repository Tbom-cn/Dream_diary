"""账号与数据控制路由（文档「一、6」数据控制 +「五、4」data_export / data_delete）。

- GET /api/v1/account/export：全量个人数据导出（JSON 附件下载），服务端写
  data_export 事件（scope=all）；
- POST /api/v1/account/delete：账号注销（软删除），同一事务内完成：
  1) users.deleted_at 置位 → get_current_user / login 立即拒绝全部后续访问；
  2) 名下梦境全部强制私有（社区即时下架）；
  3) 分享卡片物理删除（公开落地页 404，即时下架）；
  4) 撤销全部 refresh 会话；
  5) 写 data_delete 事件（scope=account）；
  6) 发送账号注销确认邮件（中英双语，尽力而为、失败不影响注销）。
  数据保留 30 天冷静期（与梦境软删除同口径）：期间数据保留、邮箱保持占用（防冒名
  抢注）；超过冷静期后由 purge_expired_deleted_accounts 作业物理清除，邮箱随即释放。
"""

import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import Response
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import record_event
from app.core.language import normalize_language
from app.db.base import utc_now
from app.db.session import get_db
from app.models import (
    AnalysisFeedback,
    AnalysisMessage,
    AuthSession,
    Consent,
    Dream,
    DreamAnalysis,
    DreamVisibility,
    ShareCard,
    User,
)
from app.routers.auth import get_current_user
from app.schemas.auth import DisplayNameUpdateIn, MeOut, PreferencesIn, PreferencesOut
from app.services.analysis.schema import SCHEMA_VERSION
from app.tasks.runner import run_in_background

router = APIRouter(prefix="/api/v1/account", tags=["account"])


@router.get("/export")
async def export_my_data(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """导出本人全部数据：个人资料 + 同意记录 + 梦境（含标签/解读/追问/反馈）。"""
    dreams = (
        await db.scalars(
            select(Dream)
            .where(Dream.user_id == current_user.id, Dream.deleted_at.is_(None))
            .order_by(Dream.created_at.desc())
        )
    ).all()
    dream_ids = [d.id for d in dreams]

    analyses_by_dream: dict[uuid.UUID, list[dict]] = {}
    messages_by_analysis: dict[uuid.UUID, list[dict]] = {}
    feedbacks_by_analysis: dict[uuid.UUID, list[dict]] = {}
    if dream_ids:
        analyses = (
            await db.scalars(
                select(DreamAnalysis)
                .where(DreamAnalysis.dream_id.in_(dream_ids))
                .order_by(DreamAnalysis.created_at)
            )
        ).all()
        analysis_ids = [a.id for a in analyses]
        for a in analyses:
            analyses_by_dream.setdefault(a.dream_id, []).append(
                {
                    "id": str(a.id),
                    "version": a.version,
                    "is_current": a.is_current,
                    "status": a.status,
                    "schema_version": a.schema_version,
                    "payload": a.payload,
                    "model_used": a.model_used,
                    "prompt_version": a.prompt_version,
                    "lens_set": a.lens_set,
                    "language": a.language,
                    "created_at": a.created_at.isoformat(),
                }
            )
        if analysis_ids:
            messages = (
                await db.scalars(
                    select(AnalysisMessage)
                    .where(AnalysisMessage.analysis_id.in_(analysis_ids))
                    .order_by(AnalysisMessage.created_at)
                )
            ).all()
            for m in messages:
                messages_by_analysis.setdefault(m.analysis_id, []).append(
                    {
                        "role": m.role,
                        "content": m.content,
                        "safety_flag": m.safety_flag,
                        "created_at": m.created_at.isoformat(),
                    }
                )
            feedbacks = (
                await db.scalars(
                    select(AnalysisFeedback).where(
                        AnalysisFeedback.analysis_id.in_(analysis_ids)
                    )
                )
            ).all()
            for f in feedbacks:
                feedbacks_by_analysis.setdefault(f.analysis_id, []).append(
                    {
                        "helpful": f.helpful,
                        "reason_code": f.reason_code,
                        "created_at": f.created_at.isoformat(),
                    }
                )

    consents = (
        await db.scalars(select(Consent).where(Consent.user_id == current_user.id))
    ).all()

    export_payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "schema_version": SCHEMA_VERSION,
        "profile": {
            "id": str(current_user.id),
            "email": current_user.email,
            "status": current_user.status.value,
            "birth_year": current_user.birth_year,
            "country": current_user.country,
            "timezone": current_user.timezone,
            "language": current_user.language,
            "display_name": current_user.display_name,
            "anonymous_alias": current_user.anonymous_alias,
            "community_default_public": current_user.community_default_public,
            "created_at": current_user.created_at.isoformat(),
        },
        "consents": [
            {
                "consent_type": c.consent_type.value,
                "accepted": c.accepted,
                "accepted_at": c.accepted_at.isoformat(),
            }
            for c in consents
        ],
        "dreams": [
            {
                "id": str(d.id),
                "title": d.title,
                "content": d.content,
                "summary_blurred": d.summary_blurred,
                "emotion_primary": d.emotion_primary.value,
                "emotion_intensity": d.emotion_intensity,
                "occurred_at": d.occurred_at.isoformat(),
                "source": d.source.value,
                "visibility": d.visibility.value,
                "is_high_risk": d.is_high_risk,
                "tags": [t.name for t in d.tags],
                "fragments": [
                    {
                        "text": f.text,
                        "position": f.position,
                        "keywords": [k.name for k in f.keywords],
                    }
                    for f in d.fragments
                ],
                "created_at": d.created_at.isoformat(),
                "analyses": analyses_by_dream.get(d.id, []),
                "messages": [
                    msg
                    for a in analyses_by_dream.get(d.id, [])
                    for msg in messages_by_analysis.get(uuid.UUID(a["id"]), [])
                ],
                "feedbacks": [
                    fb
                    for a in analyses_by_dream.get(d.id, [])
                    for fb in feedbacks_by_analysis.get(uuid.UUID(a["id"]), [])
                ],
            }
            for d in dreams
        ],
    }

    await record_event(db, "data_export", user_id=current_user.id, props={"scope": "all"})
    await db.commit()

    filename = f"dream_diary_export_{current_user.id}.json"
    return Response(
        content=json.dumps(export_payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/delete", status_code=200)
async def delete_my_account(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """账号注销（软删除）：社区/分享即时下架 + 撤销会话 + data_delete 埋点 + 注销邮件。"""
    now = utc_now()

    # 1) 账号软删除：get_current_user / login 立即拒绝（后续请求全部失效）
    await db.execute(
        update(User).where(User.id == current_user.id).values(deleted_at=now, updated_at=now)
    )
    # 2) 社区即时下架：名下梦境全部强制私有（社区信息流一律过滤 private）
    await db.execute(
        update(Dream)
        .where(Dream.user_id == current_user.id)
        .values(visibility=DreamVisibility.private, updated_at=now)
    )
    # 3) 分享即时下架：卡片物理删除 → 公开落地页 /s/{token} 直接 404
    await db.execute(
        delete(ShareCard).where(
            ShareCard.dream_id.in_(select(Dream.id).where(Dream.user_id == current_user.id))
        )
    )
    # 4) 撤销全部 refresh 会话（access token 由 get_current_user 的 deleted_at 检查兜底）
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == current_user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await record_event(db, "data_delete", user_id=current_user.id, props={"scope": "account"})
    await db.commit()
    # 6) 注销确认邮件：尽力而为，失败仅记日志（在 db.commit 之后提交后台任务）
    run_in_background(background_tasks, "send_account_deleted_email", to_email=current_user.email)
    return {"status": "deleted", "deleted_at": now.isoformat()}


@router.patch("/preferences", response_model=PreferencesOut)
async def update_preferences(
    payload: PreferencesIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreferencesOut:
    """更新个人偏好：目前仅内容语言（外部输入统一经 normalize_language 归一化后落库）。"""
    current_user.language = normalize_language(payload.language)
    await db.commit()
    return PreferencesOut(language=current_user.language)


@router.patch("/display-name", response_model=MeOut)
async def update_display_name(
    payload: DisplayNameUpdateIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """更新社区展示名：1~20 字符，仅允许字母/数字/中文/下划线/连字符。"""
    current_user.display_name = payload.display_name
    await db.commit()
    return current_user
