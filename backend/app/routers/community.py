"""社区路由（里程碑 7）。

- GET /feed：公开卡片信息流（latest / most_liked，可按标签筛选），过滤口径：
  visibility=community + 未删除 + 非高风险 + moderation visible + 作者非 banned；
  页内聚合点赞/收藏/评论计数、共鸣数（同情绪公开梦境独立作者数）与本人互动状态；
  展示时对当前页作者惰性分配/轮换匿名标识（30 天）；
- GET /cards/{id}：卡片详情 + 评论列表（仅 normal 状态，含作者匿名标识）；
- POST /cards/{id}/like|favorite：共鸣/收藏 toggle（唯一约束幂等），点赞/收藏时埋点；
- GET/POST /cards/{id}/comments：评论列表与发表；发表走 AI 双通道审核，
  命中 → pending_review（不公开展示）；
- POST /reports：举报（同举报人同目标去重 409）→ 落库 open → 后台 AI 复审任务处置；
- GET/PUT /settings：全局默认可见性（关闭时批量下架历史公开卡片）与展示名。

卡片字段严格遵循文档「三、3」：title / summary_blurred / 情绪+强度 / 标签 /
互动计数 / 匿名标识，不返回原文、解读全文与作者账号信息。

偏差说明（完整展示需求）：卡片详情（GET /cards/{id}）额外返回 content_blurred ——
对正文做 PII 掩码（redact_pii，与摘要同源规则）但不再截断的完整原文（正文为空时
回退片段拼接），供详情页完整展示长梦境；信息流列表仍只带 160 字符摘要。
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import record_event
from app.db.base import utc_now
from app.db.session import get_db
from app.models import (
    CommentStatus,
    CommunityComment,
    CommunityFavorite,
    CommunityLike,
    CommunityReport,
    Dream,
    DreamTag,
    ModerationStatus,
    ReportTargetType,
    Tag,
    User,
    UserStatus,
)
from app.models.dream import DreamVisibility
from app.routers.auth import get_current_user
from app.schemas.community import (
    CommentCreateIn,
    CommentCreateOut,
    CommentOut,
    CommunityCardDetailOut,
    CommunityCardOut,
    CommunityFeedOut,
    CommunitySettingsIn,
    CommunitySettingsOut,
    FeedTab,
    ReportIn,
    ReportOut,
)
from app.schemas.dream import build_blurred_content
from app.services.community.alias import ensure_alias
from app.services.community.moderation import moderate_comment
from app.services.safety.pii import detect_pii
from app.tasks.runner import run_in_background

router = APIRouter(prefix="/api/v1/community", tags=["community"])

# 信息流可见性口径（生命周期联动：软删除/高风险/被举报下架一律不出现）
_FEED_CONDITIONS = (
    Dream.visibility == DreamVisibility.community,
    Dream.deleted_at.is_(None),
    Dream.is_high_risk.is_(False),
    Dream.moderation_status == ModerationStatus.visible,
)


async def _load_feed_dream(db: AsyncSession, dream_id: uuid.UUID) -> Dream | None:
    """按信息流口径加载卡片；不在口径内（私有/删除/高风险/下架/作者封禁）一律 None → 404。"""
    stmt = (
        select(Dream)
        .join(User, User.id == Dream.user_id)
        .where(Dream.id == dream_id, *_FEED_CONDITIONS, User.status == UserStatus.active)
    )
    return await db.scalar(stmt)


async def _interaction_state(
    db: AsyncSession, dream_ids: list[uuid.UUID], user_id: uuid.UUID
) -> tuple[dict, dict, set, set, dict]:
    """页内批量聚合：点赞/收藏/评论计数 + 本人互动状态。"""
    empty: dict = {}
    if not dream_ids:
        return empty, dict(empty), set(), set(), dict(empty)
    like_counts = dict(
        (
            await db.execute(
                select(CommunityLike.dream_id, func.count())
                .where(CommunityLike.dream_id.in_(dream_ids))
                .group_by(CommunityLike.dream_id)
            )
        ).all()
    )
    favorite_counts = dict(
        (
            await db.execute(
                select(CommunityFavorite.dream_id, func.count())
                .where(CommunityFavorite.dream_id.in_(dream_ids))
                .group_by(CommunityFavorite.dream_id)
            )
        ).all()
    )
    comment_counts = dict(
        (
            await db.execute(
                select(CommunityComment.dream_id, func.count())
                .where(
                    CommunityComment.dream_id.in_(dream_ids),
                    CommunityComment.status == CommentStatus.normal,
                )
                .group_by(CommunityComment.dream_id)
            )
        ).all()
    )
    liked_ids = set(
        (
            await db.scalars(
                select(CommunityLike.dream_id).where(
                    CommunityLike.dream_id.in_(dream_ids), CommunityLike.user_id == user_id
                )
            )
        ).all()
    )
    favorited_ids = set(
        (
            await db.scalars(
                select(CommunityFavorite.dream_id).where(
                    CommunityFavorite.dream_id.in_(dream_ids), CommunityFavorite.user_id == user_id
                )
            )
        ).all()
    )
    return like_counts, favorite_counts, liked_ids, favorited_ids, comment_counts


@router.get("/feed", response_model=CommunityFeedOut)
async def get_feed(
    tab: FeedTab = "latest",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    tag: str | None = Query(None, max_length=40),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunityFeedOut:
    """社区信息流：公开卡片分页，含互动计数、共鸣数与本人互动状态。"""
    await record_event(
        db, "community_view", user_id=current_user.id, props={"tab": tab, "page": page}
    )

    conditions = [*_FEED_CONDITIONS, User.status == UserStatus.active]
    if tag:
        normalized = tag.strip().lower()
        conditions.append(
            Dream.id.in_(
                select(DreamTag.dream_id)
                .join(Tag, Tag.id == DreamTag.tag_id)
                .where(Tag.name == normalized)
            )
        )
    if tab == "favorites":
        # 我的收藏：仅本人收藏、且仍在信息流口径内的卡片
        conditions.append(
            Dream.id.in_(
                select(CommunityFavorite.dream_id).where(
                    CommunityFavorite.user_id == current_user.id
                )
            )
        )

    total = await db.scalar(
        select(func.count())
        .select_from(Dream)
        .join(User, User.id == Dream.user_id)
        .where(*conditions)
    )

    stmt = select(Dream, User).join(User, User.id == Dream.user_id).where(*conditions)
    if tab == "most_liked":
        stmt = (
            stmt.outerjoin(CommunityLike, CommunityLike.dream_id == Dream.id)
            .group_by(Dream.id, User.id)
            .order_by(
                func.count(CommunityLike.id).desc(), Dream.created_at.desc(), Dream.id.desc()
            )
        )
    elif tab == "favorites":
        # 按收藏时间倒序（UniqueConstraint 保证与 subquery 过滤下不产生重复行）
        stmt = stmt.join(
            CommunityFavorite,
            (CommunityFavorite.dream_id == Dream.id)
            & (CommunityFavorite.user_id == current_user.id),
        ).order_by(CommunityFavorite.created_at.desc(), Dream.id.desc())
    else:
        stmt = stmt.order_by(Dream.created_at.desc(), Dream.id.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).all()
    dreams = [row[0] for row in rows]

    dream_ids = [d.id for d in dreams]
    like_counts, favorite_counts, liked_ids, favorited_ids, comment_counts = (
        await _interaction_state(db, dream_ids, current_user.id)
    )

    # 共鸣数：全站同情绪公开卡片的独立作者数（展示时去掉作者本人）
    resonance_rows = await db.execute(
        select(Dream.emotion_primary, func.count(func.distinct(Dream.user_id)))
        .join(User, User.id == Dream.user_id)
        .where(*_FEED_CONDITIONS, User.status == UserStatus.active)
        .group_by(Dream.emotion_primary)
    )
    resonance = dict(resonance_rows.all())

    # 匿名标识：对当前页作者惰性分配/30 天轮换
    alias_by_user: dict[uuid.UUID, str] = {}
    for _, author in rows:
        alias_by_user[author.id] = await ensure_alias(db, author)

    items = [
        CommunityCardOut(
            id=d.id,
            title=d.title,
            summary_blurred=d.summary_blurred,
            emotion_primary=d.emotion_primary,
            emotion_intensity=d.emotion_intensity,
            tags=[t.name for t in d.tags],
            author_alias=alias_by_user[d.user_id],
            created_at=d.created_at,
            like_count=like_counts.get(d.id, 0),
            favorite_count=favorite_counts.get(d.id, 0),
            comment_count=comment_counts.get(d.id, 0),
            liked_by_me=d.id in liked_ids,
            favorited_by_me=d.id in favorited_ids,
            resonance_count=max(0, resonance.get(d.emotion_primary, 0) - 1),
        )
        for d in dreams
    ]
    await db.commit()  # 落 community_view 事件与 alias 轮换
    return CommunityFeedOut(items=items, total=total or 0, page=page, page_size=page_size)


@router.get("/cards/{dream_id}", response_model=CommunityCardDetailOut)
async def get_card(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunityCardDetailOut:
    """卡片详情（信息流口径）+ 完整脱敏正文 + normal 状态评论（作者匿名标识）。"""
    dream = await _load_feed_dream(db, dream_id)
    if dream is None:
        raise HTTPException(status_code=404, detail="card_not_found")

    author = await db.get(User, dream.user_id)
    assert author is not None
    card_alias = await ensure_alias(db, author)

    like_counts, favorite_counts, liked_ids, favorited_ids, comment_counts = (
        await _interaction_state(db, [dream.id], current_user.id)
    )
    resonance = await db.scalar(
        select(func.count(func.distinct(Dream.user_id)))
        .join(User, User.id == Dream.user_id)
        .where(
            *_FEED_CONDITIONS,
            User.status == UserStatus.active,
            Dream.emotion_primary == dream.emotion_primary,
        )
    )

    comment_rows = (
        await db.execute(
            select(CommunityComment, User)
            .join(User, User.id == CommunityComment.user_id)
            .where(
                CommunityComment.dream_id == dream.id,
                CommunityComment.status == CommentStatus.normal,
                User.status == UserStatus.active,
            )
            .order_by(CommunityComment.created_at.asc(), CommunityComment.id.asc())
        )
    ).all()
    comments: list[CommentOut] = []
    for comment, commenter in comment_rows:
        comments.append(
            CommentOut(
                id=comment.id,
                content=comment.content,
                author_alias=await ensure_alias(db, commenter),
                created_at=comment.created_at,
            )
        )

    detail = CommunityCardDetailOut(
        id=dream.id,
        title=dream.title,
        summary_blurred=dream.summary_blurred,
        # 完整脱敏正文（PII 掩码、不截断；正文为空回退片段拼接），供详情页完整展示
        content_blurred=build_blurred_content(
            dream.content, [f.text for f in dream.fragments]
        ),
        emotion_primary=dream.emotion_primary,
        emotion_intensity=dream.emotion_intensity,
        tags=[t.name for t in dream.tags],
        author_alias=card_alias,
        created_at=dream.created_at,
        like_count=like_counts.get(dream.id, 0),
        favorite_count=favorite_counts.get(dream.id, 0),
        comment_count=comment_counts.get(dream.id, 0),
        liked_by_me=dream.id in liked_ids,
        favorited_by_me=dream.id in favorited_ids,
        resonance_count=max(0, (resonance or 0) - 1),
        comments=comments,
    )
    await db.commit()  # 落 alias 轮换
    return detail


async def _toggle_interaction(
    db: AsyncSession,
    dream: Dream,
    user: User,
    model: type[CommunityLike] | type[CommunityFavorite],
    event_name: str,
) -> dict[str, object]:
    """共鸣/收藏 toggle：不存在则新增并埋点，存在则删除（幂等）。"""
    existing = await db.scalar(
        select(model).where(model.dream_id == dream.id, model.user_id == user.id)
    )
    if existing is None:
        db.add(model(dream_id=dream.id, user_id=user.id))
        active = True
        await record_event(
            db,
            event_name,
            user_id=user.id,
            props={
                "dream_id": str(dream.id),
                "owner_is_self": dream.user_id == user.id,
            },
        )
    else:
        await db.delete(existing)
        active = False
    count = await db.scalar(select(func.count()).select_from(model).where(model.dream_id == dream.id))
    await db.commit()
    return {"liked": active, "count": count or 0}


@router.post("/cards/{dream_id}/like")
async def toggle_like(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """共鸣（点赞）toggle：新增/取消幂等，返回最新状态与计数。"""
    dream = await _load_feed_dream(db, dream_id)
    if dream is None:
        raise HTTPException(status_code=404, detail="card_not_found")
    return await _toggle_interaction(db, dream, current_user, CommunityLike, "community_like")


@router.post("/cards/{dream_id}/favorite")
async def toggle_favorite(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """收藏 toggle：新增/取消幂等，返回最新状态与计数。"""
    dream = await _load_feed_dream(db, dream_id)
    if dream is None:
        raise HTTPException(status_code=404, detail="card_not_found")
    return await _toggle_interaction(
        db, dream, current_user, CommunityFavorite, "community_favorite"
    )


@router.get("/cards/{dream_id}/comments", response_model=list[CommentOut])
async def list_comments(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CommentOut]:
    """评论列表（仅 normal 状态，按时间正序）；pending/hidden 不对外展示。"""
    dream = await _load_feed_dream(db, dream_id)
    if dream is None:
        raise HTTPException(status_code=404, detail="card_not_found")
    rows = (
        await db.execute(
            select(CommunityComment, User)
            .join(User, User.id == CommunityComment.user_id)
            .where(
                CommunityComment.dream_id == dream.id,
                CommunityComment.status == CommentStatus.normal,
                User.status == UserStatus.active,
            )
            .order_by(CommunityComment.created_at.asc(), CommunityComment.id.asc())
        )
    ).all()
    result: list[CommentOut] = []
    for comment, commenter in rows:
        result.append(
            CommentOut(
                id=comment.id,
                content=comment.content,
                author_alias=await ensure_alias(db, commenter),
                created_at=comment.created_at,
            )
        )
    await db.commit()
    return result


@router.post("/cards/{dream_id}/comments", response_model=CommentCreateOut, status_code=201)
async def create_comment(
    dream_id: uuid.UUID,
    payload: CommentCreateIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommentCreateOut:
    """发表评论：AI 双通道审核（敏感词 + 模型）；命中 → pending_review 不公开展示。"""
    dream = await _load_feed_dream(db, dream_id)
    if dream is None:
        raise HTTPException(status_code=404, detail="card_not_found")
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="comment_too_short")
    # 评论中的 PII 提示性拦截不阻断发布（与正文不同：评论不强制降级，仅审核命中不展示）
    pii_hits = await detect_pii(content)

    status, verdict = await moderate_comment(content)
    comment = CommunityComment(
        dream_id=dream.id,
        user_id=current_user.id,
        content=content,
        status=status,
        ai_verdict={
            "stage": "creation",
            "reviewed_at": utc_now().isoformat(),
            "flagged": verdict.flagged,
            "channels": verdict.channels_dict(),
            "pii_kinds": [h.kind for h in pii_hits],
            "action": "pending_review" if status is CommentStatus.pending_review else "published",
        },
    )
    db.add(comment)
    await db.flush()
    author_alias = await ensure_alias(db, current_user)
    await record_event(
        db,
        "community_comment",
        user_id=current_user.id,
        props={"dream_id": str(dream.id), "length": len(content)},
    )
    out = CommentCreateOut(
        id=comment.id,
        content=comment.content,
        author_alias=author_alias,
        created_at=comment.created_at,
        status=status.value,
    )
    await db.commit()
    return out


@router.post("/reports", response_model=ReportOut, status_code=201)
async def create_report(
    payload: ReportIn,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReportOut:
    """提交举报：校验目标可见性 → 去重 409 → 落库 open → 埋点 → 后台 AI 复审处置。"""
    if payload.target_type == "comment":
        if payload.comment_id is None:
            raise HTTPException(status_code=422, detail="report_target_required")
        row = (
            await db.execute(
                select(CommunityComment, Dream)
                .join(Dream, Dream.id == CommunityComment.dream_id)
                .join(User, User.id == Dream.user_id)
                .where(
                    CommunityComment.id == payload.comment_id,
                    CommunityComment.status == CommentStatus.normal,
                    *_FEED_CONDITIONS,
                    User.status == UserStatus.active,
                )
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="report_target_not_found")
        comment, dream = row
        report = CommunityReport(
            reporter_id=current_user.id,
            target_type=ReportTargetType.comment,
            dream_id=dream.id,
            comment_id=comment.id,
            reason_code=payload.reason_code,
            reason_detail=payload.reason_detail,
        )
    else:
        if payload.dream_id is None:
            raise HTTPException(status_code=422, detail="report_target_required")
        dream = await _load_feed_dream(db, payload.dream_id)
        if dream is None:
            raise HTTPException(status_code=404, detail="report_target_not_found")
        report = CommunityReport(
            reporter_id=current_user.id,
            target_type=ReportTargetType.dream,
            dream_id=dream.id,
            reason_code=payload.reason_code,
            reason_detail=payload.reason_detail,
        )

    # 同举报人同目标去重（任意状态，唯一约束兜底）
    if payload.target_type == "comment":
        dup_cond = (
            CommunityReport.target_type == ReportTargetType.comment,
            CommunityReport.comment_id == payload.comment_id,
        )
    else:
        dup_cond = (
            CommunityReport.target_type == ReportTargetType.dream,
            CommunityReport.dream_id == payload.dream_id,
        )
    dup = await db.scalar(
        select(CommunityReport.id).where(CommunityReport.reporter_id == current_user.id, *dup_cond)
    )
    if dup is not None:
        raise HTTPException(status_code=409, detail="report_already_submitted")

    db.add(report)
    await db.flush()
    await record_event(
        db,
        "community_report",
        user_id=current_user.id,
        props={
            "dream_id": str(dream.id),
            "reason_code": payload.reason_code,
            "target_type": payload.target_type,
        },
    )
    out = ReportOut(id=report.id, status=report.status.value)
    await db.commit()
    run_in_background(background_tasks, "process_report", report_id=report.id)
    return out


@router.get("/settings", response_model=CommunitySettingsOut)
async def get_community_settings(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunitySettingsOut:
    """社区设置：全局默认可见性 + 展示身份（匿名标识惰性分配）。"""
    alias = await ensure_alias(db, current_user)
    out = CommunitySettingsOut(
        community_default_public=current_user.community_default_public,
        display_name=current_user.display_name,
        anonymous_alias=alias,
        alias_rotated_at=current_user.alias_rotated_at,
    )
    await db.commit()
    return out


@router.put("/settings", response_model=CommunitySettingsOut)
async def update_community_settings(
    payload: CommunitySettingsIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommunitySettingsOut:
    """更新社区设置。

    - community_default_public 关闭：批量下架历史公开卡片（生命周期联动规则），
      并写 community_visibility_toggle(scope=global)；
    - 开启：仅修改默认值，不影响历史记录（尊重单条选择）；
    - display_name：空串视为清除。
    """
    data = payload.model_dump(exclude_unset=True)
    if "display_name" in data:
        name = (data["display_name"] or "").strip()
        current_user.display_name = name or None
    if data.get("community_default_public") is not None:
        new_public = bool(data["community_default_public"])
        if new_public != current_user.community_default_public:
            current_user.community_default_public = new_public
            if not new_public:
                await db.execute(
                    update(Dream)
                    .where(
                        Dream.user_id == current_user.id,
                        Dream.visibility == DreamVisibility.community,
                        Dream.deleted_at.is_(None),
                    )
                    .values(visibility=DreamVisibility.private)
                )
            await record_event(
                db,
                "community_visibility_toggle",
                user_id=current_user.id,
                props={
                    "scope": "global",
                    "to": "community" if new_public else "private",
                },
            )
    alias = await ensure_alias(db, current_user)
    out = CommunitySettingsOut(
        community_default_public=current_user.community_default_public,
        display_name=current_user.display_name,
        anonymous_alias=alias,
        alias_rotated_at=current_user.alias_rotated_at,
    )
    await db.commit()
    return out
