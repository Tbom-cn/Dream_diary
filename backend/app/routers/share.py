"""分享路由（里程碑 8）。

- POST /api/v1/dreams/{dream_id}/share：登录用户为自己的梦境创建分享卡片
  （token 生成 + teaser + 1200×630 PNG 落 share_static_dir）；dream_id 唯一
  → 幂等复用同一 token（200），首次创建返回 201；
  内容语言由 query language（前端随当前界面语言下发）决定，缺省回退解读快照 /
  账号语言；高风险或被下架梦境禁止分享（403 share_not_allowed）；私有梦境同样可分享
  （落地页只露 teaser 与模糊摘要，等价于社区卡片的信息量）；
- GET /s/{token}：公开落地页（无需登录），仅展示 summary_blurred（永久可见）、
  情绪与日期，携带 OG meta（og:title/description/image）；
  打开时埋点 share_link_open（anonymous_id=dd_vid cookie，1 年），
  is_new_visitor 按 (访客, share_token) 30 天窗口去重（文档「五、3」转化率口径）；
- 生命周期规则 3：梦境软删除 / 高风险 / 下架 / 作者封禁 → 落地页 404（即时下架）。
"""

import uuid
from datetime import UTC, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.events import record_event
from app.core.language import DEFAULT_LANGUAGE, normalize_language
from app.db.base import to_naive_utc, utc_now
from app.db.session import get_db
from app.models import (
    ANALYSIS_STATUS_READY,
    Dream,
    DreamAnalysis,
    Emotion,
    EventLog,
    ModerationStatus,
    ShareCard,
    User,
    UserStatus,
)
from app.routers.auth import get_current_user
from app.schemas.share import ShareCardOut, ShareCreateIn
from app.services.share import (
    build_material_fingerprint,
    build_punchline,
    build_render_fingerprint,
    build_teaser,
    emotion_label,
    generate_share_token,
    image_url_for,
    render_card_png,
    save_card_png,
    share_strings,
    share_url_for,
)

router = APIRouter(prefix="/api/v1/dreams", tags=["share"])
public_router = APIRouter(tags=["share"])

# 匿名访客 cookie（1 年）；is_new_visitor 按 (访客, token) 30 天窗口去重
VID_COOKIE = "dd_vid"
_VID_COOKIE_MAX_AGE = 365 * 24 * 3600
_OPEN_DEDUP_WINDOW = timedelta(days=30)


def _user_local_date(user: User, occurred_at: datetime):
    """occurred_at（naive UTC）→ 用户时区自然日；时区非法回退 UTC。"""
    try:
        tz = ZoneInfo(user.timezone)
    except Exception:
        tz = UTC
    return occurred_at.replace(tzinfo=UTC).astimezone(tz).date()


async def _resolve_content_language(
    dream: Dream, current_user: User, db: AsyncSession
) -> str:
    """分享卡片内容语言：优先梦境当前 ready 解读的语言快照，回退作者账号语言。

    解读是 AI 自由文本，其语言由生成时的 dream_analyses.language 决定；分享卡片
    与该解读一致，才能保证「生成时是什么语言，分享出去就是什么语言」。
    """
    analysis_language = await db.scalar(
        select(DreamAnalysis.language).where(
            DreamAnalysis.dream_id == dream.id,
            DreamAnalysis.is_current.is_(True),
            DreamAnalysis.status == ANALYSIS_STATUS_READY,
        )
    )
    return normalize_language(analysis_language or current_user.language)


def _card_version(card: ShareCard) -> int:
    """卡片图防缓存版本号：优先最近渲染时间，回退创建时间（旧卡片）。

    share_cards 的时间列为 naive UTC，显式补 UTC 再取时间戳，保证版本单调。
    同素材重渲染内容一致，版本号主要用于素材/暴击句变化时击穿浏览器/CDN 缓存。
    """
    stamp = card.rendered_at or card.created_at
    return int(stamp.replace(tzinfo=UTC).timestamp())


def _share_out(card: ShareCard) -> ShareCardOut:
    return ShareCardOut(
        id=card.id,
        dream_id=card.dream_id,
        token=card.token,
        language=card.language,
        theme=card.theme,
        share_url=share_url_for(card.token),
        image_url=image_url_for(card.token, _card_version(card)),
        created_at=card.created_at,
    )


