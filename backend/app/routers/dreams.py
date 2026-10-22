"""梦境记录路由（里程碑 4 记录链路 + 里程碑 5 安全护栏集成）。

- POST /api/v1/dreams：创建 + PII/安全检测 + 服务端权威埋点 record_submit + 后台标签抽取；
- GET /api/v1/dreams：分页列表（created_at 倒序）；
- GET/PATCH/DELETE /api/v1/dreams/{id}：详情 / 局部更新 / 软删除；
- 安全链路（文档「四、5」）：L2 → is_high_risk + 强制私有 + safety_events 落库；
  PII 命中 → 强制私有（生命周期联动规则 1：编辑公开梦境必须重跑检测）；
- 所有权隔离：非本人资源一律 404（不泄露存在性）。
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import record_event
from app.db.base import to_naive_utc, utc_now
from app.db.session import get_db
from app.models import Dream, DreamFragment, DreamTag, FragmentTag, SafetyEvent, Tag, User
from app.models.dream import DreamVisibility, RecordSource
from app.models.safety_event import SAFETY_SOURCE_DREAM
from app.routers.auth import get_current_user
from app.schemas.dream import (
    DreamCreate,
    DreamListOut,
    DreamOut,
    DreamUpdate,
    FragmentIn,
    build_summary,
)
from app.services.safety.guardrail import SafetyLevel, detect_safety
from app.services.safety.pii import detect_pii
from app.tasks.runner import run_in_background

router = APIRouter(prefix="/api/v1/dreams", tags=["dreams"])


async def _get_owned_dream(
    dream_id: uuid.UUID, user: User, db: AsyncSession
) -> Dream:
    """加载本人未删除的梦境；否则 404（不区分不存在与他人资源）。"""
    dream = await db.scalar(
        select(Dream).where(
            Dream.id == dream_id,
            Dream.user_id == user.id,
            Dream.deleted_at.is_(None),
        )
    )
    if dream is None:
        raise HTTPException(status_code=404, detail="dream_not_found")
    return dream


async def _resolve_tags(db: AsyncSession, names: list[str]) -> list[Tag]:
    """按名称解析/创建标签（库中没有的按自定义标签落库），返回与 names 同序的 Tag 列表。"""
    if not names:
        return []
    rows = (await db.scalars(select(Tag).where(Tag.name.in_(names)))).all()
    by_name = {t.name: t for t in rows}
    for name in names:
        if name not in by_name:
            tag = Tag(name=name, category="custom", is_preset=False)
            db.add(tag)
            by_name[name] = tag
    await db.flush()
    return [by_name[name] for name in names]


def _combined_text(content: str, fragment_texts: list[str]) -> str:
    """安全/PII 检测统一文本：正文 + 各片段短文本（片段同样要过安全链路）。"""
    parts = [content, *fragment_texts]
    return "\n".join(p for p in parts if p and p.strip())


async def _persist_fragments(
    db: AsyncSession, dream_id: uuid.UUID, fragments: list[FragmentIn]
) -> None:
    """落库片段 + 关键词关联；position 按列表顺序。

    对新建 ORM 对象赋值 selectin relationship 会触发同步懒加载（MissingGreenlet），
    因此片段与关键词一律走显式关联表 / 外键写入，不触碰 relationship 属性。
    """
    for position, frag in enumerate(fragments):
        row = DreamFragment(dream_id=dream_id, text=frag.text, position=position)
        db.add(row)
        await db.flush()  # 取回片段 id 供关联表使用
        for tag in await _resolve_tags(db, frag.keywords):
            db.add(FragmentTag(fragment_id=row.id, tag_id=tag.id))


async def _replace_fragments(
    db: AsyncSession, dream_id: uuid.UUID, fragments: list[FragmentIn]
) -> None:
    """全量替换片段：先清旧片段（连同关键词关联），再插入新片段。"""
    old_ids = (
        await db.scalars(select(DreamFragment.id).where(DreamFragment.dream_id == dream_id))
    ).all()
    if old_ids:
        await db.execute(delete(FragmentTag).where(FragmentTag.fragment_id.in_(old_ids)))
    await db.execute(delete(DreamFragment).where(DreamFragment.dream_id == dream_id))
    await _persist_fragments(db, dream_id, fragments)


@router.post("", response_model=DreamOut, status_code=201)
async def create_dream(
    payload: DreamCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DreamOut:
    """创建梦境记录：正文、标签、片段不可同时为空；PII/L2 检测后写 record_submit 埋点。"""
    if not payload.content.strip() and not payload.tags and not payload.fragments:
        raise HTTPException(status_code=422, detail="record_too_short")

    fragment_texts = [f.text for f in payload.fragments]
    # 安全护栏（文档「四、5」）：L2 → is_high_risk + 强制私有 + safety_events；
    # PII 命中 → 强制私有；L1/L0 无可见性副作用；片段文本一并参与检测
    check_text = _combined_text(payload.content, fragment_texts)
    verdict = await detect_safety(check_text)
    pii_hits = await detect_pii(check_text)
    is_high_risk = verdict.level is SafetyLevel.L2
    # 里程碑 7：未显式指定可见性时按用户全局默认解析（community_default_public）
    requested_visibility = payload.visibility if payload.visibility is not None else (
        DreamVisibility.community
        if current_user.community_default_public
        else DreamVisibility.private
    )
    visibility = (
        DreamVisibility.private
        if is_high_risk or pii_hits
        else requested_visibility
    )

    dream = Dream(
        user_id=current_user.id,
        title=payload.title,
        content=payload.content,
        summary_blurred=build_summary(payload.content, payload.tags, fragment_texts),
        emotion_primary=payload.emotion_primary,
        emotion_intensity=payload.emotion_intensity,
        occurred_at=to_naive_utc(payload.occurred_at or utc_now()),
        source=payload.source,
        visibility=visibility,
        is_high_risk=is_high_risk,
    )
    db.add(dream)
    await db.flush()
    if is_high_risk:
        # 转介展示率/确认率权威数据源（文档「五、4」指标口径）
        db.add(
            SafetyEvent(
                dream_id=dream.id,
                flag_type=verdict.flag_type,
                source=SAFETY_SOURCE_DREAM,
            )
        )
    # 对新建 ORM 对象赋值 selectin relationship 会触发同步懒加载（MissingGreenlet），
    # 因此一律走显式关联表插入，不触碰 relationship 属性。
    tag_objs = await _resolve_tags(db, payload.tags)
    for tag in tag_objs:
        db.add(DreamTag(dream_id=dream.id, tag_id=tag.id))
    # 片段 + 关键词（碎片化记录）
    await _persist_fragments(db, dream.id, payload.fragments)

    # 服务端权威埋点（duration_ms 由客户端 SDK 记录，不经服务端）
    await record_event(
        db,
        "record_submit",
        user_id=current_user.id,
        props={
            "dream_id": str(dream.id),
            "emotion_primary": payload.emotion_primary.value,
            "emotion_intensity": payload.emotion_intensity,
            "has_voice": payload.source is RecordSource.voice,
            "source": payload.source.value,
        },
    )
    await db.commit()

    # 提交后重查（populate_existing 刷新 relationship），保证 tags 稳定加载
    dream = await db.scalar(
        select(Dream).where(Dream.id == dream.id).execution_options(populate_existing=True)
    )
    run_in_background(background_tasks, "extract_dream_tags", dream_id=dream.id)  # type: ignore[arg-type]
    run_in_background(background_tasks, "sanitize_dream", dream_id=dream.id)  # type: ignore[arg-type]
    run_in_background(background_tasks, "embed_dream", dream_id=dream.id)  # type: ignore[arg-type]
    return DreamOut.model_validate(dream)


@router.get("", response_model=DreamListOut)
async def list_dreams(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DreamListOut:
    """本人梦境分页列表（created_at 倒序，软删除不出现）。"""
    conditions = (Dream.user_id == current_user.id, Dream.deleted_at.is_(None))
    total = await db.scalar(select(func.count()).select_from(Dream).where(*conditions))
    rows = (
        await db.scalars(
            select(Dream)
            .where(*conditions)
            .order_by(Dream.created_at.desc(), Dream.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return DreamListOut(
        items=[DreamOut.model_validate(d) for d in rows],
        total=total or 0,
        page=page,
        page_size=page_size,
    )


@router.get("/{dream_id}", response_model=DreamOut)
async def get_dream(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DreamOut:
    """梦境详情（仅本人）。"""
    dream = await _get_owned_dream(dream_id, current_user, db)
    return DreamOut.model_validate(dream)


@router.patch("/{dream_id}", response_model=DreamOut)
async def update_dream(
    dream_id: uuid.UUID,
    payload: DreamUpdate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DreamOut:
    """局部更新；tags 提供时全量替换；内容/标签变化后重生成摘要并重跑后台抽取。"""
    dream = await _get_owned_dream(dream_id, current_user, db)
    data = payload.model_dump(exclude_unset=True)
    old_visibility = dream.visibility

    if "title" in data:
        dream.title = data["title"]
    if "content" in data:
        dream.content = data["content"]
    if "emotion_primary" in data:
        dream.emotion_primary = data["emotion_primary"]
    if "emotion_intensity" in data:
        dream.emotion_intensity = data["emotion_intensity"]
    if "occurred_at" in data:
        dream.occurred_at = to_naive_utc(data["occurred_at"])
    if "visibility" in data:
        # 里程碑 7：高风险梦境的公开请求强制降级 private（粘性规则）
        if data["visibility"] is DreamVisibility.community and dream.is_high_risk:
            data["visibility"] = DreamVisibility.private
        dream.visibility = data["visibility"]

    tags_changed = "tags" in data
    fragments_changed = "fragments" in data

    # 片段全量替换（先落新片段，安全检测才能覆盖到新文本）
    new_fragment_texts: list[str] | None = None
    if fragments_changed:
        await _replace_fragments(db, dream.id, payload.fragments or [])
        new_fragment_texts = [f.text for f in (payload.fragments or [])]

    if "content" in data or fragments_changed:
        # 生命周期联动规则 1：编辑（含已公开）梦境必须重跑 PII/安全检测（正文 + 片段）；
        # L2 → is_high_risk 置位（粘性，不随编辑清除）+ 首次落 safety_events；
        # PII 命中或 L2 → 强制降级 private
        check_text = _combined_text(
            dream.content,
            new_fragment_texts if fragments_changed else [f.text for f in dream.fragments],
        )
        verdict = await detect_safety(check_text)
        pii_hits = await detect_pii(check_text)
        if verdict.level is SafetyLevel.L2:
            if not dream.is_high_risk:
                dream.is_high_risk = True
                db.add(
                    SafetyEvent(
                        dream_id=dream.id,
                        flag_type=verdict.flag_type,
                        source=SAFETY_SOURCE_DREAM,
                    )
                )
            dream.visibility = DreamVisibility.private
        elif pii_hits:
            dream.visibility = DreamVisibility.private

    new_tag_names: list[str] | None = None
    if tags_changed:
        # core 级替换关联表（避免 relationship 赋值触发同步懒加载），identity map 中的
        # dream.tags 因此会过期，摘要改用 new_tag_names，最终响应走 populate_existing 重查。
        await db.execute(delete(DreamTag).where(DreamTag.dream_id == dream.id))
        tag_objs = await _resolve_tags(db, data["tags"])
        for tag in tag_objs:
            db.add(DreamTag(dream_id=dream.id, tag_id=tag.id))
        new_tag_names = [t.name for t in tag_objs]
    if "content" in data or tags_changed or fragments_changed:
        summary_names = new_tag_names if tags_changed else [t.name for t in dream.tags]
        summary_frags = (
            new_fragment_texts if fragments_changed else [f.text for f in dream.fragments]
        )
        dream.summary_blurred = build_summary(dream.content, summary_names, summary_frags)

    # 服务端权威埋点：编辑保存（content_changed = 正文/片段是否变动，用于区分是否需重解读）
    await record_event(
        db,
        "dream_edit",
        user_id=current_user.id,
        props={
            "dream_id": str(dream.id),
            "content_changed": "content" in data or fragments_changed,
            "tags_changed": tags_changed,
        },
    )

    # 里程碑 7：可见性实际变化时埋点（scope=single；to 为最终落定值，
    # 含内容编辑触发 PII/L2 强制降级的场景）
    if "visibility" in data and dream.visibility is not old_visibility:
        await record_event(
            db,
            "community_visibility_toggle",
            user_id=current_user.id,
            props={"scope": "single", "to": dream.visibility.value},
        )

    await db.commit()
    dream = await db.scalar(
        select(Dream).where(Dream.id == dream.id).execution_options(populate_existing=True)
    )
    if tags_changed or "content" in data or fragments_changed:
        run_in_background(background_tasks, "extract_dream_tags", dream_id=dream.id)  # type: ignore[arg-type]
    # PII 第二道兜底：标题/摘要复核掩码（历史数据与规则演化场景）
    run_in_background(background_tasks, "sanitize_dream", dream_id=dream.id)  # type: ignore[arg-type]
    if "content" in data or fragments_changed:
        # 内容/片段变化 → 重新嵌入（RAG 检索口径与正文保持一致）
        run_in_background(background_tasks, "embed_dream", dream_id=dream.id)  # type: ignore[arg-type]
    return DreamOut.model_validate(dream)


@router.delete("/{dream_id}", status_code=204)
async def delete_dream(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """软删除：30 天内可恢复（恢复入口属后续里程碑），查询一律过滤。"""
    dream = await _get_owned_dream(dream_id, current_user, db)
    dream.deleted_at = utc_now()
    await db.commit()
