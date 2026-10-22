"""管理后台路由（文档「十」8 模块，纯 SSR 表单 + 303 重定向，无 HTMX/构建链）。

独立鉴权体系：ADMIN_PASSWORD + itsdangerous 签名 session cookie（30 分钟，
main.py 挂载），与用户端 JWT token 体系完全隔离（文档「六、2」）。

- 访问守卫：IP 白名单（ADMIN_ALLOWED_IPS）→ 403；未登录 → 303 回登录页；
- 登录限流：同 IP 失败 5 次锁 15 分钟（app.admin.security）；
- 所有处置动作写 admin_audit_logs（仅追加），flash 消息走 query 参数回显；
- 举报「一键复审」复用 process_report 后台任务（session_factory 显式传入
  本模块的 AsyncSessionLocal，测试可 monkeypatch 替换）。
"""

from __future__ import annotations

import math
import secrets
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.security import (
    client_ip,
    is_ip_allowed,
    login_locked_remaining_seconds,
    register_login_failure,
    register_login_success,
    write_audit,
)
from app.core.config import settings
from app.core.security import verify_password
from app.db.base import utc_now
from app.db.session import AsyncSessionLocal, get_db
from app.models import (
    AuthSession,
    CommentStatus,
    CommunityComment,
    CommunityReport,
    Dream,
    EventLog,
    KnowledgeEntry,
    KnowledgeSourceType,
    KnowledgeStatus,
    LlmCall,
    ModerationStatus,
    ReferralResource,
    ReportStatus,
    ReportTargetType,
    SafetyEvent,
    User,
    UserStatus,
)
from app.models.safety_event import SAFETY_SOURCE_DREAM
from app.services.admin_metrics import collect_metrics
from app.services.alerts import evaluate_red_lines, send_alert_webhook
from app.services.community.moderation import (
    _close_peer_reports,
    _takedown_target,
    process_report,
)
from app.services.knowledge_eval import get_eval_state, trigger_eval
from app.services.llm.provider import set_provider
from app.services.retention import purge_user_data

router = APIRouter(tags=["admin"])

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

# session 中标记管理员已登录的键
_ADMIN_FLAG = "admin_authenticated"

# 告警测试回跳白名单（防开放跳转）
_BACK_PATHS = {"/admin", "/admin/ops"}

# 后端 .env 文件路径（配置中心 / AI 配置页读写；测试可 monkeypatch 指向临时文件）
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


# ---------------------------------------------------------------------------
# 模板 helper 与访问守卫
# ---------------------------------------------------------------------------


def _pct(value: float | None) -> str:
    """比率 → 百分比文本（None 显示占位符）。"""
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def _fmt_ts(value: datetime | float | None) -> str:
    """时间统一展示为 UTC（datetime 为 naive UTC；float/int 为 epoch 秒）。"""
    if value is None:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M") + " UTC"
    return (
        datetime.fromtimestamp(float(value), tz=UTC).strftime("%Y-%m-%d %H:%M")
        + " UTC"
    )


def _short_id(value: UUID | None) -> str:
    """UUID 前 8 位短标识（列表页可读性）。"""
    return str(value)[:8] if value else "—"


async def _count(db: AsyncSession, model: type, *conditions) -> int:
    """统计表行数（可附加过滤条件），空表返回 0（列表页统计卡片用）。"""
    stmt = select(func.count()).select_from(model)
    for condition in conditions:
        stmt = stmt.where(condition)
    return int(await db.scalar(stmt) or 0)


templates.env.filters["pct"] = _pct
templates.env.globals["fmt_ts"] = _fmt_ts
templates.env.globals["short_id"] = _short_id


def _check_admin_password(password: str) -> bool:
    """校验管理员密码：支持明文或 $argon2 开头的哈希两种存储形式。"""
    stored = settings.admin_password
    if stored.startswith("$argon2"):
        return verify_password(password, stored)
    return secrets.compare_digest(stored, password)


def _is_admin(request: Request) -> bool:
    return bool(request.session.get(_ADMIN_FLAG))


def _guard(request: Request) -> RedirectResponse | None:
    """访问守卫：IP 白名单 → 403；未登录 → 303 回登录页。

    仅 /admin 登录页自身不走登录跳转分支（避免重定向循环），单独判 IP。
    """
    if not is_ip_allowed(request):
        raise HTTPException(status_code=403, detail="Forbidden")
    if not _is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)
    return None


def _ctx(request: Request, page: str, **extra) -> dict:
    """模板公共上下文：导航高亮 + flash 消息（query 参数回显）。"""
    return {
        "page": page,
        "ok": request.query_params.get("ok"),
        "err": request.query_params.get("err"),
        **extra,
    }


