"""标签路由：预置标签库查询 + 关键词推荐（无需登录）+ 我的常用关键词（需登录）。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models import Dream, DreamTag, Tag, User
from app.routers.auth import get_current_user
from app.schemas.tag import MyTagsOut, PresetTagOut, PresetTagsOut, TagSuggestIn, TagSuggestOut
from app.services.tagging import match_tags

router = APIRouter(prefix="/api/v1/tags", tags=["tags"])

# 推荐结果上限
SUGGEST_LIMIT = 20

# 「我的常用关键词」默认返回上限
MY_TAGS_LIMIT = 20


@router.get("/preset", response_model=PresetTagsOut)
async def get_preset_tags(db: AsyncSession = Depends(get_db)) -> PresetTagsOut:
    """预置标签（按 category 分组、组内按使用频次降序；种子由应用启动时幂等写入）。

    频次取全站维度（该端点无需登录，无法按个人统计）：统计未删除梦境对该标签的引用数；
    全站都没使用时频次为 0，退化为组内字母序，与旧行为一致。
    """
    usage = func.count(Dream.id)
    rows = (
        await db.execute(
            select(Tag.name, Tag.category)
            .outerjoin(DreamTag, DreamTag.tag_id == Tag.id)
            .outerjoin(Dream, and_(Dream.id == DreamTag.dream_id, Dream.deleted_at.is_(None)))
            .where(Tag.is_preset.is_(True))
            .group_by(Tag.id, Tag.name, Tag.category)
            .order_by(Tag.category, usage.desc(), Tag.name)
        )
    ).all()
    return PresetTagsOut(
        tags=[PresetTagOut(name=name, category=category) for name, category in rows]
    )


@router.get("/mine", response_model=MyTagsOut)
async def get_my_tags(
    limit: int = Query(default=MY_TAGS_LIMIT, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MyTagsOut:
    """当前用户常用的关键词（含自定义词）：按使用频次降序、最近使用时间降序。"""
    usage = func.count(DreamTag.dream_id)
    last_used = func.max(Dream.occurred_at)
    rows = (
        await db.execute(
            select(Tag.name)
            .join(DreamTag, DreamTag.tag_id == Tag.id)
            .join(Dream, Dream.id == DreamTag.dream_id)
            .where(Dream.user_id == current_user.id, Dream.deleted_at.is_(None))
            .group_by(Tag.id, Tag.name)
            .order_by(usage.desc(), last_used.desc())
            .limit(limit)
        )
    ).all()
    return MyTagsOut(tags=[name for (name,) in rows])


@router.post("/suggest", response_model=TagSuggestOut)
async def suggest_tags(payload: TagSuggestIn, db: AsyncSession = Depends(get_db)) -> TagSuggestOut:
    """按文本词边界推荐预置标签（dev 规则匹配；生产换小模型，接口不变）。"""
    preset_names = list(
        (await db.scalars(select(Tag.name).where(Tag.is_preset.is_(True)))).all()
    )
    matched = match_tags(payload.text, preset_names)
    return TagSuggestOut(tags=matched[:SUGGEST_LIMIT])
