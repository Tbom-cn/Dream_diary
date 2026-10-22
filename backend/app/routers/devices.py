"""设备推送令牌路由（iOS / Android 远程推送的登记与注销）。

- POST /api/v1/devices/push-token：登记本机 Expo Push Token（幂等 upsert，
  同 token 归属改判到当前用户，保证换账号登录后推送不串号）；
- DELETE /api/v1/devices/push-token?token=...：注销本机令牌（仅删本人名下记录）。

两个端点均需 Bearer 鉴权；失败静默（客户端侧也不会因为推送登记失败阻塞主流程）。
"""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models import DevicePushToken, User
from app.routers.auth import get_current_user
from app.schemas.device import PushTokenRegisterIn, PushTokenRegisterOut

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


@router.post("/push-token", response_model=PushTokenRegisterOut)
async def register_push_token(
    payload: PushTokenRegisterIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PushTokenRegisterOut:
    """登记推送令牌：按 token 幂等 upsert（新建 registered / 更新 updated）。"""
    existing = await db.scalar(
        select(DevicePushToken).where(DevicePushToken.token == payload.token)
    )
    if existing is None:
        db.add(
            DevicePushToken(
                user_id=current_user.id,
                token=payload.token,
                platform=payload.platform,
                device_id=payload.device_id,
                app_version=payload.app_version,
            )
        )
        status = "registered"
    else:
        # 同一设备换账号登录时改判归属，并刷新平台 / 版本等元信息
        existing.user_id = current_user.id
        existing.platform = payload.platform
        existing.device_id = payload.device_id
        existing.app_version = payload.app_version
        status = "updated"
    await db.commit()
    return PushTokenRegisterOut(status=status)


@router.delete("/push-token", status_code=204)
async def unregister_push_token(
    token: str = Query(min_length=1, max_length=255),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """注销推送令牌：仅删除当前用户名下的该 token（他人记录不动）。"""
    await db.execute(
        delete(DevicePushToken).where(
            DevicePushToken.token == token,
            DevicePushToken.user_id == current_user.id,
        )
    )
    await db.commit()
    return Response(status_code=204)
