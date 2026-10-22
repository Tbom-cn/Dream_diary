"""社区互动与设置测试：点赞/收藏 toggle 幂等 / 评论审核三态 / 全局与单条可见性切换。"""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import CommunityComment, Dream, EventLog
from tests.conftest import register_user


async def create_dream(client: AsyncClient, headers: dict[str, str], **overrides: Any):
    """创建一条梦境（默认公开到社区），返回响应 JSON。"""
    payload = {
        "content": overrides.pop("content", "I was flying over the ocean."),
        "emotion_primary": overrides.pop("emotion_primary", "calm"),
        "emotion_intensity": overrides.pop("emotion_intensity", 2),
        "tags": overrides.pop("tags", []),
        "source": overrides.pop("source", "manual"),
        **overrides,
    }
    resp = await client.post("/api/v1/dreams", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def latest_events(
    session_factory: async_sessionmaker[AsyncSession], name: str
) -> list[EventLog]:
    async with session_factory() as session:
        rows = (
            await session.scalars(
                select(EventLog)
                .where(EventLog.event_name == name)
                .order_by(EventLog.occurred_at.asc(), EventLog.received_at.asc())
            )
        ).all()
        return list(rows)


@pytest.fixture
async def other_headers(client: AsyncClient, register_payload: dict[str, Any]) -> dict[str, str]:
    user = await register_user(client, {**register_payload, "email": "other@example.com"})
    return {"Authorization": f"Bearer {user['access_token']}"}


@pytest.mark.asyncio
async def test_like_toggle_idempotent(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """点赞 toggle：加 → 1/true，取消 → 0/false，再点 → 1/true（幂等，无重复行）。"""
    dream = await create_dream(client, other_headers)

    first = await client.post(f"/api/v1/community/cards/{dream['id']}/like", headers=auth_headers)
    assert first.json() == {"liked": True, "count": 1}
    second = await client.post(f"/api/v1/community/cards/{dream['id']}/like", headers=auth_headers)
    assert second.json() == {"liked": False, "count": 0}
    third = await client.post(f"/api/v1/community/cards/{dream['id']}/like", headers=auth_headers)
    assert third.json() == {"liked": True, "count": 1}


@pytest.mark.asyncio
async def test_favorite_toggle_and_counts_in_feed(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """收藏 toggle 与 feed 计数联动：favorite_count/liked_by_me/favorited_by_me。"""
    dream = await create_dream(client, other_headers)
    await client.post(f"/api/v1/community/cards/{dream['id']}/like", headers=auth_headers)
    fav = await client.post(
        f"/api/v1/community/cards/{dream['id']}/favorite", headers=auth_headers
    )
    assert fav.status_code == 200, fav.text
    assert fav.json() == {"liked": True, "count": 1}

    feed = (await client.get("/api/v1/community/feed", headers=auth_headers)).json()
    card = next(i for i in feed["items"] if i["id"] == dream["id"])
    assert card["like_count"] == 1
    assert card["favorite_count"] == 1
    assert card["liked_by_me"] is True
    assert card["favorited_by_me"] is True

    unfav = await client.post(
        f"/api/v1/community/cards/{dream['id']}/favorite", headers=auth_headers
    )
    assert unfav.json() == {"liked": False, "count": 0}


@pytest.mark.asyncio
async def test_interaction_on_nonexistent_card_404(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    resp = await client.post(f"/api/v1/community/cards/{uuid.uuid4()}/like", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "card_not_found"


@pytest.mark.asyncio
async def test_comment_publish_and_listing(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """正常评论：201 normal → 列表可见 → community_comment 埋点 + ai_verdict 留痕。"""
    dream = await create_dream(client, auth_headers)
    resp = await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "What a peaceful dream!"},
        headers=other_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "normal"
    assert body["content"] == "What a peaceful dream!"
    assert body["author_alias"].startswith("Anonymous Dreamer #")

    listing = (
        await client.get(f"/api/v1/community/cards/{dream['id']}/comments", headers=auth_headers)
    ).json()
    assert [c["id"] for c in listing] == [body["id"]]

    events = await latest_events(session_factory, "community_comment")
    assert len(events) == 1
    assert events[0].props["dream_id"] == dream["id"]

    async with session_factory() as session:
        row = await session.get(CommunityComment, uuid.UUID(body["id"]))
    assert row is not None
    assert row.ai_verdict["stage"] == "creation"
    assert row.ai_verdict["action"] == "published"
    assert row.ai_verdict["channels"] == {"rules": [], "classifier": False}


@pytest.mark.asyncio
async def test_comment_rule_hit_goes_pending_review(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """敏感词通道命中（L2 规则）→ pending_review，不公开展示、不计入评论数。"""
    dream = await create_dream(client, auth_headers)
    resp = await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "In the dream I wanted to kill myself."},
        headers=other_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "pending_review"

    detail = (
        await client.get(f"/api/v1/community/cards/{dream['id']}", headers=auth_headers)
    ).json()
    assert detail["comments"] == []
    assert detail["comment_count"] == 0

    async with session_factory() as session:
        row = await session.get(CommunityComment, uuid.UUID(body["id"]))
    assert row is not None
    assert row.status.value == "pending_review"
    assert row.ai_verdict["action"] == "pending_review"
    assert any(r.startswith("self_harm") for r in row.ai_verdict["channels"]["rules"])


@pytest.mark.asyncio
async def test_comment_classifier_flagged_via_injection(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """模型通道命中（注入 Flagging 分类器）→ pending_review；恢复默认后正常发布。"""
    from app.services.community.moderation import set_moderation_classifier

    class Flagging:
        async def classify(self, text: str) -> bool:
            return True

    set_moderation_classifier(Flagging())
    try:
        dream = await create_dream(client, auth_headers)
        resp = await client.post(
            f"/api/v1/community/cards/{dream['id']}/comments",
            json={"content": "Totally innocent comment."},
            headers=other_headers,
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["status"] == "pending_review"
    finally:
        set_moderation_classifier(None)

    ok = await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "Another innocent comment."},
        headers=other_headers,
    )
    assert ok.json()["status"] == "normal"


@pytest.mark.asyncio
async def test_comment_validation(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """评论 1-1000 字符约束与空白内容 422。"""
    dream = await create_dream(client, auth_headers)
    blank = await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "   "},
        headers=other_headers,
    )
    assert blank.status_code == 422
    assert blank.json()["detail"] == "comment_too_short"
    too_long = await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "x" * 1001},
        headers=other_headers,
    )
    assert too_long.status_code == 422


@pytest.mark.asyncio
async def test_settings_get_and_display_name(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """设置读写：默认公开为 true；display_name 设置与空串清除。"""
    got = (await client.get("/api/v1/community/settings", headers=auth_headers)).json()
    assert got["community_default_public"] is True
    # 注册时自动生成随机展示名（auth._generate_display_name：Dreamer_<4 位随机数>）
    assert got["display_name"] and got["display_name"].startswith("Dreamer_")
    assert got["anonymous_alias"].startswith("Anonymous Dreamer #")

    put = await client.put(
        "/api/v1/community/settings", json={"display_name": "Moon"}, headers=auth_headers
    )
    assert put.status_code == 200, put.text
    assert put.json()["display_name"] == "Moon"

    cleared = await client.put(
        "/api/v1/community/settings", json={"display_name": "  "}, headers=auth_headers
    )
    assert cleared.json()["display_name"] is None


@pytest.mark.asyncio
async def test_global_default_off_takes_down_history(
    client: AsyncClient, auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """全局关闭公开：历史公开卡片批量下架 private + community_visibility_toggle(scope=global)。"""
    keep = await create_dream(client, auth_headers)  # 关闭前已公开
    put = await client.put(
        "/api/v1/community/settings", json={"community_default_public": False}, headers=auth_headers
    )
    assert put.status_code == 200, put.text
    assert put.json()["community_default_public"] is False

    # 历史公开卡片被下架
    detail = (await client.get(f"/api/v1/dreams/{keep['id']}", headers=auth_headers)).json()
    assert detail["visibility"] == "private"

    # 新记录默认私有（不传 visibility）
    fresh = await create_dream(client, auth_headers)
    assert fresh["visibility"] == "private"

    events = await latest_events(session_factory, "community_visibility_toggle")
    assert len(events) == 1
    assert events[0].props == {"scope": "global", "to": "private"}

    # 重新开启只影响新记录默认值，历史记录保持 private（尊重单条选择）
    reopen = await client.put(
        "/api/v1/community/settings", json={"community_default_public": True}, headers=auth_headers
    )
    assert reopen.json()["community_default_public"] is True
    again = await create_dream(client, auth_headers)
    assert again["visibility"] == "community"
    detail = (await client.get(f"/api/v1/dreams/{keep['id']}", headers=auth_headers)).json()
    assert detail["visibility"] == "private"


@pytest.mark.asyncio
async def test_single_visibility_toggle_event_and_high_risk_sticky(
    client: AsyncClient, auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """单条切换埋点 scope=single；高风险卡片公开请求强制降级 private。"""
    dream = await create_dream(client, auth_headers)

    # community → private：实际变化，埋点 to=private
    resp = await client.patch(
        f"/api/v1/dreams/{dream['id']}", json={"visibility": "private"}, headers=auth_headers
    )
    assert resp.json()["visibility"] == "private"

    # private → private（重复提交）：无实际变化，不产生新埋点
    await client.patch(
        f"/api/v1/dreams/{dream['id']}", json={"visibility": "private"}, headers=auth_headers
    )

    events = await latest_events(session_factory, "community_visibility_toggle")
    assert len(events) == 1
    assert events[0].props == {"scope": "single", "to": "private"}

    # 构造高风险卡片（直接置库，模拟历史命中 L2），公开请求被强制降级且无变化不埋点
    async with session_factory() as session:
        row = await session.get(Dream, uuid.UUID(dream["id"]))
        row.is_high_risk = True
        await session.commit()
    forced = await client.patch(
        f"/api/v1/dreams/{dream['id']}", json={"visibility": "community"}, headers=auth_headers
    )
    assert forced.status_code == 200, forced.text
    assert forced.json()["visibility"] == "private"
    assert forced.json()["is_high_risk"] is True

    events = await latest_events(session_factory, "community_visibility_toggle")
    assert len(events) == 1  # 未新增


@pytest.mark.asyncio
async def test_create_dream_without_visibility_respects_global_default(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """创建不传 visibility 时按全局默认解析（默认 community；关闭后 private）。"""
    created = await create_dream(client, auth_headers)
    assert created["visibility"] == "community"

    await client.put(
        "/api/v1/community/settings", json={"community_default_public": False}, headers=auth_headers
    )
    private_one = await create_dream(client, auth_headers)
    assert private_one["visibility"] == "private"
    # 显式指定优先于全局默认
    explicit = await create_dream(client, auth_headers, visibility="community")
    assert explicit["visibility"] == "community"
