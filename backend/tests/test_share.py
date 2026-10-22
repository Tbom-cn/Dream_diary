"""分享卡片测试（验收标准：分享率可被观测）。

覆盖：首次创建 201 + PNG 落盘 / 幂等复用 200 同 token / 高风险 403 /
他人梦境与不存在 404 / 未登录 401 / 公开落地页（teaser + OG meta +
secret 不泄露 + 访客 cookie）/ share_link_open 新老访客流 / 软删除后
落地页即时 404 / 未知 token 404 / share_card_create 事件可查。
"""

import asyncio
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models import EventLog, LlmCall, ShareCard
from app.services.share import render_card_svg
from tests.conftest import register_user

# 正文 160 字符截断之外的秘密标记（落地页摘要必须不含它）
SECRET_MARKER = "TOPSECRETPHRASEXYZ"


@pytest.fixture
def share_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """PNG 输出目录隔离到 tmp_path（避免污染 dev static 目录）。"""
    monkeypatch.setattr(settings, "share_static_dir", str(tmp_path))
    return tmp_path


async def create_dream(client: AsyncClient, headers: dict[str, str], **overrides: Any):
    """创建一条梦境，返回响应 JSON。"""
    payload = {
        "content": overrides.pop("content", "I was flying over a quiet ocean."),
        "emotion_primary": overrides.pop("emotion_primary", "calm"),
        "emotion_intensity": overrides.pop("emotion_intensity", 3),
        "tags": overrides.pop("tags", ["flying"]),
        "source": overrides.pop("source", "manual"),
        **overrides,
    }
    resp = await client.post("/api/v1/dreams", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def get_events(
    session_factory: async_sessionmaker[AsyncSession], event_name: str
) -> list[EventLog]:
    """按事件名取全部事件（occurred_at 升序）。"""
    async with session_factory() as session:
        rows = (
            await session.scalars(
                select(EventLog)
                .where(EventLog.event_name == event_name)
                .order_by(EventLog.occurred_at.asc())
            )
        ).all()
        return list(rows)


@pytest.fixture
async def owner_headers(
    client: AsyncClient, register_payload: dict[str, Any]
) -> dict[str, str]:
    user = await register_user(client, {**register_payload, "email": "owner@example.com"})
    return {"Authorization": f"Bearer {user['access_token']}"}


@pytest.fixture
async def stranger_headers(
    client: AsyncClient, register_payload: dict[str, Any]
) -> dict[str, str]:
    user = await register_user(client, {**register_payload, "email": "stranger@example.com"})
    return {"Authorization": f"Bearer {user['access_token']}"}


async def test_create_share_card_201_then_idempotent_200(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    session_factory: async_sessionmaker[AsyncSession],
):
    """首次创建 201 + PNG 落盘；再次创建 200 复用同一 token。"""
    dream = await create_dream(client, owner_headers)

    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/share",
        json={"channel": "social"},
        headers=owner_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    token = body["token"]
    assert len(token) >= 32
    assert body["dream_id"] == dream["id"]
    assert body["share_url"].endswith(f"/s/{token}")
    # 卡片图 URL 带渲染版本号（?v=）防浏览器/CDN 缓存脏图
    assert f"/static/share/{token}.png" in body["image_url"]
    assert "?v=" in body["image_url"]

    # PNG 已按情绪渲染并落盘（1200×630 OG 图）
    png_file = share_dir / f"{token}.png"
    assert png_file.exists()
    assert png_file.read_bytes()[:4] == b"\x89PNG"

    # 幂等：同 dream 复用同一 token，HTTP 200
    resp2 = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert resp2.status_code == 200, resp.text
    assert resp2.json()["token"] == token
    # 不产生第二份 PNG
    assert list(share_dir.glob("*.png")) == [png_file]

    # share_card_create 事件可查（同秒两次 POST 会命中 1 秒去重，宽容 >=1）
    events = await get_events(session_factory, "share_card_create")
    assert len(events) >= 1
    assert all(
        e.props.get("dream_id") == dream["id"]
        and e.props.get("channel") in ("social", "copy_link")
        for e in events
    )


async def test_share_language_follows_request(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    session_factory: async_sessionmaker[AsyncSession],
):
    """卡片内容语言跟随请求 ?language=（前端随当前界面语言下发），可覆盖解读/账号语言。

    同一梦境再次以不同语言分享：复用同一 token，更新语言快照并重渲染，
    落地页 teaser 随之切换语言。
    """
    dream = await create_dream(
        client, owner_headers, title="Flying over the ocean", tags=["flying"]
    )

    # 显式传 zh-CN：卡片语言快照与落地页 teaser 均为中文
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/share?language=zh-CN", headers=owner_headers
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["language"] == "zh-CN"
    token = resp.json()["token"]

    landing = await client.get(f"/s/{token}")
    assert landing.status_code == 200
    assert "昨夜，我梦见了Flying over the ocean" in landing.text

    # 切到英文再次分享（同一 token）：语言快照更新为 en-US，落地页 teaser 变英文
    again = await client.post(
        f"/api/v1/dreams/{dream['id']}/share?language=en-US", headers=owner_headers
    )
    assert again.status_code == 200, again.text
    assert again.json()["token"] == token
    assert again.json()["language"] == "en-US"

    async with session_factory() as session:
        card = await session.scalar(select(ShareCard).where(ShareCard.token == token))
        assert card is not None
        assert card.language == "en-US"

    landing2 = await client.get(f"/s/{token}")
    assert landing2.status_code == 200
    assert "Last night I dreamed about Flying over the ocean" in landing2.text


async def test_create_share_card_concurrent_duplicate_stays_idempotent(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """并发重复创建不 500：撞 dream_id 唯一约束时回退为复用已有卡片（200）。"""
    dream = await create_dream(client, owner_headers)
    first = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert first.status_code == 201, first.text
    token = first.json()["token"]

    # 模拟先查后插竞态：让端点本次“查卡片”返回 None（另一请求已抢先提交），
    # 从而走 INSERT 分支并撞唯一约束 → 应捕获并复用已有卡片返回 200。
    real_scalar = AsyncSession.scalar
    state = {"armed": True}

    async def scalar_simulating_race(self, statement, *args, **kwargs):
        if state["armed"] and "share_cards" in str(statement):
            state["armed"] = False
            return None
        return await real_scalar(self, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "scalar", scalar_simulating_race)

    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["token"] == token
    # 仍只有一份卡片与一张 PNG
    assert len(list(share_dir.glob("*.png"))) == 1


async def test_punchline_cached_by_material_fingerprint(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    session_factory: async_sessionmaker[AsyncSession],
):
    """暴击句按素材指纹缓存：同素材两次 POST 复用同句，且只调用一次 LLM。"""
    dream = await create_dream(
        client, owner_headers, title="Losing things", tags=["city", "key"]
    )
    first = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert first.status_code == 201, first.text
    token = first.json()["token"]

    async with session_factory() as session:
        card = await session.scalar(select(ShareCard).where(ShareCard.token == token))
        assert card is not None
        assert card.punchline  # Mock 提供固定暴击句，非空
        assert card.punchline_source_hash is not None
        assert card.rendered_at is not None
        punchline = card.punchline
        fingerprint = card.punchline_source_hash

    # 再次分享：素材未变 → 复用同句，不新增 share_punchline 账本记录
    second = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert second.status_code == 200, second.text
    async with session_factory() as session:
        card = await session.scalar(select(ShareCard).where(ShareCard.token == token))
        assert card.punchline == punchline
        assert card.punchline_source_hash == fingerprint
        calls = (
            await session.scalars(
                select(LlmCall).where(LlmCall.task == "share_punchline")
            )
        ).all()
        assert len(calls) == 1  # 第二次命中缓存，未重复调用 LLM


async def test_punchline_disabled_degrades_to_teaser_only(
    client: AsyncClient,
    owner_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
):
    """SHARE_PUNCHLINE_ENABLED=false：不调用 LLM，卡片仍生成但无暴击句。"""
    monkeypatch.setattr(settings, "share_punchline_enabled", False)
    dream = await create_dream(client, owner_headers, title="Losing things", tags=["city"])

    resp = await client.post(f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers)
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]

    async with session_factory() as session:
        card = await session.scalar(select(ShareCard).where(ShareCard.token == token))
        assert card is not None
        assert card.punchline is None
        calls = (
            await session.scalars(select(LlmCall).where(LlmCall.task == "share_punchline"))
        ).all()
        assert calls == []


async def test_card_png_cached_until_material_changes(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """卡片图按素材指纹缓存：同素材再次分享跳过渲染；素材变化才重渲染。

    以 monkeypatch 计数 render_card_png（resvg 转码）的实际调用次数；同时用
    image_url 的 ?v= 版本号（来自 rendered_at）验证「跳过渲染时版本不变」。
    """
    from app.routers import share as share_router

    calls = {"n": 0}
    real_render = share_router.render_card_png

    def counting_render(*args, **kwargs):
        calls["n"] += 1
        return real_render(*args, **kwargs)

    monkeypatch.setattr(share_router, "render_card_png", counting_render)

    dream = await create_dream(
        client, owner_headers, title="A quiet ocean", tags=["ocean"]
    )
    first = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert first.status_code == 201, first.text
    assert calls["n"] == 1
    first_url = first.json()["image_url"]

    # 素材未变：第二次分享跳过 resvg 转码，版本号（?v=）保持不变
    second = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert second.status_code == 200, second.text
    assert calls["n"] == 1
    assert second.json()["image_url"] == first_url

    # 素材变化（改标题）：指纹失效 → 重渲染，版本号刷新
    patched = await client.patch(
        f"/api/v1/dreams/{dream['id']}",
        json={"title": "A loud ocean"},
        headers=owner_headers,
    )
    assert patched.status_code == 200, patched.text
    third = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert third.status_code == 200, third.text
    assert calls["n"] == 2


async def test_share_forbidden_for_high_risk(
    client: AsyncClient, owner_headers: dict[str, str], share_dir: Path
):
    """高风险梦境禁止生成分享卡片（403 share_not_allowed）。"""
    dream = await create_dream(
        client,
        owner_headers,
        content="I've been thinking about suicide every day this week.",
    )
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "share_not_allowed"


async def test_share_not_found_for_stranger_and_missing(
    client: AsyncClient,
    owner_headers: dict[str, str],
    stranger_headers: dict[str, str],
    share_dir: Path,
):
    """他人梦境与不存在的 dream_id 一律 404（不泄露存在性）。"""
    dream = await create_dream(client, owner_headers)

    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/share", headers=stranger_headers
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "dream_not_found"

    resp = await client.post(
        f"/api/v1/dreams/{uuid.uuid4()}/share", headers=owner_headers
    )
    assert resp.status_code == 404


async def test_share_requires_auth(client: AsyncClient, share_dir: Path):
    resp = await client.post(f"/api/v1/dreams/{uuid.uuid4()}/share")
    assert resp.status_code == 401


async def test_landing_page_public_content(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    session_factory: async_sessionmaker[AsyncSession],
):
    """公开落地页：200 HTML、teaser/OG meta 在场、正文秘密标记不泄露、签发访客 cookie。"""
    long_content = ("A long dream about bridges and rain. " * 8) + " " + SECRET_MARKER
    dream = await create_dream(
        client,
        owner_headers,
        content=long_content,
        title="The bridge in the rain",
        tags=["rain"],
        visibility="private",  # 私有梦境同样可分享（落地页只露模糊摘要）
    )
    share = (
        await client.post(f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers)
    ).json()

    resp = await client.get(f"/s/{share['token']}")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    html = resp.text

    # teaser：标题优先（有标题时不再退化为首个关键词），不携带正文
    assert "Last night I dreamed about The bridge in the rain..." in html
    # OG meta：标题 + 模糊摘要 + 卡片图
    assert 'property="og:title" content="The bridge in the rain"' in html
    assert 'property="og:image"' in html and share["image_url"] in html
    # 正文 160 字符之外的秘密标记绝不出现（summary_blurred 只截前 160 字符）
    assert SECRET_MARKER not in html
    # 情绪 chip 与日期在场；强度改为可视化圆点（3/5 = 3 实心 + 2 空心）
    assert "Calm" in html
    assert 'class="intensity-dot"' in html and 'class="intensity-dot empty"' in html
    # 暴击句在落地页可见
    assert "punchline-section" in html
    assert "punchline" in html

    # 匿名访客 cookie 已签发（1 年）
    vid = resp.cookies.get("dd_vid")
    assert vid is not None
    uuid.UUID(vid)  # 合法 UUID

    # share_link_open 事件已落库：新访客 + token 可归因
    events = await get_events(session_factory, "share_link_open")
    assert len(events) == 1
    assert str(events[0].anonymous_id) == vid
    assert events[0].props["share_token"] == share["token"]
    assert events[0].props["is_new_visitor"] is True


async def test_landing_returning_visitor_flow(
    client: AsyncClient,
    owner_headers: dict[str, str],
    share_dir: Path,
    session_factory: async_sessionmaker[AsyncSession],
):
    """同一访客 30 天内重复打开同一 token：is_new_visitor True → False。

    两次 GET 间 sleep(1.1) 跨秒，避开 record_event 的 1 秒窗口去重。
    （client 的 cookie jar 自动回传 dd_vid，等价浏览器行为。）
    """
    dream = await create_dream(client, owner_headers)
    share = (
        await client.post(f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers)
    ).json()

    resp1 = await client.get(f"/s/{share['token']}")
    assert resp1.status_code == 200
    vid = resp1.cookies.get("dd_vid")
    assert vid is not None

    await asyncio.sleep(1.1)
    resp2 = await client.get(f"/s/{share['token']}")
    assert resp2.status_code == 200

    events = await get_events(session_factory, "share_link_open")
    assert len(events) == 2
    assert all(str(e.anonymous_id) == vid for e in events)
    assert events[0].props["is_new_visitor"] is True
    assert events[1].props["is_new_visitor"] is False


async def test_landing_404_after_dream_deleted(
    client: AsyncClient, owner_headers: dict[str, str], share_dir: Path
):
    """生命周期规则 3：梦境软删除后落地页即时 404。"""
    dream = await create_dream(client, owner_headers)
    share = (
        await client.post(f"/api/v1/dreams/{dream['id']}/share", headers=owner_headers)
    ).json()
    assert (await client.get(f"/s/{share['token']}")).status_code == 200

    resp = await client.delete(f"/api/v1/dreams/{dream['id']}", headers=owner_headers)
    assert resp.status_code == 204

    resp = await client.get(f"/s/{share['token']}")
    assert resp.status_code == 404


async def test_landing_unknown_token_404(client: AsyncClient, share_dir: Path):
    resp = await client.get(f"/s/{'x' * 40}")
    assert resp.status_code == 404


def test_card_footer_domain_from_frontend_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """卡片页脚域名取自 FRONTEND_BASE_URL 的 host，未配置时只显示日期。

    回归：页脚不再硬编码 dreamdiary.app（那是占位域名，与实际站点无关）。
    """
    dream = SimpleNamespace(
        title="Flying over the ocean",
        tags=[SimpleNamespace(name="flying")],
        emotion_primary="calm",
        emotion_intensity=3,
    )

    monkeypatch.setattr(settings, "frontend_base_url", "https://dreamdiary.com/")
    svg = render_card_svg(dream, date(2026, 1, 2), "en-US")
    assert "2026-01-02 · dreamdiary.com" in svg
    assert "dreamdiary.app" not in svg

    monkeypatch.setattr(settings, "frontend_base_url", "")
    svg_no_domain = render_card_svg(dream, date(2026, 1, 2), "en-US")
    assert "2026-01-02" in svg_no_domain
    assert "·" not in svg_no_domain
