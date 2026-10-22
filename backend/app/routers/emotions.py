"""情绪路由：我的常用情绪（需登录），供记录第 1 步情绪按钮排序。"""

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models import Dream, User
from app.routers.auth import get_current_user
from app.schemas.emotion import MyEmotionsOut

router = APIRouter(prefix="/api/v1/emotions", tags=["emotions"])


@router.get("/mine", response_model=MyEmotionsOut)
async def get_my_emotions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MyEmotionsOut:
    """当前用户用过的情绪（按使用频次降序、同频次按最近使用时间降序）。

    只返回用过的情绪；未用过的由前端按兜底顺序补齐（见 types 的 EMOTIONS）。
    """
    usage = func.count(Dream.id)
    last_used = func.max(Dream.occurred_at)
    rows = (
        await db.execute(
            select(Dream.emotion_primary)
            .where(Dream.user_id == current_user.id, Dream.deleted_at.is_(None))
            .group_by(Dream.emotion_primary)
            .order_by(usage.desc(), last_used.desc())
        )
    ).all()
    return MyEmotionsOut(emotions=[emotion.value for (emotion,) in rows])
