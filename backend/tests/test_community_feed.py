"""社区信息流测试：过滤口径 / 排序 / 标签筛选 / 详情 / 共鸣数 / 匿名标识 30 天轮换。"""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.base import utc_now
from app.models import Dream, ModerationStatus, User, UserStatus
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


async def register_extra_user(
    client: AsyncClient, register_payload: dict[str, Any], email: str
) -> dict[str, str]:
    """注册第 N 个用户并返回 Bearer 头。"""
    user = await register_user(client, {**register_payload, "email": email})
    return {"Authorization": f"Bearer {user['access_token']}"}


async def get_user_id(client: AsyncClient, headers: dict[str, str]) -> uuid.UUID:
    resp = await client.get("/api/v1/auth/me", headers=headers)
    assert resp.status_code == 200, resp.text
    return uuid.UUID(resp.json()["id"])


@pytest.fixture
async def other_headers(client: AsyncClient, register_payload: dict[str, Any]) -> dict[str, str]:
    """第二个用户的 Bearer 头。"""
    return await register_extra_user(client, register_payload, "other@example.com")


@pytest.mark.asyncio
async def test_feed_shows_only_public_cards(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """feed 口径：community 可见；private 不出现。"""
    public = await create_dream(client, auth_headers)
    await create_dream(client, auth_headers, visibility="private")

    feed = (await client.get("/api/v1/community/feed", headers=auth_headers)).json()
    assert feed["total"] == 1
    assert [item["id"] for item in feed["items"]] == [public["id"]]


@pytest.mark.asyncio
async def test_feed_excludes_deleted_high_risk_hidden_and_banned(
    client: AsyncClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    register_payload: dict[str, Any],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """feed 排除：软删除 / 高风险 / moderation hidden / 作者封禁。"""
    third_headers = await register_extra_user(client, register_payload, "third@example.com")
    visible = await create_dream(client, third_headers)  # 正常作者的正常卡片

    deleted = await create_dream(client, other_headers)
    high_risk = await create_dream(client, other_headers)
    hidden = await create_dream(client, other_headers)
    await create_dream(client, other_headers)  # 作者封禁后整体不可见

    banned_user_id = await get_user_id(client, other_headers)
    async with session_factory() as session:
        row = await session.get(Dream, uuid.UUID(deleted["id"]))
        row.deleted_at = utc_now()
        row = await session.get(Dream, uuid.UUID(high_risk["id"]))
        row.is_high_risk = True
        row = await session.get(Dream, uuid.UUID(hidden["id"]))
        row.moderation_status = ModerationStatus.hidden
        user = await session.get(User, banned_user_id)
        user.status = UserStatus.banned
        await session.commit()

    feed = (await client.get("/api/v1/community/feed", headers=auth_headers)).json()
    assert feed["total"] == 1
    assert feed["items"][0]["id"] == visible["id"]


@pytest.mark.asyncio
async def test_feed_most_liked_ordering(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """most_liked 按点赞数倒序；latest 按 created_at 倒序。"""
    older = await create_dream(client, other_headers, content="Old dream.")
    newer = await create_dream(client, other_headers, content="New dream.")

    resp = await client.post(f"/api/v1/community/cards/{older['id']}/like", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"liked": True, "count": 1}

    latest = (
        await client.get("/api/v1/community/feed?tab=latest", headers=auth_headers)
    ).json()
    assert [i["id"] for i in latest["items"]] == [newer["id"], older["id"]]

    most_liked = (
        await client.get("/api/v1/community/feed?tab=most_liked", headers=auth_headers)
    ).json()
    assert [i["id"] for i in most_liked["items"]] == [older["id"], newer["id"]]
    card = most_liked["items"][0]
    assert card["like_count"] == 1
    assert card["liked_by_me"] is True


@pytest.mark.asyncio
async def test_feed_tag_filter(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """tag 查询参数按标签名筛选公开卡片。"""
    snake = await create_dream(client, other_headers, tags=["snake"])
    await create_dream(client, other_headers, tags=["ocean"])

    feed = (
        await client.get("/api/v1/community/feed?tag=snake", headers=auth_headers)
    ).json()
    assert feed["total"] == 1
    assert feed["items"][0]["id"] == snake["id"]
    assert feed["items"][0]["tags"] == ["snake"]


@pytest.mark.asyncio
async def test_feed_card_contract_and_resonance(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """卡片只含脱敏字段；共鸣数 = 全站同情绪独立作者数 - 1。"""
    mine = await create_dream(client, auth_headers, emotion_primary="calm")
    theirs = await create_dream(client, other_headers, emotion_primary="calm")

    feed = (await client.get("/api/v1/community/feed", headers=other_headers)).json()
    assert feed["total"] == 2
    by_id = {item["id"]: item for item in feed["items"]}
    # 两位作者同一情绪 → 各自看到的卡片共鸣数为 1（2 - 1）
    assert by_id[mine["id"]]["resonance_count"] == 1
    assert by_id[theirs["id"]]["resonance_count"] == 1
    # 卡片契约：不含原文 / 账号信息
    card = by_id[theirs["id"]]
    assert set(card) == {
        "id", "title", "summary_blurred", "emotion_primary", "emotion_intensity",
        "tags", "author_alias", "created_at", "like_count", "favorite_count",
        "comment_count", "liked_by_me", "favorited_by_me", "resonance_count",
    }
    assert "content" not in card and "user_id" not in card
    assert card["author_alias"].startswith("Anonymous Dreamer #")


@pytest.mark.asyncio
async def test_card_detail_with_comments(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """卡片详情：脱敏字段 + normal 评论列表（时间正序）。"""
    dream = await create_dream(client, auth_headers)
    c1 = await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "First comment."},
        headers=other_headers,
    )
    assert c1.status_code == 201, c1.text
    await client.post(
        f"/api/v1/community/cards/{dream['id']}/comments",
        json={"content": "Second comment."},
        headers=other_headers,
    )

    resp = await client.get(f"/api/v1/community/cards/{dream['id']}", headers=other_headers)
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    assert detail["id"] == dream["id"]
    assert detail["comment_count"] == 2
    assert [c["content"] for c in detail["comments"]] == ["First comment.", "Second comment."]
    assert all(c["author_alias"].startswith("Anonymous Dreamer #") for c in detail["comments"])


@pytest.mark.asyncio
async def test_card_detail_full_content_not_truncated(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """卡片详情返回完整正文（不截 160 字符）；信息流卡片仍只带摘要字段。"""
    long_content = "I was wandering through an endless moonlit library. " * 8
    dream = await create_dream(client, auth_headers, content=long_content)

    feed = (await client.get("/api/v1/community/feed", headers=other_headers)).json()
    card = feed["items"][0]
    # feed 契约不变：只有摘要，不含完整正文
    assert "content_blurred" not in card
    assert card["summary_blurred"].endswith("...")

    resp = await client.get(
        f"/api/v1/community/cards/{dream['id']}", headers=other_headers
    )
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    # 详情完整正文：不截断（长文完整下发），且无 PII 时与原文一致（服务端会 strip）
    assert detail["content_blurred"] == long_content.strip()
    assert len(detail["content_blurred"]) > 160


@pytest.mark.asyncio
async def test_card_detail_private_of_other_is_404(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """他人私有/不存在卡片 → 404 card_not_found（不泄露存在性）。"""
    private = await create_dream(client, auth_headers, visibility="private")
    resp = await client.get(f"/api/v1/community/cards/{private['id']}", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "card_not_found"
    resp = await client.get(f"/api/v1/community/cards/{uuid.uuid4()}", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_alias_lazy_assign_and_30d_rotation(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """匿名标识：首次惰性分配；超过 30 天后展示场景触发轮换，30 天内保持稳定。"""
    from app.services.community import alias as alias_mod

    first = (await client.get("/api/v1/community/settings", headers=auth_headers)).json()
    assert first["anonymous_alias"].startswith("Anonymous Dreamer #")
    assert first["alias_rotated_at"] is not None

    # 回拨 31 天并固定新标识序列，保证轮换结果可断言
    user_id = await get_user_id(client, auth_headers)
    async with session_factory() as session:
        user = await session.get(User, user_id)
        assert user is not None
        user.alias_rotated_at = utc_now() - timedelta(days=31)
        await session.commit()

    seq = iter(["Anonymous Dreamer #4242", "Anonymous Dreamer #4243"])
    monkeypatch.setattr(alias_mod, "_random_alias", lambda: next(seq))

    rotated = (await client.get("/api/v1/community/settings", headers=auth_headers)).json()
    assert rotated["anonymous_alias"] == "Anonymous Dreamer #4242"
    assert rotated["anonymous_alias"] != first["anonymous_alias"]

    # 30 天内再次访问不轮换
    again = (await client.get("/api/v1/community/settings", headers=auth_headers)).json()
    assert again["anonymous_alias"] == "Anonymous Dreamer #4242"
