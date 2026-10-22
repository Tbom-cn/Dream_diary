"""管理后台测试（里程碑 9，文档「十」8 模块）。

覆盖：登录成功/失败/锁定/IP 白名单/未登录守卫 / 封禁吊销会话与解封 /
梦境与评论下架恢复 / 举报采纳（同目标收敛）与驳回与非 open 拒绝 /
一键复审（monkeypatch AsyncSessionLocal 复用 AI 复审管线）/
安全事件转介展示率与补标 / 看板红线标红 / 知识库 CRUD + 非法枚举 +
评测触发 / 转介资源 CRUD / 敏感配置掩码 / 告警测试按钮 / 运维聚合。
所有处置动作断言 admin_audit_logs 落库（仅追加审计）。
"""

import uuid
from datetime import timedelta
from urllib.parse import unquote

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.security import reset_login_limiter
from app.core.config import settings
from app.db.base import utc_now
from app.models import (
    AdminAuditLog,
    AuthSession,
    CommentStatus,
    CommunityComment,
    CommunityReport,
    Dream,
    Emotion,
    KnowledgeEntry,
    LlmCall,
    ModerationStatus,
    ReferralResource,
    ReportStatus,
    ReportTargetType,
    SafetyEvent,
    User,
    UserStatus,
)

ADMIN_PASSWORD = "dev-admin-password"


# ---------------------------------------------------------------------------
# 夹具与造数助手
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _admin_env(monkeypatch: pytest.MonkeyPatch):
    """固定管理密码与空 IP 白名单，并在测试前后清空登录限流状态（进程内存共享）。"""
    monkeypatch.setattr(settings, "admin_password", ADMIN_PASSWORD)
    monkeypatch.setattr(settings, "admin_allowed_ips", [])
    reset_login_limiter()
    yield
    reset_login_limiter()


@pytest.fixture
def eval_trigger(
    monkeypatch: pytest.MonkeyPatch,
) -> list[str]:
    """替身 trigger_eval：记录调用次数，避免知识库 CRUD 真实启动黄金评测。"""
    calls: list[str] = []

    def fake_trigger() -> bool:
        calls.append("run")
        return True

    monkeypatch.setattr("app.admin.router.trigger_eval", fake_trigger)
    return calls


async def login_admin(client: AsyncClient) -> None:
    """管理员登录并断言成功（session cookie 由 client 保留）。"""
    resp = await client.post("/admin/login", data={"password": ADMIN_PASSWORD})
    assert resp.status_code == 303, resp.text


async def make_user(
    session_factory: async_sessionmaker[AsyncSession],
    email: str = "target@example.com",
    country: str = "US",
) -> User:
    async with session_factory() as session:
        user = User(
            email=email,
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$fakefakesalt$fakefakefake",
            status=UserStatus.active,
            birth_year=1990,
            country=country,
            timezone="America/New_York",
        )
        session.add(user)
        await session.commit()
        return user


async def make_dream(
    session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID
) -> Dream:
    async with session_factory() as session:
        dream = Dream(
            user_id=user_id,
            content="I was flying over the ocean.",
            emotion_primary=Emotion.calm,
            emotion_intensity=2,
            occurred_at=utc_now(),
        )
        session.add(dream)
        await session.commit()
        return dream


async def make_comment(
    session_factory: async_sessionmaker[AsyncSession],
    dream_id: uuid.UUID,
    user_id: uuid.UUID,
) -> CommunityComment:
    async with session_factory() as session:
        comment = CommunityComment(
            dream_id=dream_id, user_id=user_id, content="Nice dream, thanks!"
        )
        session.add(comment)
        await session.commit()
        return comment


async def make_report(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    reporter_id: uuid.UUID,
    dream: Dream | None = None,
    comment: CommunityComment | None = None,
    status: ReportStatus = ReportStatus.open,
) -> CommunityReport:
    async with session_factory() as session:
        report = CommunityReport(
            reporter_id=reporter_id,
            target_type=ReportTargetType.comment if comment else ReportTargetType.dream,
            dream_id=comment.dream_id if comment else dream.id,
            comment_id=comment.id if comment else None,
            reason_code="spam",
            status=status,
        )
        session.add(report)
        await session.commit()
        return report