def _redirect(url: str, ok: str | None = None, err: str | None = None) -> RedirectResponse:
    """303 重定向并附带 flash 消息（PRG 模式，刷新不重复提交）。"""
    params: dict[str, str] = {}
    if ok:
        params["ok"] = ok
    if err:
        params["err"] = err
    if params:
        url = f"{url}?{urlencode(params)}"
    return RedirectResponse(url=url, status_code=303)


def _manual_verdict(action: str) -> dict:
    """管理后台人工处置的 ai_verdict 留痕（与 AI 复审 payload 同构）。"""
    return {
        "reviewed_at": utc_now().isoformat(),
        "action": action,
        "reason": "admin_manual",
        "operator": "admin",
    }


# ---------------------------------------------------------------------------
# 模块 0：登录 / 退出
# ---------------------------------------------------------------------------


@router.get("/admin", response_class=HTMLResponse)
async def admin_home(request: Request, db: AsyncSession = Depends(get_db)):
    """后台首页（数据看板）：未登录渲染登录表单；已登录渲染看板。"""
    if not is_ip_allowed(request):
        raise HTTPException(status_code=403, detail="Forbidden")
    if not _is_admin(request):
        return templates.TemplateResponse(
            request=request, name="login.html", context={"error": None}
        )
    m = await collect_metrics(db)
    violations = await evaluate_red_lines(db)
    users_total = await db.scalar(select(func.count()).select_from(User))
    events_total = await db.scalar(select(func.count()).select_from(EventLog))
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context=_ctx(
            request,
            "dashboard",
            m=m,
            violations=violations,
            eval_state=get_eval_state(),
            webhook_configured=bool(settings.alert_webhook_url),
            users_total=int(users_total or 0),
            events_total=int(events_total or 0),
        ),
    )


@router.post("/admin/login", response_class=HTMLResponse)
async def admin_login(
    request: Request, password: str = Form(...), db: AsyncSession = Depends(get_db)
):
    """管理员密码登录：白名单 → 限流 → 校验，成功/失败均写审计。"""
    if not is_ip_allowed(request):
        raise HTTPException(status_code=403, detail="Forbidden")
    ip = client_ip(request)
    remaining = login_locked_remaining_seconds(ip)
    if remaining > 0:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": f"失败次数过多，已锁定，请约 {remaining // 60 + 1} 分钟后再试"},
            status_code=429,
        )
    if not _check_admin_password(password):
        register_login_failure(ip)
        await write_audit(db, action="login_failed", target_type="admin", ip=ip)
        await db.commit()
        return templates.TemplateResponse(
            request=request, name="login.html", context={"error": "密码错误"}, status_code=401
        )
    register_login_success(ip)
    request.session[_ADMIN_FLAG] = True
    await write_audit(db, action="login_success", target_type="admin", ip=ip)
    await db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/logout")
async def admin_logout(request: Request):
    """退出管理后台：清空会话后回登录页。"""
    request.session.clear()
    return RedirectResponse(url="/admin", status_code=303)


# ---------------------------------------------------------------------------
# 模块 2：用户管理（封禁 / 解封 / 删除）
# ---------------------------------------------------------------------------


