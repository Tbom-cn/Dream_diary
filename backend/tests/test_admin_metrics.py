"""管理后台指标聚合与看板测试（里程碑 10，文档「五、2」全量 16 项指标）。

覆盖：collect_metrics 全字段造数断言（北极星/留存/习惯/质量/传播/社区/信任/
安全 + 成本与红线 1）/ 看板渲染含全量指标分区（smoke）/ 注册 referrer 归因
端到端（signup_complete props）/ 分享落地页 CTA 携带 /register?ref=。
"""

import sys
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.security import reset_login_limiter
from app.core.config import settings
from app.db.base import utc_now
from app.models import (
    Dream,
    Emotion,
    EventLog,
    LlmCall,
    SafetyEvent,
    User,
    UserStatus,
)
from app.services import admin_metrics
from app.services.admin_metrics import collect_metrics
from tests.conftest import register_user

ADMIN_PASSWORD = "dev-admin-password"

# 造数固定时钟：月中旬的参照点，使「本周」与「当月」窗口与用例的
# 相对偏移（now-3d / now-10d 落在当月且在周窗口外）稳定一致，
# 避免用例随运行日期（周/月边界）漂移。
# 刻意用 naive UTC（与 app.db.base.utc_now() 口径一致），故忽略 DTZ001；
# 若补 tzinfo 反而会与 naive 的 utc_now() 相减报 TypeError。
FIXED_NOW = datetime(2026, 6, 15, 12, 0, 0)  # noqa: DTZ001
FIXED_WEEK_START = datetime(2026, 6, 15, 0, 0, 0)  # noqa: DTZ001
FIXED_MONTH_START = datetime(2026, 6, 1, 0, 0, 0)  # noqa: DTZ001


# ---------------------------------------------------------------------------
# 夹具与造数助手
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _admin_env(monkeypatch: pytest.MonkeyPatch):
    """与 test_admin 相同的管理环境（看板 smoke 登录用）。"""
    monkeypatch.setattr(settings, "admin_password", ADMIN_PASSWORD)
    monkeypatch.setattr(settings, "admin_allowed_ips", [])
    reset_login_limiter()
    yield
    reset_login_limiter()


async def make_user(
    session_factory: async_sessionmaker[AsyncSession], email: str
) -> User:
    async with session_factory() as session:
        user = User(
            email=email,
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$fakefakesalt$fakefakefake",
            status=UserStatus.active,
            birth_year=1990,
            country="US",
            timezone="America/New_York",
        )
        session.add(user)
        await session.commit()
        return user


async def add_event(
    session_factory: async_sessionmaker[AsyncSession],
    event_name: str,
    *,
    user_id: uuid.UUID | None = None,
    anonymous_id: uuid.UUID | None = None,
    props: dict[str, Any] | None = None,
    occurred_at=None,
) -> None:
    """插一条事件（缺省现在，naive UTC）。"""
    async with session_factory() as session:
        session.add(
            EventLog(
                event_name=event_name,
                user_id=user_id,
                anonymous_id=anonymous_id,
                props=props or {},
                occurred_at=occurred_at if occurred_at is not None else utc_now(),
            )
        )
        await session.commit()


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