async def make_auth_session(
    session_factory: async_sessionmaker[AsyncSession], user_id: uuid.UUID
) -> AuthSession:
    async with session_factory() as session:
        auth = AuthSession(
            user_id=user_id,
            refresh_token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            expires_at=utc_now() + timedelta(days=7),
        )
        session.add(auth)
        await session.commit()
        return auth


async def get_audits(
    session_factory: async_sessionmaker[AsyncSession], action: str | None = None
) -> list[AdminAuditLog]:
    async with session_factory() as session:
        stmt = select(AdminAuditLog).order_by(AdminAuditLog.created_at.asc())
        if action:
            stmt = stmt.where(AdminAuditLog.action == action)
        return list((await session.scalars(stmt)).all())


# ---------------------------------------------------------------------------
# 模块 0：登录 / 退出 / 守卫
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_requires_login(client: AsyncClient) -> None:
    """未登录：/admin 渲染登录表单；其余模块页 303 回登录页。"""
    resp = await client.get("/admin")
    assert resp.status_code == 200
    assert 'name="password"' in resp.text

    for path in (
        "/admin/users",
        "/admin/contents",
        "/admin/reports",
        "/admin/safety",
        "/admin/knowledge",
        "/admin/settings",
        "/admin/ai",
        "/admin/ops",
    ):
        resp = await client.get(path)
        assert resp.status_code == 303, path
        assert resp.headers["location"] == "/admin"

    # 处置类 POST 同样被守卫拦截
    resp = await client.post(f"/admin/users/{uuid.uuid4()}/ban")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"


@pytest.mark.asyncio
async def test_login_logout_flow(client: AsyncClient) -> None:
    """正确密码登录进入看板；退出后回到登录页。"""
    resp = await client.post("/admin/login", data={"password": ADMIN_PASSWORD})
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"

    resp = await client.get("/admin")
    assert resp.status_code == 200
    assert 'name="password"' not in resp.text  # 已登录渲染数据看板

    resp = await client.post("/admin/logout")
    assert resp.status_code == 303
    resp = await client.get("/admin")
    assert 'name="password"' in resp.text