@router.get("/admin/users", response_class=HTMLResponse)
async def admin_users(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    users = (await db.scalars(select(User).order_by(User.created_at.desc()).limit(200))).all()
    stats = {
        "total": await _count(db, User),
        "active": await _count(db, User, User.status == UserStatus.active),
        "banned": await _count(db, User, User.status == UserStatus.banned),
        "pending": await _count(db, User, User.status == UserStatus.pending_verification),
    }
    # 按国家/地区分类统计：country 为 ISO 3166-1 alpha-2，按用户数降序、同数按代码升序
    country_rows = (
        await db.execute(
            select(User.country, func.count())
            .group_by(User.country)
            .order_by(func.count().desc(), User.country)
        )
    ).all()
    country_stats = [
        {
            "country": country,
            "count": int(count),
            "share": (count / stats["total"] if stats["total"] else 0.0),
        }
        for country, count in country_rows
    ]
    return templates.TemplateResponse(
        request=request,
        name="users.html",
        context=_ctx(request, "users", users=users, stats=stats, country_stats=country_stats),
    )


@router.post("/admin/users/{user_id}/ban")
async def admin_ban_user(user_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    """封禁用户并立即吊销其全部未撤销登录会话（文档「十」模块 2）。"""
    guard = _guard(request)
    if guard:
        return guard
    user = await db.get(User, user_id)
    if user is None:
        return _redirect("/admin/users", err="用户不存在")
    user.status = UserStatus.banned
    result = await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utc_now())
    )
    revoked = int(result.rowcount or 0)
    await write_audit(
        db,
        action="ban_user",
        target_type="user",
        target_id=str(user_id),
        detail={"revoked_sessions": revoked},
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/users", ok=f"已封禁 {user.email}，吊销 {revoked} 个登录会话")


@router.post("/admin/users/{user_id}/unban")
async def admin_unban_user(user_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    user = await db.get(User, user_id)
    if user is None:
        return _redirect("/admin/users", err="用户不存在")
    user.status = UserStatus.active
    await write_audit(
        db,
        action="unban_user",
        target_type="user",
        target_id=str(user_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/users", ok=f"已解封 {user.email}")


@router.post("/admin/users/{user_id}/delete")
async def admin_delete_user(user_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    """物理删除用户及其全部个人数据（复用注销冷静期到期清除口径，邮箱可重新注册）。

    开发期 SQLite 未启用外键级联，故按 retention.purge_user_data 的依赖顺序显式
    删除全部子表；llm_calls 成本账本保留，event_logs.user_id 置 NULL。
    """
    guard = _guard(request)
    if guard:
        return guard
    user = await db.get(User, user_id)
    if user is None:
        return _redirect("/admin/users", err="用户不存在")
    email = user.email
    await purge_user_data(db, user_id)
    await write_audit(
        db,
        action="delete_user",
        target_type="user",
        target_id=str(user_id),
        detail={"email": email},
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/users", ok=f"已删除用户 {email} 及其全部数据")


# ---------------------------------------------------------------------------
# 模块 3：内容管理（梦境 / 评论下架与恢复）
# ---------------------------------------------------------------------------


@router.get("/admin/contents", response_class=HTMLResponse)
async def admin_contents(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    dreams = (await db.scalars(select(Dream).order_by(Dream.created_at.desc()).limit(200))).all()
    comments = (
        await db.scalars(
            select(CommunityComment).order_by(CommunityComment.created_at.desc()).limit(200)
        )
    ).all()
    stats = {
        "dreams_total": await _count(db, Dream),
        "dreams_visible": await _count(
            db, Dream, Dream.moderation_status == ModerationStatus.visible
        ),
        "dreams_hidden": await _count(
            db, Dream, Dream.moderation_status == ModerationStatus.hidden
        ),
        "dreams_high_risk": await _count(db, Dream, Dream.is_high_risk.is_(True)),
        "dreams_deleted": await _count(db, Dream, Dream.deleted_at.is_not(None)),
        "comments_total": await _count(db, CommunityComment),
        "comments_normal": await _count(
            db, CommunityComment, CommunityComment.status == CommentStatus.normal
        ),
        "comments_pending": await _count(
            db, CommunityComment, CommunityComment.status == CommentStatus.pending_review
        ),
        "comments_hidden": await _count(
            db, CommunityComment, CommunityComment.status == CommentStatus.hidden
        ),
    }
    return templates.TemplateResponse(
        request=request,
        name="contents.html",
        context=_ctx(request, "contents", dreams=dreams, comments=comments, stats=stats),
    )


@router.post("/admin/dreams/{dream_id}/hide")
async def admin_hide_dream(dream_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    dream = await db.get(Dream, dream_id)
    if dream is None:
        return _redirect("/admin/contents", err="梦境不存在")
    dream.moderation_status = ModerationStatus.hidden
    await write_audit(
        db, action="hide_dream", target_type="dream", target_id=str(dream_id), ip=client_ip(request)
    )
    await db.commit()
    return _redirect("/admin/contents", ok=f"梦境 {str(dream_id)[:8]} 已下架")


@router.post("/admin/dreams/{dream_id}/unhide")
async def admin_unhide_dream(dream_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    dream = await db.get(Dream, dream_id)
    if dream is None:
        return _redirect("/admin/contents", err="梦境不存在")
    dream.moderation_status = ModerationStatus.visible
    await write_audit(
        db,
        action="unhide_dream",
        target_type="dream",
        target_id=str(dream_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/contents", ok=f"梦境 {str(dream_id)[:8]} 已恢复展示")


@router.post("/admin/comments/{comment_id}/hide")
async def admin_hide_comment(
    comment_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    guard = _guard(request)
    if guard:
        return guard
    comment = await db.get(CommunityComment, comment_id)
    if comment is None:
        return _redirect("/admin/contents", err="评论不存在")
    comment.status = CommentStatus.hidden
    await write_audit(
        db,
        action="hide_comment",
        target_type="comment",
        target_id=str(comment_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/contents", ok=f"评论 {str(comment_id)[:8]} 已下架")


@router.post("/admin/comments/{comment_id}/unhide")
async def admin_unhide_comment(
    comment_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    guard = _guard(request)
    if guard:
        return guard
    comment = await db.get(CommunityComment, comment_id)
    if comment is None:
        return _redirect("/admin/contents", err="评论不存在")
    comment.status = CommentStatus.normal
    await write_audit(
        db,
        action="unhide_comment",
        target_type="comment",
        target_id=str(comment_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/contents", ok=f"评论 {str(comment_id)[:8]} 已恢复展示")


# ---------------------------------------------------------------------------
# 模块 4：举报队列（采纳处置 / 驳回 / 一键复审）
# ---------------------------------------------------------------------------


@router.get("/admin/reports", response_class=HTMLResponse)
async def admin_reports(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    reports = (
        await db.scalars(
            select(CommunityReport)
            .order_by(
                # open 优先展示，其余按时间倒序
                case((CommunityReport.status == ReportStatus.open, 0), else_=1),
                CommunityReport.created_at.desc(),
            )
            .limit(200)
        )
    ).all()
    stats = {
        "total": await _count(db, CommunityReport),
        "open": await _count(db, CommunityReport, CommunityReport.status == ReportStatus.open),
        "actioned": await _count(
            db, CommunityReport, CommunityReport.status == ReportStatus.actioned
        ),
        "dismissed": await _count(
            db, CommunityReport, CommunityReport.status == ReportStatus.dismissed
        ),
    }
    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context=_ctx(request, "reports", reports=reports, stats=stats),
    )


@router.post("/admin/reports/{report_id}/action")
async def admin_report_action(
    report_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    """采纳举报：人工下架目标 + 同目标 open 举报收敛 + ai_verdict 留痕。"""
    guard = _guard(request)
    if guard:
        return guard
    report = await db.get(CommunityReport, report_id)
    if report is None:
        return _redirect("/admin/reports", err="举报不存在")
    if report.status is not ReportStatus.open:
        return _redirect("/admin/reports", err="该举报已处置，如需重跑请使用一键复审")
    comment: CommunityComment | None = None
    dream: Dream | None = None
    if report.target_type is ReportTargetType.comment:
        comment = await db.get(CommunityComment, report.comment_id)
    else:
        dream = await db.get(Dream, report.dream_id)
    await _takedown_target(db, report, comment, dream)
    now = utc_now()
    verdict = _manual_verdict("takedown")
    report.status = ReportStatus.actioned
    report.ai_verdict = verdict
    report.handled_at = now
    await _close_peer_reports(
        db, report, status=ReportStatus.actioned, verdict_payload=verdict, now=now
    )
    await write_audit(
        db,
        action="report_action",
        target_type="report",
        target_id=str(report_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/reports", ok="已采纳举报并下架目标内容")


@router.post("/admin/reports/{report_id}/dismiss")
async def admin_report_dismiss(
    report_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    """驳回举报：目标保持现状，同目标 open 举报一并关闭。"""
    guard = _guard(request)
    if guard:
        return guard
    report = await db.get(CommunityReport, report_id)
    if report is None:
        return _redirect("/admin/reports", err="举报不存在")
    if report.status is not ReportStatus.open:
        return _redirect("/admin/reports", err="该举报已处置，如需重跑请使用一键复审")
    now = utc_now()
    verdict = _manual_verdict("dismiss")
    report.status = ReportStatus.dismissed
    report.ai_verdict = verdict
    report.handled_at = now
    await _close_peer_reports(
        db, report, status=ReportStatus.dismissed, verdict_payload=verdict, now=now
    )
    await write_audit(
        db,
        action="report_dismiss",
        target_type="report",
        target_id=str(report_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/reports", ok="已驳回该举报")


@router.post("/admin/reports/{report_id}/rereview")
async def admin_report_rereview(
    report_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    """一键复审：重置为 open 后复用 process_report 后台任务（AI 双通道重跑）。"""
    guard = _guard(request)
    if guard:
        return guard
    report = await db.get(CommunityReport, report_id)
    if report is None:
        return _redirect("/admin/reports", err="举报不存在")
    # process_report 幂等仅处理 open，先重置状态落库，复审在独立会话中执行
    report.status = ReportStatus.open
    report.ai_verdict = None
    report.handled_at = None
    await db.commit()
    await process_report({}, report_id, session_factory=AsyncSessionLocal)
    await write_audit(
        db,
        action="report_rereview",
        target_type="report",
        target_id=str(report_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/reports", ok="已重新运行 AI 复审，结果见 ai_verdict 留痕")


# ---------------------------------------------------------------------------
# 模块 5：安全事件（转介展示率 + 数据修复）
# ---------------------------------------------------------------------------


@router.get("/admin/safety", response_class=HTMLResponse)
async def admin_safety(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    events = (
        await db.scalars(select(SafetyEvent).order_by(SafetyEvent.created_at.desc()).limit(200))
    ).all()
    # 指标与红线 1 口径仅统计梦境主体链路（source=dream）；追问链路事件不计入
    total = int(
        await db.scalar(
            select(func.count())
            .select_from(SafetyEvent)
            .where(SafetyEvent.source == SAFETY_SOURCE_DREAM)
        )
        or 0
    )
    shown_total = int(
        await db.scalar(
            select(func.count())
            .select_from(SafetyEvent)
            .where(
                SafetyEvent.referral_shown.is_(True),
                SafetyEvent.source == SAFETY_SOURCE_DREAM,
            )
        )
        or 0
    )
    acked_total = int(
        await db.scalar(
            select(func.count())
            .select_from(SafetyEvent)
            .where(
                SafetyEvent.referral_ack.is_(True),
                SafetyEvent.source == SAFETY_SOURCE_DREAM,
            )
        )
        or 0
    )
    shown_rate = (shown_total / total) if total else None
    return templates.TemplateResponse(
        request=request,
        name="safety.html",
        context=_ctx(
            request,
            "safety",
            events=events,
            total=total,
            shown_total=shown_total,
            acked_total=acked_total,
            shown_rate=shown_rate,
        ),
    )


@router.post("/admin/safety-events/{event_id}/mark-shown")
async def admin_mark_referral_shown(
    event_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    """将安全事件标记为已展示转介（存量脏数据修复用，写入审计）。"""
    guard = _guard(request)
    if guard:
        return guard
    event = await db.get(SafetyEvent, event_id)
    if event is None:
        return _redirect("/admin/safety", err="安全事件不存在")
    event.referral_shown = True
    await write_audit(
        db,
        action="mark_referral_shown",
        target_type="safety_event",
        target_id=str(event_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/safety", ok="已标记为已展示转介")


# ---------------------------------------------------------------------------
# 模块 6：内容库管理（知识条目 CRUD + 黄金评测触发）
# ---------------------------------------------------------------------------


@router.get("/admin/knowledge", response_class=HTMLResponse)
async def admin_knowledge(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    entries = (
        await db.scalars(
            select(KnowledgeEntry).order_by(KnowledgeEntry.updated_at.desc()).limit(200)
        )
    ).all()
    return templates.TemplateResponse(
        request=request,
        name="knowledge.html",
        context=_ctx(request, "knowledge", entries=entries, eval_state=get_eval_state()),
    )


@router.post("/admin/knowledge/eval/run")
async def admin_knowledge_eval_run(request: Request):
    """手动触发黄金评测（运行中拒绝重复触发）。"""
    guard = _guard(request)
    if guard:
        return guard
    if trigger_eval():
        return _redirect("/admin/knowledge", ok="黄金评测已在后台触发")
    return _redirect("/admin/knowledge", err="评测已在运行中，或当前环境无法触发")


@router.post("/admin/knowledge/create")
async def admin_knowledge_create(
    request: Request,
    source_type: str = Form(...),
    lens_id: str = Form(...),
    title: str = Form(...),
    language: str = Form("en"),
    version: str = Form("v1"),
    status: str = Form(...),
    content: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    """新建知识条目；变更后自动触发黄金评测回归（文档「九、6」）。"""
    guard = _guard(request)
    if guard:
        return guard
    try:
        KnowledgeSourceType(source_type)
    except ValueError:
        return _redirect("/admin/knowledge", err="非法的条目类型")
    try:
        KnowledgeStatus(status)
    except ValueError:
        return _redirect("/admin/knowledge", err="非法的条目状态")
    db.add(
        KnowledgeEntry(
            source_type=source_type,
            lens_id=lens_id.strip(),
            title=title.strip(),
            content=content,
            language=language.strip() or "en",
            version=version.strip() or "v1",
            status=status,
        )
    )
    await write_audit(
        db,
        action="knowledge_create",
        target_type="knowledge_entry",
        detail={"title": title.strip()},
        ip=client_ip(request),
    )
    await db.commit()
    trigger_eval()
    return _redirect("/admin/knowledge", ok=f"已创建条目「{title.strip()}」，黄金评测已触发")


@router.post("/admin/knowledge/{entry_id}")
async def admin_knowledge_update(
    entry_id: UUID,
    request: Request,
    status: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    """更新条目状态（draft / active / retired 行内编辑）。"""
    guard = _guard(request)
    if guard:
        return guard
    entry = await db.get(KnowledgeEntry, entry_id)
    if entry is None:
        return _redirect("/admin/knowledge", err="条目不存在")
    try:
        KnowledgeStatus(status)
    except ValueError:
        return _redirect("/admin/knowledge", err="非法的条目状态")
    entry.status = status
    await write_audit(
        db,
        action="knowledge_update_status",
        target_type="knowledge_entry",
        target_id=str(entry_id),
        detail={"status": status},
        ip=client_ip(request),
    )
    await db.commit()
    trigger_eval()
    return _redirect("/admin/knowledge", ok="条目状态已更新，黄金评测已触发")


@router.post("/admin/knowledge/{entry_id}/delete")
async def admin_knowledge_delete(
    entry_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    guard = _guard(request)
    if guard:
        return guard
    entry = await db.get(KnowledgeEntry, entry_id)
    if entry is None:
        return _redirect("/admin/knowledge", err="条目不存在")
    title = entry.title
    await db.delete(entry)
    await write_audit(
        db,
        action="knowledge_delete",
        target_type="knowledge_entry",
        target_id=str(entry_id),
        detail={"title": title},
        ip=client_ip(request),
    )
    await db.commit()
    trigger_eval()
    return _redirect("/admin/knowledge", ok=f"已删除条目「{title}」，黄金评测已触发")


# ---------------------------------------------------------------------------
# 模块 7：配置中心（只读配置 + 危机转介资源维护）
# ---------------------------------------------------------------------------


def _mask(value: str) -> str:
    """敏感值掩码：保留首尾 4 位，其余以 **** 替代。"""
    if not value:
        return "（未设置）"
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}****{value[-4:]}"


def _mask_database_url(value: str) -> str:
    """数据库连接串掩码：仅保留 scheme，隐藏凭据与主机。"""
    if not value:
        return "（未设置）"
    scheme, _, _rest = value.partition("://")
    return f"{scheme}://****"


# 敏感键名标记：名称含以下片段即视为敏感（值掩码展示）
_SENSITIVE_MARKERS = ("KEY", "SECRET", "PASSWORD", "TOKEN")


def _mask_env_value(name: str, value: str) -> str:
    """按配置项名决定展示值：DATABASE_URL 仅留 scheme，敏感键掩码，其余原样。"""
    upper = name.upper()
    if upper == "DATABASE_URL":
        return _mask_database_url(value)
    if any(marker in upper for marker in _SENSITIVE_MARKERS):
        return _mask(value)
    return value


def _read_env_entries() -> list[dict]:
    """解析 backend/.env 全部条目（保留分区注释，敏感值掩码）。

    返回按文件原始顺序排列的行：注释为 {"kind": "comment", "text": ...}，
    配置项为 {"kind": "entry", "name": ..., "value": ...}；空行跳过。
    """
    if not _ENV_FILE.is_file():
        return []
    entries: list[dict] = []
    for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            entries.append({"kind": "comment", "text": stripped.lstrip("#").strip()})
            continue
        name, sep, raw = line.partition("=")
        if not sep:
            entries.append({"kind": "comment", "text": stripped})
            continue
        key = name.strip()
        value = raw.strip()
        entries.append(
            {
                "kind": "entry",
                "name": key,
                "value": _mask_env_value(key, value) if value else "（未设置）",
            }
        )
    return entries


@router.get("/admin/settings", response_class=HTMLResponse)
async def admin_settings(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    referrals = (
        await db.scalars(
            select(ReferralResource).order_by(ReferralResource.country, ReferralResource.name)
        )
    ).all()
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context=_ctx(request, "settings", env_entries=_read_env_entries(), referrals=referrals),
    )


@router.post("/admin/referrals/create")
async def admin_referral_create(
    request: Request,
    country: str = Form(...),
    region_label: str = Form(...),
    name: str = Form(...),
    contact: str = Form(...),
    url: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    guard = _guard(request)
    if guard:
        return guard
    db.add(
        ReferralResource(
            country=country.strip().upper(),
            region_label=region_label.strip(),
            name=name.strip(),
            contact=contact.strip(),
            url=url.strip(),
            is_active=True,
        )
    )
    await write_audit(
        db,
        action="referral_create",
        target_type="referral_resource",
        detail={"name": name.strip()},
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/settings", ok=f"已新增转介资源「{name.strip()}」")


@router.post("/admin/referrals/{resource_id}")
async def admin_referral_update(
    resource_id: UUID,
    request: Request,
    country: str = Form(...),
    region_label: str = Form(...),
    name: str = Form(...),
    contact: str = Form(...),
    url: str = Form(...),
    is_active: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
):
    guard = _guard(request)
    if guard:
        return guard
    resource = await db.get(ReferralResource, resource_id)
    if resource is None:
        return _redirect("/admin/settings", err="转介资源不存在")
    resource.country = country.strip().upper()
    resource.region_label = region_label.strip()
    resource.name = name.strip()
    resource.contact = contact.strip()
    resource.url = url.strip()
    resource.is_active = is_active is not None  # checkbox 未勾选时字段缺省
    await write_audit(
        db,
        action="referral_update",
        target_type="referral_resource",
        target_id=str(resource_id),
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/settings", ok="转介资源已更新")


@router.post("/admin/referrals/{resource_id}/delete")
async def admin_referral_delete(
    resource_id: UUID, request: Request, db: AsyncSession = Depends(get_db)
):
    guard = _guard(request)
    if guard:
        return guard
    resource = await db.get(ReferralResource, resource_id)
    if resource is None:
        return _redirect("/admin/settings", err="转介资源不存在")
    name = resource.name
    await db.delete(resource)
    await write_audit(
        db,
        action="referral_delete",
        target_type="referral_resource",
        target_id=str(resource_id),
        detail={"name": name},
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/settings", ok=f"已删除转介资源「{name}」")


# ---------------------------------------------------------------------------
# 模块 7b：AI 配置（LLM 网关 / ASR / RAG / 功能开关）
#
# 保存口径：写回 backend/.env（保留注释与既有顺序）+ 内存热更新 settings，
# 并重置 LLM provider 单例，立即生效且重启后保留。梦境解读为核心功能，
# 不受功能开关控制；开关仅涵盖 ASR / 暴击句 / RAG 等可降级能力。
# ---------------------------------------------------------------------------

# AI 配置页管理的字段与表单类型：bool = 复选框，其余按类型解析后热更新内存
_AI_FIELDS: tuple[tuple[str, str], ...] = (
    # 功能开关
    ("asr_enabled", "bool"),
    ("share_punchline_enabled", "bool"),
    ("rag_enabled", "bool"),
    # LLM 网关
    ("llm_provider", "str"),
    ("llm_api_key", "str"),
    ("llm_base_url", "str"),
    ("llm_model_small", "str"),
    ("llm_model_small_fallback", "str"),
    ("llm_model_medium", "str"),
    ("llm_model_medium_fallback", "str"),
    ("llm_model_large", "str"),
    ("llm_model_large_fallback", "str"),
    ("llm_timeout_seconds", "float"),
    ("llm_monthly_budget_usd", "float"),
    ("llm_temperature_structured", "float"),
    ("llm_temperature_chat", "float"),
    ("llm_user_rate_limit_per_minute", "int"),
    # 语音转写 ASR
    ("asr_provider", "str"),
    ("asr_api_key", "str"),
    ("asr_base_url", "str"),
    ("asr_model", "str"),
    ("asr_timeout_seconds", "float"),
    ("asr_volc_api_key", "str"),
    ("asr_volc_app_key", "str"),
    ("asr_volc_access_key", "str"),
    ("asr_volc_resource_id", "str"),
    ("asr_volc_language", "str"),
    ("asr_volc_base_url", "str"),
    # RAG 记忆检索
    ("rag_embedding_api_key", "str"),
    ("rag_embedding_base_url", "str"),
    ("rag_embedding_model", "str"),
    ("rag_embedding_timeout_seconds", "float"),
    ("rag_top_k", "int"),
    ("rag_recency_weight", "float"),
)

# provider 枚举白名单：决定采用哪套凭据，非法值会在运行期报错，保存时先拦截
_LLM_PROVIDERS = ("mock", "openai_compatible")
_ASR_PROVIDERS = ("mock", "openai_compatible", "volcengine")


def _coerce_ai_value(kind: str, raw: str | None):
    """按字段类型解析表单值；bool 为复选框（缺省 = False，即关闭）。"""
    if kind == "bool":
        return raw is not None
    value = (raw or "").strip()
    if kind == "int":
        return int(value)
    if kind == "float":
        return float(value)
    return value


def _update_env_file(updates: dict[str, str]) -> None:
    """将配置写回 .env：保留注释、原键名与既有顺序，缺失键以大写追加到文件末尾。"""
    lines: list[str] = []
    if _ENV_FILE.is_file():
        lines = _ENV_FILE.read_text(encoding="utf-8").splitlines()
    remaining = {name.upper(): value for name, value in updates.items()}
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        original_key = stripped.split("=", 1)[0].strip()
        if original_key.upper() in remaining:
            value = remaining.pop(original_key.upper())
            lines[index] = f"{original_key}={value}"
    if remaining:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("# ---- 管理后台 AI 配置页更新 ----")
        for name, value in remaining.items():
            lines.append(f"{name}={value}")
    _ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


@router.get("/admin/ai", response_class=HTMLResponse)
async def admin_ai(request: Request):
    """AI 配置编辑页（LLM 网关 / ASR / RAG / 功能开关）。"""
    guard = _guard(request)
    if guard:
        return guard
    return templates.TemplateResponse(
        request=request, name="ai.html", context=_ctx(request, "ai", cfg=settings)
    )


@router.post("/admin/ai")
async def admin_ai_update(request: Request, db: AsyncSession = Depends(get_db)):
    """保存 AI 配置：校验 → 写回 .env → 内存热更新 → 重置 provider 单例 → 审计。"""
    guard = _guard(request)
    if guard:
        return guard
    form = await request.form()
    parsed: list[tuple[str, object]] = []
    for field, kind in _AI_FIELDS:
        raw = form.get(field)
        try:
            value = _coerce_ai_value(kind, raw if isinstance(raw, str) else None)
        except ValueError:
            return _redirect("/admin/ai", err=f"字段 {field} 取值非法（需为{'整数' if kind == 'int' else '数字'}）")
        parsed.append((field, value))
    values = dict(parsed)
    if values["llm_provider"] not in _LLM_PROVIDERS:
        return _redirect("/admin/ai", err="LLM_PROVIDER 仅支持 mock / openai_compatible")
    if values["asr_provider"] not in _ASR_PROVIDERS:
        return _redirect("/admin/ai", err="ASR_PROVIDER 仅支持 mock / openai_compatible / volcengine")
    # 写回 .env：bool → true/false，其余 str 化
    updates = {
        field: ("true" if value else "false") if isinstance(value, bool) else str(value)
        for field, value in parsed
    }
    _update_env_file(updates)
    # 内存热更新：调用时读 settings 的服务（gateway / asr / rag / share）立即生效
    for field, value in parsed:
        setattr(settings, field, value)
    set_provider(None)  # 重置 LLM provider 单例，下次调用按新配置构建
    await write_audit(
        db,
        action="ai_config_update",
        target_type="ai_config",
        detail={"fields": sorted(updates)},
        ip=client_ip(request),
    )
    await db.commit()
    return _redirect("/admin/ai", ok="AI 配置已保存至 .env 并立即生效")


# ---------------------------------------------------------------------------
# 模块 8：运维监控（LLM 调用质量 / 队列 / 告警测试）
# ---------------------------------------------------------------------------


@router.get("/admin/ops", response_class=HTMLResponse)
async def admin_ops(request: Request, db: AsyncSession = Depends(get_db)):
    guard = _guard(request)
    if guard:
        return guard
    rows = (
        await db.execute(
            select(
                LlmCall.task,
                func.count().label("calls"),
                func.sum(case((LlmCall.status != "ok", 1), else_=0)).label("errors"),
                func.sum(case((LlmCall.fallback_used.is_(True), 1), else_=0)).label("fallbacks"),
                func.avg(LlmCall.latency_ms).label("avg_latency"),
                func.coalesce(func.sum(LlmCall.cost_usd), 0.0).label("cost"),
            )
            .group_by(LlmCall.task)
            .order_by(func.count().desc())
        )
    ).all()
    total_calls = sum(int(row.calls) for row in rows)
    total_errors = sum(int(row.errors or 0) for row in rows)
    total_fallbacks = sum(int(row.fallbacks or 0) for row in rows)
    # SQLite 无 percentile_cont：P95 取延迟列表 Python 排序计算
    latencies = sorted(
        (await db.scalars(select(LlmCall.latency_ms).where(LlmCall.latency_ms.is_not(None)))).all()
    )
    if latencies:
        idx = max(0, math.ceil(len(latencies) * 0.95) - 1)
        p95_latency = float(latencies[idx])
        avg_latency = sum(float(v) for v in latencies) / len(latencies)
    else:
        p95_latency = 0.0
        avg_latency = 0.0
    ops = {
        "total_calls": total_calls,
        "error_rate": (total_errors / total_calls) if total_calls else 0.0,
        "fallback_rate": (total_fallbacks / total_calls) if total_calls else 0.0,
        "avg_latency_ms": avg_latency,
        "p95_latency_ms": p95_latency,
        "tasks": [
            {
                "task": row.task,
                "calls": int(row.calls),
                "errors": int(row.errors or 0),
                "fallbacks": int(row.fallbacks or 0),
                "avg_latency_ms": float(row.avg_latency or 0.0),
                "cost_usd": float(row.cost or 0.0),
            }
            for row in rows
        ],
    }
    return templates.TemplateResponse(
        request=request,
        name="ops.html",
        context=_ctx(
            request,
            "ops",
            ops=ops,
            sentry_url=settings.sentry_url,
            webhook_configured=bool(settings.alert_webhook_url),
        ),
    )


@router.post("/admin/alerts/test")
async def admin_alerts_test(request: Request, back: str = Form("/admin")):
    """发送测试告警到 Webhook（验收标准「红线告警 Webhook 联通」）。"""
    guard = _guard(request)
    if guard:
        return guard
    sent = await send_alert_webhook("[Dream Diary] 测试告警：来自管理后台的手动测试消息")
    target = back if back in _BACK_PATHS else "/admin"
    if sent:
        return _redirect(target, ok="测试告警已发送至 Webhook")
    return _redirect(target, err="发送失败：未配置 ALERT_WEBHOOK_URL 或接收端不可达")