# ---------------------------------------------------------------------------
# collect_metrics 全字段断言
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_collect_metrics_full_fields(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    """造数覆盖 16 项指标：一次聚合，逐字段断言（含 None 分支外的全部路径）。"""
    # 冻结周/月窗口与造数时钟到固定参照点，使本用例不随运行日期漂移。
    monkeypatch.setattr(admin_metrics, "_week_start_utcnow", lambda: FIXED_WEEK_START)
    monkeypatch.setattr(admin_metrics, "_month_start_utcnow", lambda: FIXED_MONTH_START)
    monkeypatch.setattr(sys.modules[__name__], "utc_now", lambda: FIXED_NOW)
    now = FIXED_NOW
    u1 = await make_user(session_factory, "m1@example.com")
    u2 = await make_user(session_factory, "m2@example.com")
    u3 = await make_user(session_factory, "m3@example.com")
    anon1, anon2 = uuid.uuid4(), uuid.uuid4()

    # WARU / 周频次：本周 u1×2 + anon1×1（u2 的提交在 10 天前，不计本周）
    await add_event(session_factory, "record_submit", user_id=u1.id)
    await add_event(session_factory, "record_submit", user_id=u1.id)
    await add_event(session_factory, "record_submit", anonymous_id=anon1)
    # 留存 cohort：u2 首次 10 天前、最近 3 天前 → 跨度 7 天
    await add_event(
        session_factory, "record_submit", user_id=u2.id, occurred_at=now - timedelta(days=10)
    )
    await add_event(
        session_factory, "record_submit", user_id=u2.id, occurred_at=now - timedelta(days=3)
    )
    # 完成率：start 主体 {u1, anon2}；submit 主体 {u1, anon1, u2}
    await add_event(session_factory, "record_start", user_id=u1.id)
    await add_event(session_factory, "record_start", anonymous_id=anon2)

    # 解读链路（本周）：view {u1,u3}；regen 仅 u1 → 采纳 0.5、再生 0.5
    await add_event(session_factory, "analysis_view", user_id=u1.id)
    await add_event(session_factory, "analysis_view", user_id=u3.id)
    await add_event(session_factory, "analysis_regenerate", user_id=u1.id)
    # 满意度（当月）：u1 先 false 后 true（取最后一次）；u2 false → 0.5
    await add_event(
        session_factory, "analysis_feedback", user_id=u1.id,
        props={"helpful": False}, occurred_at=now - timedelta(hours=2),
    )
    await add_event(
        session_factory, "analysis_feedback", user_id=u1.id,
        props={"helpful": True}, occurred_at=now - timedelta(hours=1),
    )
    await add_event(
        session_factory, "analysis_feedback", user_id=u2.id, props={"helpful": False}
    )

    # 分享率（本周）：share 主体 {u1} / WARU 2 → 0.5
    await add_event(session_factory, "share_card_create", user_id=u1.id)
    # 分享转化率（当月）：归因注册 {u1} / 新访客 {anon1}（第二条非新访客不计）→ 1.0
    await add_event(
        session_factory, "signup_complete", user_id=u1.id,
        props={"source": "email", "referrer_share_token": "tok1"},
    )
    await add_event(
        session_factory, "share_link_open", anonymous_id=anon1,
        props={"share_token": "tok1", "is_new_visitor": True},
    )
    await add_event(
        session_factory, "share_link_open", anonymous_id=anon1,
        props={"share_token": "tok1", "is_new_visitor": False},
    )

    # 社区（本周）：view {u1,u3}；互动仅 u2（u1 自互动剔除）→ 0.5；
    # 全局关闭 {u1}（u3 单条 scope=single 不计）/ WARU 2 → 0.5
    await add_event(session_factory, "community_view", user_id=u1.id, props={"tab": "latest", "page": 1})
    await add_event(session_factory, "community_view", user_id=u3.id, props={"tab": "latest", "page": 1})
    await add_event(
        session_factory, "community_like", user_id=u1.id, props={"owner_is_self": True}
    )
    await add_event(
        session_factory, "community_like", user_id=u2.id, props={"owner_is_self": False}
    )
    await add_event(
        session_factory, "community_visibility_toggle", user_id=u1.id,
        props={"scope": "global", "to": "private"},
    )
    await add_event(
        session_factory, "community_visibility_toggle", user_id=u3.id,
        props={"scope": "single", "to": "private"},
    )

    # 数据控制（当月）：导出 {u1}；MAU = 全部事件主体 {u1,u2,u3,anon1,anon2} = 5 → 0.2
    await add_event(session_factory, "data_export", user_id=u1.id)

    # Schema 失败率（当月）：2 个 dream、1 个失败 → 0.5；成本 0.05+0.02
    dream_a = await make_dream(session_factory, u1.id)
    dream_b = await make_dream(session_factory, u1.id)
    async with session_factory() as session:
        session.add(
            LlmCall(
                task="interpretation", tier="small", model="test-model",
                prompt_version="1.0", status="ok", attempt=1,
                cost_usd=0.05, dream_id=dream_a.id,
            )
        )
        session.add(
            LlmCall(
                task="interpretation", tier="small", model="test-model",
                prompt_version="1.0", status="schema_failed", attempt=1,
                cost_usd=0.02, dream_id=dream_b.id,
            )
        )
        # 转介确认率（本周）：shown 2、ack 1 → 0.5
        session.add(
            SafetyEvent(dream_id=dream_a.id, flag_type="distress",
                        referral_shown=True, referral_ack=True)
        )
        session.add(
            SafetyEvent(dream_id=dream_b.id, flag_type="distress",
                        referral_shown=True, referral_ack=False)
        )
        await session.commit()

    async with session_factory() as session:
        m = await collect_metrics(session)

    # 北极星与留存（cohort = {u1, u2}：u1 跨度 0 未命中、u2 跨度 7 天命中 D1/D7）
    assert m.waru == 2
    assert m.weekly_records_per_user == pytest.approx(1.5)
    assert m.d1_retention == pytest.approx(0.5)
    assert m.d7_retention == pytest.approx(0.5)
    assert m.d30_retention == pytest.approx(0.0)
    # 习惯
    assert m.completion_rate == pytest.approx(1.5)  # 主体近似可 >1（dev 口径声明）
    # 质量
    assert m.analysis_adoption_rate == pytest.approx(0.5)
    assert m.analysis_satisfaction == pytest.approx(0.5)
    assert m.analysis_regenerate_rate == pytest.approx(0.5)
    assert m.schema_fail_rate == pytest.approx(0.5)
    # 传播
    assert m.share_rate == pytest.approx(0.5)
    assert m.share_conversion_rate == pytest.approx(1.0)
    # 社区
    assert m.community_interaction_rate == pytest.approx(0.5)
    assert m.community_privacy_off_rate == pytest.approx(0.5)
    # 信任
    assert m.data_control_usage_rate == pytest.approx(0.2)
    # 安全
    assert m.referral_ack_rate == pytest.approx(0.5)
    assert m.safety_events_total == 2
    assert m.referral_shown_total == 2
    assert m.referral_shown_rate == pytest.approx(1.0)
    # 成本
    assert m.month_cost_usd == pytest.approx(0.07)
    assert m.month_budget_usd == settings.llm_monthly_budget_usd


# ---------------------------------------------------------------------------
# 看板渲染 smoke（全量指标分区）
# ---------------------------------------------------------------------------


async def login_admin(client: AsyncClient) -> None:
    resp = await client.post("/admin/login", data={"password": ADMIN_PASSWORD})
    assert resp.status_code == 303, resp.text


@pytest.mark.asyncio
async def test_dashboard_renders_all_metric_sections(client: AsyncClient):
    """看板页包含全量 16 项指标的分区与门槛提示（含代理口径说明）。"""
    await login_admin(client)
    resp = await client.get("/admin")
    assert resp.status_code == 200
    text = resp.text
    for fragment in (
        "北极星与留存", "WARU", "D1 留存", "D7 留存", "D30 留存",
        "周记录频次", "记录完成率",
        "解读采纳率", "解读满意度", "解读重新生成率", "Schema 失败率", "禁忌内容到达率",
        "分享率", "分享转化率",
        "社区互动率", "社区公开关闭率",
        "数据控制使用率",
        "转介展示率", "转介确认率",
        "当月 LLM 成本",
        "黄金评测", "红线告警 Webhook",
    ):
        assert fragment in text, f"看板缺少指标：{fragment}"


# ---------------------------------------------------------------------------
# 注册 referrer 归因链路（端到端）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_records_referrer_share_token(
    client: AsyncClient,
    register_payload: dict[str, Any],
    session_factory: async_sessionmaker[AsyncSession],
):
    """带 referrer_share_token 注册 → signup_complete props 落归因；不带则为 None。"""
    resp = await client.post(
        "/api/v1/auth/register",
        json={**register_payload, "email": "ref1@example.com",
              "referrer_share_token": "tok-abc"},
    )
    assert resp.status_code == 201, resp.text

    async with session_factory() as session:
        events = (
            await session.scalars(
                select(EventLog).where(EventLog.event_name == "signup_complete")
            )
        ).all()
    assert len(events) == 1
    props = events[0].props or {}
    assert props.get("source") == "email"
    assert props.get("referrer_share_token") == "tok-abc"

    # 不带 ref 的注册：归因字段为 None（不参与转化率分子）
    resp = await client.post(
        "/api/v1/auth/register",
        json={**register_payload, "email": "ref2@example.com"},
    )
    assert resp.status_code == 201, resp.text
    async with session_factory() as session:
        events = (
            await session.scalars(
                select(EventLog)
                .where(EventLog.event_name == "signup_complete")
                .order_by(EventLog.occurred_at.asc())
            )
        ).all()
    assert len(events) == 2
    assert (events[1].props or {}).get("referrer_share_token") is None


@pytest.mark.asyncio
async def test_share_landing_cta_carries_ref_param(
    client: AsyncClient,
    register_payload: dict[str, Any],
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
):
    """落地页 CTA 指向 /register?ref={token}（注册页透传 referrer_share_token）。"""
    monkeypatch.setattr(settings, "share_static_dir", str(tmp_path))
    user = await register_user(client, {**register_payload, "email": "cta@example.com"})
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    resp = await client.post(
        "/api/v1/dreams",
        json={"content": "I was flying over a quiet ocean.",
              "emotion_primary": "calm", "emotion_intensity": 3,
              "tags": ["flying"], "source": "manual"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    dream_id = resp.json()["id"]

    resp = await client.post(f"/api/v1/dreams/{dream_id}/share", headers=headers)
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]

    resp = await client.get(f"/s/{token}")
    assert resp.status_code == 200
    assert f"/register?ref={token}" in resp.text