@router.post("/{dream_id}/share", response_model=ShareCardOut, status_code=201)
async def create_share_card(
    dream_id: uuid.UUID,
    response: Response,
    payload: ShareCreateIn | None = None,
    language: str | None = Query(default=None, description="内容语言（如 en-US / zh-CN / ja-JP）"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShareCardOut:
    """创建（或幂等复用）梦境分享卡片。

    内容语言优先级：query language（前端随当前界面语言下发）→ 梦境当前 ready
    解读的语言快照 → 作者账号语言 → 默认 en-US，与解读 / 追问接口的 ?language=
    约定一致；语言变化会更新卡片语言快照并触发重渲染（指纹含语言）。
    """
    # 本人未删除梦境；他人 / 已删除一律 404（不泄露存在性）
    dream = await db.scalar(
        select(Dream).where(
            Dream.id == dream_id,
            Dream.user_id == current_user.id,
            Dream.deleted_at.is_(None),
        )
    )
    if dream is None:
        raise HTTPException(status_code=404, detail="dream_not_found")
    if dream.is_high_risk or dream.moderation_status == ModerationStatus.hidden:
        raise HTTPException(status_code=403, detail="share_not_allowed")

    card = await db.scalar(select(ShareCard).where(ShareCard.dream_id == dream.id))
    created = card is None

    # 内容语言以「本次分享」为准：显式传入优先，否则回退解读快照 / 账号语言
    resolved_language = (
        normalize_language(language)
        if language is not None
        else await _resolve_content_language(dream, current_user, db)
    )

    if created:
        theme = (payload.theme or "warm") if payload is not None else "warm"
        card = ShareCard(
            dream_id=dream.id,
            token=generate_share_token(),
            language=resolved_language,
            theme=theme,
        )
        try:
            # SAVEPOINT：并发下两个请求可能都查不到卡片（先查后插的竞态），
            # 第二个 INSERT 会撞 dream_id 唯一约束。只回滚这一次 INSERT，
            # 外层事务与会话对象（dream/current_user）保持可用，随后复用已存在卡片，
            # 维持「首次 201 / 复用 200」的幂等契约。
            async with db.begin_nested():
                db.add(card)
        except IntegrityError:
            created = False
            card = await db.scalar(
                select(ShareCard).where(ShareCard.dream_id == dream.id)
            )
            if card is None:  # 冲突却查不到（理论不可达）：如实抛出
                raise

    # 用户切换界面语言后再次分享：更新语言快照。指纹含语言 → 自动重算暴击句
    # 并重渲染卡片图，保证卡片与当前界面语言一致。
    card.language = resolved_language

    # 第二行暴击句按素材指纹缓存：素材（语言/标题/关键词）不变即复用，
    # 变了才重新调用 LLM；生成失败保持 punchline_source_hash=NULL 以便下次重试。
    fingerprint = build_material_fingerprint(dream, card.language)
    if card.punchline is None or card.punchline_source_hash != fingerprint:
        card.punchline = await build_punchline(
            db, dream, card.language, user_id=current_user.id
        )
        card.punchline_source_hash = fingerprint if card.punchline else None

    # 卡片图按素材指纹缓存：指纹不变（含暴击句）即复用已渲染的 PNG、跳过 resvg
    # 转码省 CPU；素材/暴击句变化（后台抽标签、标题 PII 掩码、编辑）才重渲染并
    # 刷新 rendered_at（即 image_url 的 ?v=），避免展示旧图。旧卡片
    # render_source_hash 为 NULL → 首次访问补渲染一次。
    occurred_on = _user_local_date(current_user, dream.occurred_at)
    render_hash = build_render_fingerprint(
        dream, occurred_on, card.language, card.punchline
    )
    if card.render_source_hash != render_hash:
        save_card_png(
            render_card_png(dream, occurred_on, card.language, card.punchline), card.token
        )
        card.rendered_at = utc_now()
        card.render_source_hash = render_hash

    channel = payload.channel if payload is not None else "copy_link"
    await record_event(
        db,
        "share_card_create",
        user_id=current_user.id,
        props={"dream_id": str(dream.id), "channel": channel},
    )
    # 序列化须在 commit 前（commit 过期 ORM 属性，异步下不可再访问）
    out = _share_out(card)
    await db.commit()

    if not created:
        response.status_code = 200
    return out


def _not_found_page(language: str = DEFAULT_LANGUAGE) -> HTMLResponse:
    """下架/不存在的统一 404 页（不泄露 token 是否曾有效）；文案按内容语言本地化。"""
    strings = share_strings(language)
    return HTMLResponse(
        "<!doctype html><html lang='" + normalize_language(language) + "'>"
        "<head><meta charset='utf-8'>"
        f"<title>{escape(strings['not_found_title'])}</title></head>"
        "<body style=\"font-family:sans-serif;text-align:center;padding:4rem;\">"
        f"<h1>{escape(strings['not_found_heading'])}</h1>"
        f"<p>{escape(strings['not_found_body'])}</p></body></html>",
        status_code=404,
    )


# ── 落地页主题配色 ──
# 两套主题均与前端 index.css 的 CSS 变量对齐：
# warm → 暖金（primary-500: #D4903E），cool → 冷紫（primary-500: #6B5DDB）
_LANDING_THEMES: dict[str, dict[str, str]] = {
    "warm": {
        "page_bg": "#FEFAF3",
        "card_bg": "#FFFFFF",
        "brand_color": "#D4903E",
        "title_color": "#292524",
        "chip_bg": "#FDF0DC",
        "chip_text": "#9C601F",
        "punchline_color": "#B8772C",
        "punchline_quote_color": "#D4903E",
        "summary_color": "#57534E",
        "cta_bg": "#D4903E",
        "cta_hover": "#B8772C",
        "date_color": "#A8A29E",
        "divider_color": "#EDE0D0",
    },
    "cool": {
        "page_bg": "#F5F7FA",
        "card_bg": "#FFFFFF",
        "brand_color": "#6B5DDB",
        "title_color": "#292524",
        "chip_bg": "#E7E3FA",
        "chip_text": "#4A3DB0",
        "punchline_color": "#5A4CC6",
        "punchline_quote_color": "#6B5DDB",
        "summary_color": "#57534E",
        "cta_bg": "#6B5DDB",
        "cta_hover": "#5A4CC6",
        "date_color": "#A8A29E",
        "divider_color": "#E5E7EB",
    },
}

THEME_DEFAULT = "warm"


def _landing_html(
    *,
    title: str,
    teaser: str,
    summary_blurred: str,
    emotion: str,
    intensity: int,
    occurred_on,
    image_url: str,
    share_url: str,
    register_url: str,
    language: str = DEFAULT_LANGUAGE,
    punchline: str | None = None,
    theme: str = THEME_DEFAULT,
) -> str:
    """公开落地页：含模糊摘要（永久可见）与暴击句；正文与账号信息永不出现。

    服务端固定文案（CTA / 日期 / 情绪 chip）按内容语言快照本地化；dream 标题、
    模糊摘要与暴击句属用户自有内容，原样展示。页面配色按分享生成时的主题快照。
    """
    strings = share_strings(language)
    date_text = strings["date"].format(date=occurred_on.isoformat())
    colors = _LANDING_THEMES.get(theme, _LANDING_THEMES[THEME_DEFAULT])

    # 暴击句 HTML（带装饰引号）
    punchline_html = ""
    if punchline:
        punchline_html = (
            f'<div class="punchline-section">'
            f'<div class="punchline-quote">&ldquo;</div>'
            f'<p class="punchline">{escape(punchline)}</p>'
            f'</div>'
        )

    return f"""<!doctype html>
<html lang="{normalize_language(language)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{escape(share_url)}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{escape(title)}">
  <meta property="og:description" content="{escape(teaser)}">
  <meta property="og:image" content="{escape(image_url)}">
  <meta property="og:url" content="{escape(share_url)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escape(title)}">
  <meta name="twitter:description" content="{escape(teaser)}">
  <meta name="twitter:image" content="{escape(image_url)}">
  <style>
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans CJK SC',
                   'PingFang SC', 'Microsoft YaHei', 'Hiragino Sans GB', Arial, sans-serif;
      background: {colors["page_bg"]};
      color: #292524;
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 100vh;
      padding: 24px;
    }}
    .card {{
      background: {colors["card_bg"]};
      border-radius: 20px;
      box-shadow: 0 8px 40px rgba(0,0,0,0.06), 0 2px 8px rgba(0,0,0,0.04);
      max-width: 560px;
      width: 100%;
      padding: 40px 36px;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 15px;
      font-weight: 600;
      color: {colors["brand_color"]};
      letter-spacing: 0.4px;
      margin-bottom: 28px;
    }}
    .brand-icon {{ font-size: 20px; }}
    .emotion-chip {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      background: {colors["chip_bg"]};
      color: {colors["chip_text"]};
      border-radius: 999px;
      padding: 6px 16px;
      font-size: 14px;
      font-weight: 500;
      margin-bottom: 20px;
    }}
    .intensity-dots {{
      display: inline-flex;
      gap: 4px;
    }}
    .intensity-dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: {colors["chip_text"]};
    }}
    .intensity-dot.empty {{
      opacity: 0.25;
    }}
    h1 {{
      font-size: 26px;
      font-weight: 700;
      color: {colors["title_color"]};
      line-height: 1.35;
      margin-bottom: 20px;
      word-break: break-word;
    }}
    .punchline-section {{
      position: relative;
      margin-bottom: 22px;
      padding: 16px 0 4px;
      border-top: 1px solid {colors["divider_color"]};
      border-bottom: 1px solid {colors["divider_color"]};
    }}
    .punchline-quote {{
      font-family: Georgia, 'Noto Serif CJK SC', 'STSong', 'SimSun', serif;
      font-size: 48px;
      line-height: 1;
      color: {colors["punchline_quote_color"]};
      opacity: 0.35;
      margin-bottom: -12px;
      user-select: none;
    }}
    .punchline {{
      font-size: 18px;
      font-weight: 600;
      color: {colors["punchline_color"]};
      line-height: 1.55;
      letter-spacing: 0.3px;
      font-family: Georgia, 'Noto Serif CJK SC', 'STKaiti', 'KaiTi', 'SimSun', serif;
    }}
    .summary {{
      color: {colors["summary_color"]};
      line-height: 1.7;
      font-size: 15px;
      margin-bottom: 28px;
    }}
    .cta {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: {colors["cta_bg"]};
      color: #fff;
      padding: 13px 26px;
      border-radius: 12px;
      text-decoration: none;
      font-weight: 600;
      font-size: 15px;
      transition: background 0.2s;
    }}
    .cta:hover {{
      background: {colors["cta_hover"]};
    }}
    .date {{
      color: {colors["date_color"]};
      font-size: 13px;
      margin-top: 24px;
    }}
  </style>
</head>
<body>
  <main class="card">
    <div class="brand">
      <span class="brand-icon">🌙</span>
      Dream Diary
    </div>
    <h1>{escape(title)}</h1>
    <div class="emotion-chip">
      {escape(emotion)}
      <span class="intensity-dots">
        {"".join(
            f'<span class="intensity-dot{" empty" if i >= intensity else ""}"></span>'
            for i in range(5)
        )}
      </span>
    </div>
    {punchline_html}
    <p class="summary">{escape(summary_blurred)}</p>
    <a class="cta" href="{escape(register_url)}">{escape(strings["cta"])}</a>
    <div class="date">{escape(date_text)}</div>
  </main>
</body>
</html>"""


@public_router.get("/s/{token}")
async def share_landing(
    token: str, request: Request, db: AsyncSession = Depends(get_db)
) -> HTMLResponse:
    """公开分享落地页：无鉴权；埋点 share_link_open（访客 cookie + 30 天 token 去重）。"""
    card = await db.scalar(select(ShareCard).where(ShareCard.token == token))
    if card is None:
        return _not_found_page()

    # 生命周期规则 3：软删除 / 高风险 / 下架 / 作者封禁 → 即时 404，且不记事件
    row = (
        await db.execute(
            select(Dream, User)
            .join(User, User.id == Dream.user_id)
            .where(
                Dream.id == card.dream_id,
                Dream.deleted_at.is_(None),
                Dream.is_high_risk.is_(False),
                Dream.moderation_status == ModerationStatus.visible,
                User.status == UserStatus.active,
            )
        )
    ).first()
    if row is None:
        return _not_found_page(card.language)
    dream, author = row

    # 访客身份：dd_vid 缺失则签发（1 年）；30 天内同一访客重复打开同一 token 不算新访客
    vid = request.cookies.get(VID_COOKIE)
    visitor_id: uuid.UUID | None = None
    if vid:
        try:
            visitor_id = uuid.UUID(vid)
        except ValueError:
            visitor_id = None

    is_new_visitor = True
    if visitor_id is not None:
        window_start = to_naive_utc(utc_now() - _OPEN_DEDUP_WINDOW)
        recent = (
            await db.scalars(
                select(EventLog).where(
                    EventLog.event_name == "share_link_open",
                    EventLog.anonymous_id == visitor_id,
                    EventLog.occurred_at >= window_start,
                )
            )
        ).all()
        is_new_visitor = not any(
            (e.props or {}).get("share_token") == token for e in recent
        )
    if visitor_id is None:
        visitor_id = uuid.uuid4()

    await record_event(
        db,
        "share_link_open",
        anonymous_id=visitor_id,
        props={"share_token": token, "is_new_visitor": is_new_visitor},
    )
    await db.commit()

    title = (
        dream.title.strip()
        if dream.title and dream.title.strip()
        else share_strings(card.language)["shared_dream"]
    )
    try:
        emotion = Emotion(dream.emotion_primary)
    except ValueError:
        emotion = Emotion.surreal
    html = _landing_html(
        title=title,
        teaser=build_teaser(dream, card.language),
        summary_blurred=dream.summary_blurred,
        emotion=emotion_label(emotion, card.language),
        intensity=dream.emotion_intensity,
        occurred_on=_user_local_date(author, dream.occurred_at),
        image_url=image_url_for(token, _card_version(card)),
        share_url=share_url_for(token),
        # 里程碑 10：CTA 带转介归因，注册时透传 referrer_share_token（signup_complete props）
        register_url=f"{settings.frontend_base_url}/register?ref={token}",
        language=card.language,
        punchline=card.punchline,
        theme=card.theme,
    )
    resp = HTMLResponse(html)
    resp.set_cookie(
        VID_COOKIE,
        str(visitor_id),
        max_age=_VID_COOKIE_MAX_AGE,
        samesite="lax",
        httponly=True,
    )
    return resp
