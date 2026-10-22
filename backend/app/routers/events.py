"""事件埋点批量上报路由（里程碑 2，匿名允许）。"""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import record_event
from app.core.security import decode_token
from app.db.session import get_db
from app.models import User, UserStatus
from app.schemas.events import EventBatchIn, EventBatchOut

router = APIRouter(prefix="/api/v1/events", tags=["events"])

# auto_error=False：未带 Authorization 头时返回 None → 匿名上报
_oauth2_optional = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


@router.post("/batch", response_model=EventBatchOut, status_code=202)
async def batch_events(
    payload: EventBatchIn,
    db: AsyncSession = Depends(get_db),
    token: str | None = Depends(_oauth2_optional),
) -> EventBatchOut:
    """批量上报事件（单批最多 50 条，超限由 pydantic 返回 422）。

    - 未携带 token：匿名上报，以每条事件的 anonymous_id 作为去重身份；
    - 携带 token：必须是有效 access token（否则 401），事件绑定当前用户；
    - 单条事件名不在字典内：rejected 计数，不影响批内其他事件；
    - 命中 1 秒窗口去重：duplicated 计数。
    """
    user_id: uuid.UUID | None = None
    if token is not None:
        try:
            claims = decode_token(token, "access")
            user_id = uuid.UUID(claims.get("sub", ""))
        except Exception:
            raise HTTPException(status_code=401, detail="invalid_token")
        user = await db.get(User, user_id)
        if user is None or user.status is not UserStatus.active:
            raise HTTPException(status_code=401, detail="invalid_token")

    result = EventBatchOut()
    for item in payload.events:
        try:
            event = await record_event(
                db,
                item.event,
                user_id=user_id,
                anonymous_id=item.anonymous_id,
                props=item.props,
                occurred_at=item.occurred_at,
            )
        except ValueError:
            # 事件名不在 allowlist：计为 rejected，继续处理批内后续事件
            result.rejected += 1
            continue
        if event is None:
            result.duplicated += 1
        else:
            result.accepted += 1
    await db.commit()
    return result
