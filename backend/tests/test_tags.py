"""标签服务测试：预置种子幂等 / preset 端点 / suggest 匹配与词边界。"""

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.preset_tags import PRESET_TAGS, ensure_preset_tags
from app.services.tagging import match_tags, normalize_text


async def seed_preset_tags(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """在测试库手动种子预置标签（ASGITransport 不触发应用 lifespan）。"""
    async with session_factory() as session:
        await ensure_preset_tags(session)
        await session.commit()


@pytest.mark.asyncio
async def test_ensure_preset_tags_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """种子两次仍为 48 条（幂等）。"""
    from app.models import Tag

    await seed_preset_tags(session_factory)
    await seed_preset_tags(session_factory)

    async with session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(Tag))
    assert count == len(PRESET_TAGS) == 48


@pytest.mark.asyncio
async def test_preset_endpoint(client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]) -> None:
    """GET /api/v1/tags/preset 无需登录，返回 48 条且分组正确。"""
    await seed_preset_tags(session_factory)
    resp = await client.get("/api/v1/tags/preset")
    assert resp.status_code == 200
    tags = resp.json()["tags"]
    assert len(tags) == 48
    categories = {t["category"] for t in tags}
    assert categories == {"scenario", "entity", "setting"}
    by_cat = {c: sum(1 for t in tags if t["category"] == c) for c in categories}
    assert by_cat == {"scenario": 20, "entity": 14, "setting": 14}


@pytest.mark.asyncio
async def test_preset_endpoint_empty_before_seed(client: AsyncClient) -> None:
    """未种子（空库）时返回空列表且不报错。"""
    resp = await client.get("/api/v1/tags/preset")
    assert resp.status_code == 200
    assert resp.json()["tags"] == []


@pytest.mark.asyncio
async def test_preset_orders_by_usage_desc(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """同一分类内按使用频次降序：用过的排前，未使用的按字母序兜底。"""
    await seed_preset_tags(session_factory)

    async def create(tags: list[str]) -> None:
        resp = await client.post(
            "/api/v1/dreams",
            json={
                "content": "",
                "emotion_primary": "calm",
                "emotion_intensity": 2,
                "tags": tags,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201, resp.text

    await create(["flying"])
    await create(["flying"])
    await create(["falling"])

    resp = await client.get("/api/v1/tags/preset")
    scenario = [t["name"] for t in resp.json()["tags"] if t["category"] == "scenario"]
    # flying 用 2 次 > falling 用 1 次 > being chased 未使用（纯字母序下 being chased 会排最前）
    assert scenario.index("flying") < scenario.index("falling")
    assert scenario.index("falling") < scenario.index("being chased")


@pytest.mark.asyncio
async def test_suggest_matches(client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]) -> None:
    """suggest：预置词命中，顺序保持预置库顺序。"""
    await seed_preset_tags(session_factory)
    resp = await client.post(
        "/api/v1/tags/suggest",
        json={"text": "I was flying over the ocean and saw a snake. Felt weightless."},
    )
    assert resp.status_code == 200
    tags = resp.json()["tags"]
    assert {"flying", "ocean", "snake", "weightless"}.issubset(set(tags))


@pytest.mark.asyncio
async def test_suggest_no_match(client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]) -> None:
    """无命中文本返回空列表。"""
    await seed_preset_tags(session_factory)
    resp = await client.post("/api/v1/tags/suggest", json={"text": "zzz qqq xxx"})
    assert resp.status_code == 200
    assert resp.json()["tags"] == []


@pytest.mark.asyncio
async def test_suggest_limit_20(client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]) -> None:
    """命中数超过上限时截断到 20（把 48 个预置词全部塞进文本）。"""
    await seed_preset_tags(session_factory)
    text = " ".join(name for _, name in PRESET_TAGS)
    resp = await client.post("/api/v1/tags/suggest", json={"text": text})
    assert resp.status_code == 200
    assert len(resp.json()["tags"]) == 20


@pytest.mark.asyncio
async def test_suggest_requires_text(client: AsyncClient) -> None:
    """空文本 → 422。"""
    resp = await client.post("/api/v1/tags/suggest", json={"text": ""})
    assert resp.status_code == 422


def test_normalize_text_word_boundaries() -> None:
    """规范化：小写、标点折叠空格、首尾补空格。"""
    assert normalize_text("I was FLYING!") == " i was flying "


def test_match_tags_word_boundary() -> None:
    """词边界：子串不误命中；含连字符的预置名（ex-partner）按归一化匹配。"""
    assert match_tags("I was flying", ["flying"]) == ["flying"]
    assert match_tags("I was flyingly away", ["flying"]) == []
    assert match_tags("my ex partner left", ["ex-partner"]) == ["ex-partner"]
    assert match_tags("a snake and a spider", ["snake", "spider"]) == ["snake", "spider"]