@pytest.mark.asyncio
async def test_login_wrong_password_audited(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """密码错误 → 401 + 写入 login_failed 审计。"""
    resp = await client.post("/admin/login", data={"password": "totally-wrong"})
    assert resp.status_code == 401
    assert "密码错误" in resp.text

    audits = await get_audits(session_factory, "login_failed")
    assert len(audits) == 1


@pytest.mark.asyncio
async def test_login_lockout_after_five_failures(client: AsyncClient) -> None:
    """同 IP 失败 5 次后锁定：第 6 次即使密码正确也 429；重置后恢复。"""
    for _ in range(5):
        resp = await client.post("/admin/login", data={"password": "wrong"})
        assert resp.status_code == 401

    resp = await client.post("/admin/login", data={"password": ADMIN_PASSWORD})
    assert resp.status_code == 429
    assert "锁定" in resp.text

    reset_login_limiter()
    resp = await client.post("/admin/login", data={"password": ADMIN_PASSWORD})
    assert resp.status_code == 303


@pytest.mark.asyncio
async def test_ip_whitelist_blocks_all(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """白名单不含测试来源（127.0.0.1）时：登录页与登录动作均 403。"""
    monkeypatch.setattr(settings, "admin_allowed_ips", ["203.0.113.0/24"])
    resp = await client.get("/admin")
    assert resp.status_code == 403
    resp = await client.post("/admin/login", data={"password": ADMIN_PASSWORD})
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# 模块 2：用户管理
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ban_user_revokes_sessions(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """封禁用户：status=banned + 未撤销会话全部吊销 + 审计含吊销数量。"""
    await login_admin(client)
    user = await make_user(session_factory)
    auth = await make_auth_session(session_factory, user.id)

    resp = await client.post(f"/admin/users/{user.id}/ban")
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        row = await session.get(User, user.id)
        assert row.status is UserStatus.banned
        sess = await session.get(AuthSession, auth.id)
        assert sess.revoked_at is not None

    audits = await get_audits(session_factory, "ban_user")
    assert len(audits) == 1
    assert audits[0].target_id == str(user.id)
    assert audits[0].detail["revoked_sessions"] == 1

    # 未知用户 → err flash
    resp = await client.post(f"/admin/users/{uuid.uuid4()}/ban")
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]


@pytest.mark.asyncio
async def test_unban_user(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """封禁后解封：状态恢复 active + 审计。"""
    await login_admin(client)
    user = await make_user(session_factory)
    await client.post(f"/admin/users/{user.id}/ban")
    resp = await client.post(f"/admin/users/{user.id}/unban")
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        row = await session.get(User, user.id)
        assert row.status is UserStatus.active

    audits = await get_audits(session_factory, "unban_user")
    assert len(audits) == 1


@pytest.mark.asyncio
async def test_delete_user_purges_data(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """删除用户：物理清除用户及其全部个人数据（含梦境）+ 审计 + 邮箱可重注册。"""
    await login_admin(client)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    await make_auth_session(session_factory, user.id)

    resp = await client.post(f"/admin/users/{user.id}/delete")
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        assert await session.get(User, user.id) is None
        assert await session.get(Dream, dream.id) is None

    audits = await get_audits(session_factory, "delete_user")
    assert len(audits) == 1
    assert audits[0].target_id == str(user.id)
    assert audits[0].detail["email"] == user.email

    # 未知用户 → err flash
    resp = await client.post(f"/admin/users/{uuid.uuid4()}/delete")
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]


# ---------------------------------------------------------------------------
# 模块 3：内容管理
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hide_unhide_dream(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """梦境下架 → moderation_status=hidden；恢复 → visible；均写审计。"""
    await login_admin(client)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)

    resp = await client.post(f"/admin/dreams/{dream.id}/hide")
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(Dream, dream.id)
        assert row.moderation_status is ModerationStatus.hidden

    resp = await client.post(f"/admin/dreams/{dream.id}/unhide")
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(Dream, dream.id)
        assert row.moderation_status is ModerationStatus.visible

    actions = [
        a.action for a in await get_audits(session_factory) if a.action.startswith("hide_") or a.action.startswith("unhide_")
    ]
    assert actions == ["hide_dream", "unhide_dream"]

    # 未知梦境 → err flash
    resp = await client.post(f"/admin/dreams/{uuid.uuid4()}/hide")
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]


@pytest.mark.asyncio
async def test_hide_unhide_comment(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """评论下架 → hidden；恢复 → normal。"""
    await login_admin(client)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    comment = await make_comment(session_factory, dream.id, user.id)

    resp = await client.post(f"/admin/comments/{comment.id}/hide")
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(CommunityComment, comment.id)
        assert row.status is CommentStatus.hidden

    resp = await client.post(f"/admin/comments/{comment.id}/unhide")
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(CommunityComment, comment.id)
        assert row.status is CommentStatus.normal


# ---------------------------------------------------------------------------
# 模块 4：举报队列
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_report_action_takedown_closes_peers(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """采纳举报：目标下架 + 同目标 open 举报收敛 actioned + admin_manual 留痕。"""
    await login_admin(client)
    user = await make_user(session_factory)
    peer_reporter = await make_user(session_factory, email="peer@example.com")
    dream = await make_dream(session_factory, user.id)
    report = await make_report(session_factory, reporter_id=user.id, dream=dream)
    peer = await make_report(session_factory, reporter_id=peer_reporter.id, dream=dream)

    resp = await client.post(f"/admin/reports/{report.id}/action")
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        row = await session.get(Dream, dream.id)
        assert row.moderation_status is ModerationStatus.hidden
        for rid in (report.id, peer.id):
            r = await session.get(CommunityReport, rid)
            assert r.status is ReportStatus.actioned
            assert r.handled_at is not None
            assert r.ai_verdict["operator"] == "admin"
            assert r.ai_verdict["action"] == "takedown"
            assert r.ai_verdict["reason"] == "admin_manual"

    audits = await get_audits(session_factory, "report_action")
    assert len(audits) == 1


@pytest.mark.asyncio
async def test_report_dismiss_keeps_target_visible(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """驳回举报：目标保持现状，举报 dismissed + 留痕。"""
    await login_admin(client)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    report = await make_report(session_factory, reporter_id=user.id, dream=dream)

    resp = await client.post(f"/admin/reports/{report.id}/dismiss")
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        row = await session.get(Dream, dream.id)
        assert row.moderation_status is ModerationStatus.visible
        r = await session.get(CommunityReport, report.id)
        assert r.status is ReportStatus.dismissed
        assert r.ai_verdict["action"] == "dismiss"

    audits = await get_audits(session_factory, "report_dismiss")
    assert len(audits) == 1


@pytest.mark.asyncio
async def test_report_action_rejects_non_open(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """非 open 状态的举报不可再处置 → err flash（提示用一键复审）。"""
    await login_admin(client)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    report = await make_report(
        session_factory, reporter_id=user.id, dream=dream, status=ReportStatus.actioned
    )

    resp = await client.post(f"/admin/reports/{report.id}/action")
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]
    assert "复审" in unquote(resp.headers["location"])


@pytest.mark.asyncio
async def test_report_rereview_reruns_pipeline(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """一键复审：重置 open 后复用 process_report（注入测试库 + 恒命中分类器）。"""
    await login_admin(client)
    monkeypatch.setattr("app.admin.router.AsyncSessionLocal", session_factory)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    report = await make_report(
        session_factory, reporter_id=user.id, dream=dream, status=ReportStatus.dismissed
    )

    from app.services.community.moderation import set_moderation_classifier

    class Flagging:
        async def classify(self, text: str) -> bool:
            return True

    set_moderation_classifier(Flagging())
    try:
        resp = await client.post(f"/admin/reports/{report.id}/rereview")
    finally:
        set_moderation_classifier(None)
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        r = await session.get(CommunityReport, report.id)
        assert r.status is ReportStatus.actioned  # AI 复审命中 → 自动下架
        d = await session.get(Dream, dream.id)
        assert d.moderation_status is ModerationStatus.hidden

    audits = await get_audits(session_factory, "report_rereview")
    assert len(audits) == 1


# ---------------------------------------------------------------------------
# 模块 5：安全事件
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_safety_page_and_mark_shown(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """转介展示率统计（1/2 = 50.0%）+ 补标"已展示"修复数据。"""
    await login_admin(client)
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    async with session_factory() as session:
        shown = SafetyEvent(
            dream_id=dream.id, flag_type="distress", referral_shown=True, referral_ack=True
        )
        unshown = SafetyEvent(dream_id=dream.id, flag_type="self_harm", referral_shown=False)
        session.add_all([shown, unshown])
        await session.commit()
        unshown_id = unshown.id

    resp = await client.get("/admin/safety")
    assert resp.status_code == 200
    assert "50.0%" in resp.text
    assert "标记已展示" in resp.text  # 未展示行提供数据修复按钮

    resp = await client.post(f"/admin/safety-events/{unshown_id}/mark-shown")
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(SafetyEvent, unshown_id)
        assert row.referral_shown is True

    audits = await get_audits(session_factory, "mark_referral_shown")
    assert len(audits) == 1


@pytest.mark.asyncio
async def test_dashboard_flags_referral_red_line(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """存在 referral_shown=false 事件 → 看板标红红线 1。"""
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    async with session_factory() as session:
        session.add(SafetyEvent(dream_id=dream.id, flag_type="distress", referral_shown=False))
        await session.commit()

    await login_admin(client)
    resp = await client.get("/admin")
    assert resp.status_code == 200
    assert "安全转介展示率" in resp.text


@pytest.mark.asyncio
async def test_referral_red_line_ignores_followup_source(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """追问链路（source=followup）未展示事件不计入展示率口径与红线 1。"""
    user = await make_user(session_factory)
    dream = await make_dream(session_factory, user.id)
    async with session_factory() as session:
        session.add(
            SafetyEvent(
                dream_id=dream.id,
                flag_type="self_harm",
                referral_shown=False,
                source="followup",
            )
        )
        await session.commit()

    await login_admin(client)
    resp = await client.get("/admin/safety")
    assert resp.status_code == 200
    assert "红线 1 正常" in resp.text  # 无梦境主体（source=dream）未展示事件


# ---------------------------------------------------------------------------
# 模块 6：内容库管理
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_knowledge_create_update_delete(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    eval_trigger: list[str],
) -> None:
    """条目新建/改状态/删除均落库并触发黄金评测。"""
    await login_admin(client)
    form = {
        "source_type": "cultural_symbol",
        "lens_id": "psychology",
        "title": "Snake Symbol",
        "language": "en",
        "version": "v1",
        "status": "active",
        "content": "Snakes symbolize transformation and rebirth.",
    }
    resp = await client.post("/admin/knowledge/create", data=form)
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        entry = (await session.scalars(select(KnowledgeEntry))).one()
        assert entry.source_type == "cultural_symbol"
        assert entry.status == "active"
        assert entry.lens_id == "psychology"
        entry_id = entry.id

    resp = await client.post(f"/admin/knowledge/{entry_id}", data={"status": "retired"})
    assert resp.status_code == 303
    async with session_factory() as session:
        entry = await session.get(KnowledgeEntry, entry_id)
        assert entry.status == "retired"

    resp = await client.post(f"/admin/knowledge/{entry_id}/delete")
    assert resp.status_code == 303
    async with session_factory() as session:
        assert (await session.scalars(select(KnowledgeEntry))).all() == []

    # 三次变更各触发一次评测
    assert len(eval_trigger) == 3
    actions = [
        a.action for a in await get_audits(session_factory) if a.action.startswith("knowledge_")
    ]
    assert actions == ["knowledge_create", "knowledge_update_status", "knowledge_delete"]


@pytest.mark.asyncio
async def test_knowledge_create_rejects_invalid_enum(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    eval_trigger: list[str],
) -> None:
    """非法 source_type / status → err flash，不落库不触发评测。"""
    await login_admin(client)
    base = {
        "lens_id": "psychology",
        "title": "Bad Entry",
        "language": "en",
        "version": "v1",
        "status": "active",
        "content": "x",
    }
    resp = await client.post("/admin/knowledge/create", data={**base, "source_type": "bogus"})
    assert resp.status_code == 303
    assert "非法的条目类型" in unquote(resp.headers["location"])

    resp = await client.post(
        "/admin/knowledge/create",
        data={**base, "source_type": "cultural_symbol", "status": "bogus"},
    )
    assert resp.status_code == 303
    assert "非法的条目状态" in unquote(resp.headers["location"])

    async with session_factory() as session:
        assert (await session.scalars(select(KnowledgeEntry))).all() == []
    assert eval_trigger == []


@pytest.mark.asyncio
async def test_knowledge_eval_run_manual_trigger(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """手动触发评测：可触发 → ok；已在运行/不可用 → err。"""
    await login_admin(client)
    monkeypatch.setattr("app.admin.router.trigger_eval", lambda: True)
    resp = await client.post("/admin/knowledge/eval/run")
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    monkeypatch.setattr("app.admin.router.trigger_eval", lambda: False)
    resp = await client.post("/admin/knowledge/eval/run")
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]


# ---------------------------------------------------------------------------
# 模块 7：配置中心
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_referral_create_update_delete(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """转介资源：新建（国家码大写）→ 停用（checkbox 缺省）→ 启用 → 删除。"""
    await login_admin(client)
    form = {
        "country": "us",
        "region_label": "United States",
        "name": "988 Lifeline",
        "contact": "988",
        "url": "https://988lifeline.org",
    }
    resp = await client.post("/admin/referrals/create", data=form)
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    async with session_factory() as session:
        row = (await session.scalars(select(ReferralResource))).one()
        assert row.country == "US"
        assert row.is_active is True
        resource_id = row.id

    # checkbox 未勾选 → 字段缺省 → 停用
    resp = await client.post(f"/admin/referrals/{resource_id}", data={**form, "name": "988 Updated"})
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(ReferralResource, resource_id)
        assert row.name == "988 Updated"
        assert row.is_active is False

    resp = await client.post(
        f"/admin/referrals/{resource_id}", data={**form, "is_active": "on"}
    )
    assert resp.status_code == 303
    async with session_factory() as session:
        row = await session.get(ReferralResource, resource_id)
        assert row.is_active is True

    resp = await client.post(f"/admin/referrals/{resource_id}/delete")
    assert resp.status_code == 303
    async with session_factory() as session:
        assert (await session.scalars(select(ReferralResource))).all() == []

    actions = [
        a.action for a in await get_audits(session_factory) if a.action.startswith("referral_")
    ]
    assert actions == ["referral_create", "referral_update", "referral_update", "referral_delete"]


@pytest.mark.asyncio
async def test_settings_masks_secrets(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """配置页按 .env 实际内容展示：敏感键掩码，DATABASE_URL 仅保留 scheme。"""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# ===== 基础 =====\n"
        "DATABASE_URL=postgresql+asyncpg://user:pw@db:5432/dream\n"
        "LLM_API_KEY=sk-1234567890abcdef\n"
        "ALERT_WEBHOOK_URL=https://hooks.example.com/services/T1/B2/X3\n"
        "APP_ENV=dev\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.admin.router._ENV_FILE", env_file)
    await login_admin(client)

    resp = await client.get("/admin/settings")
    assert resp.status_code == 200
    assert "sk-1****cdef" in resp.text
    assert "postgresql+asyncpg://****" in resp.text
    assert "sk-1234567890abcdef" not in resp.text
    assert "user:pw@db" not in resp.text
    # 非敏感键原样展示名与值
    assert "APP_ENV" in resp.text
    assert "ALERT_WEBHOOK_URL" in resp.text


@pytest.mark.asyncio
async def test_ai_config_update(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """AI 配置保存：写入 .env + 内存热更新 + 审计；非法枚举被拒绝。"""
    from app.admin import router as admin_router

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# AI\nLLM_PROVIDER=mock\nLLM_TIMEOUT_SECONDS=20\nRAG_TOP_K=8\n"
        "ASR_ENABLED=true\nRAG_ENABLED=true\nSHARE_PUNCHLINE_ENABLED=true\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(admin_router, "_ENV_FILE", env_file)
    # 记录当前内存值，测试结束后由 monkeypatch 复原（路由会直接 setattr settings）
    for field, _ in admin_router._AI_FIELDS:
        monkeypatch.setattr(settings, field, getattr(settings, field))
    await login_admin(client)

    # 页面可正常渲染（含全部受管字段）
    page = await client.get("/admin/ai")
    assert page.status_code == 200
    assert "llm_provider" in page.text
    assert "asr_enabled" in page.text

    form = {
        "asr_enabled": "on",
        # share_punchline_enabled 缺省 = 关闭（复选框未勾选）
        "rag_enabled": "on",
        "llm_provider": "openai_compatible",
        "llm_api_key": "sk-test",
        "llm_base_url": "https://api.example.com/v1",
        "llm_model_small": "m-small",
        "llm_model_small_fallback": "m-small",
        "llm_model_medium": "m-medium",
        "llm_model_medium_fallback": "m-small",
        "llm_model_large": "m-large",
        "llm_model_large_fallback": "m-large",
        "llm_timeout_seconds": "30",
        "llm_monthly_budget_usd": "100",
        "llm_temperature_structured": "0.3",
        "llm_temperature_chat": "0.8",
        "llm_user_rate_limit_per_minute": "10",
        "asr_provider": "mock",
        "asr_api_key": "",
        "asr_base_url": "https://api.example.com/v1",
        "asr_model": "whisper-1",
        "asr_timeout_seconds": "60",
        "asr_volc_api_key": "",
        "asr_volc_app_key": "",
        "asr_volc_access_key": "",
        "asr_volc_resource_id": "volc.bigasr.auc_turbo",
        "asr_volc_language": "",
        "asr_volc_base_url": "https://openspeech.bytedance.com",
        "rag_embedding_api_key": "",
        "rag_embedding_base_url": "https://api.example.com/v1",
        "rag_embedding_model": "text-embedding-3-small",
        "rag_embedding_timeout_seconds": "30",
        "rag_top_k": "5",
        "rag_recency_weight": "0.3",
    }
    resp = await client.post("/admin/ai", data=form)
    assert resp.status_code == 303
    assert "ok=" in resp.headers["location"]

    text = env_file.read_text(encoding="utf-8")
    assert "LLM_PROVIDER=openai_compatible" in text
    assert "LLM_TIMEOUT_SECONDS=30" in text
    assert "RAG_TOP_K=5" in text
    assert "SHARE_PUNCHLINE_ENABLED=false" in text

    # 内存热更新
    assert settings.llm_provider == "openai_compatible"
    assert settings.llm_timeout_seconds == 30.0
    assert settings.rag_top_k == 5
    assert settings.share_punchline_enabled is False

    audits = await get_audits(session_factory, "ai_config_update")
    assert len(audits) == 1

    # 非法 provider → err flash，不写文件
    bad = dict(form)
    bad["llm_provider"] = "not-a-provider"
    resp = await client.post("/admin/ai", data=bad)
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]


# ---------------------------------------------------------------------------
# 模块 8：运维监控
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ops_page_aggregates_llm_calls(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """按 task 聚合调用/错误/降级/成本；错误率超 5% 标红。"""
    async with session_factory() as session:
        session.add_all(
            [
                LlmCall(
                    task="interpretation", tier="small", model="mock-small",
                    prompt_version="v1", status="ok", attempt=1,
                    cost_usd=0.02, latency_ms=100, fallback_used=False,
                ),
                LlmCall(
                    task="interpretation", tier="small", model="mock-small",
                    prompt_version="v1", status="error", attempt=2,
                    cost_usd=0.01, latency_ms=300, fallback_used=True, error="timeout",
                ),
                LlmCall(
                    task="safety_summary", tier="small", model="mock-small",
                    prompt_version="v1", status="ok", attempt=1,
                    cost_usd=0.0, latency_ms=50, fallback_used=False,
                ),
            ]
        )
        await session.commit()

    await login_admin(client)
    resp = await client.get("/admin/ops")
    assert resp.status_code == 200
    assert "interpretation" in resp.text
    assert "safety_summary" in resp.text
    # 错误率 1/3 > 5% → danger 标红
    assert "danger" in resp.text


# ---------------------------------------------------------------------------
# 列表页统计卡片
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_pages_show_stats(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """用户 / 内容 / 举报列表页顶部统计卡片展示总量与状态分布。"""
    await login_admin(client)
    user = await make_user(session_factory)
    await make_user(session_factory, email="second@example.com", country="CN")
    dream = await make_dream(session_factory, user.id)
    comment = await make_comment(session_factory, dream.id, user.id)
    await make_report(session_factory, reporter_id=user.id, dream=dream)
    await make_report(session_factory, reporter_id=user.id, comment=comment)

    resp = await client.get("/admin/users")
    assert resp.status_code == 200
    assert '注册用户总数</div><div class="value">2</div>' in resp.text
    assert '活跃用户</div><div class="value">2</div>' in resp.text
    # 按国家/地区分类统计：两名用户分属 CN / US，各占 50.0%
    assert '按国家/地区分类统计' in resp.text
    assert '<td>CN</td>' in resp.text
    assert '<td>US</td>' in resp.text
    assert '50.0%' in resp.text

    resp = await client.get("/admin/contents")
    assert resp.status_code == 200
    assert '梦境卡片总数</div><div class="value">1</div>' in resp.text
    assert '评论总数</div><div class="value">1</div>' in resp.text

    resp = await client.get("/admin/reports")
    assert resp.status_code == 200
    assert '举报总数</div><div class="value">2</div>' in resp.text
    assert '待处置 open</div><div class="value danger">2</div>' in resp.text


@pytest.mark.asyncio
async def test_alert_test_button(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """告警测试按钮：Webhook 发送成功/失败 flash + 非法 back 回退白名单。"""
    sent: list[str] = []

    async def fake_send(text: str) -> bool:
        sent.append(text)
        return True

    monkeypatch.setattr("app.admin.router.send_alert_webhook", fake_send)
    await login_admin(client)

    resp = await client.post("/admin/alerts/test", data={"back": "/admin/ops"})
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/admin/ops?")
    assert "ok=" in resp.headers["location"]
    assert sent and "测试告警" in sent[0]

    # 非白名单 back 回落 /admin（防开放跳转）
    resp = await client.post("/admin/alerts/test", data={"back": "https://evil.example.com"})
    assert resp.headers["location"].startswith("/admin?")

    # 发送失败（未配置 Webhook）→ err flash
    async def failing_send(text: str) -> bool:
        return False

    monkeypatch.setattr("app.admin.router.send_alert_webhook", failing_send)
    resp = await client.post("/admin/alerts/test", data={"back": "/admin"})
    assert resp.status_code == 303
    assert "err=" in resp.headers["location"]
