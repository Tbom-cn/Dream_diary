"""梦境 CRUD 测试：分页列表 / 详情 / PATCH / 软删除 / 所有权隔离。"""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import register_user


async def create_dream(client: AsyncClient, headers: dict[str, str], **overrides: Any):
    """创建一条梦境（合法载荷，可覆盖字段）。"""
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


@pytest.fixture
async def other_headers(client: AsyncClient, register_payload: dict[str, Any]) -> dict[str, str]:
    """第二个用户的 Bearer 头（所有权隔离用例）。"""
    payload = {**register_payload, "email": "other@example.com"}
    user = await register_user(client, payload)
    return {"Authorization": f"Bearer {user['access_token']}"}


@pytest.mark.asyncio
async def test_list_pagination_and_order(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """分页与排序：created_at 倒序，page/page_size/total 契约。"""
    created = [await create_dream(client, auth_headers) for _ in range(3)]

    page1 = (await client.get("/api/v1/dreams?page=1&page_size=2", headers=auth_headers)).json()
    assert page1["total"] == 3
    assert page1["page"] == 1
    assert page1["page_size"] == 2
    assert len(page1["items"]) == 2

    page2 = (await client.get("/api/v1/dreams?page=2&page_size=2", headers=auth_headers)).json()
    assert len(page2["items"]) == 1

    # 倒序：page1 第一条是最后创建的
    assert page1["items"][0]["id"] == created[-1]["id"]
    assert page2["items"][0]["id"] == created[0]["id"]


@pytest.mark.asyncio
async def test_list_unauthorized(client: AsyncClient) -> None:
    """未登录列表 → 401。"""
    resp = await client.get("/api/v1/dreams")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_detail(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """详情返回与创建一致的契约。"""
    created = await create_dream(client, auth_headers, tags=["snake"])
    resp = await client.get(f"/api/v1/dreams/{created['id']}", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == created["id"]
    assert body["tags"] == ["snake"]


@pytest.mark.asyncio
async def test_detail_not_found(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """不存在的 id → 404 dream_not_found。"""
    resp = await client.get(f"/api/v1/dreams/{uuid.uuid4()}", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "dream_not_found"


@pytest.mark.asyncio
async def test_ownership_isolation(
    client: AsyncClient, auth_headers: dict[str, str], other_headers: dict[str, str]
) -> None:
    """他人资源一律 404（不泄露存在性）；列表互不可见。"""
    created = await create_dream(client, auth_headers)
    resp = await client.get(f"/api/v1/dreams/{created['id']}", headers=other_headers)
    assert resp.status_code == 404
    resp = await client.patch(
        f"/api/v1/dreams/{created['id']}", json={"visibility": "private"}, headers=other_headers
    )
    assert resp.status_code == 404
    resp = await client.delete(f"/api/v1/dreams/{created['id']}", headers=other_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_patch_updates_fields(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """PATCH 局部更新：可见性 / 内容 / 强度 / 情绪。"""
    created = await create_dream(client, auth_headers)
    resp = await client.patch(
        f"/api/v1/dreams/{created['id']}",
        json={
            "visibility": "private",
            "content": "Updated dream text.",
            "emotion_intensity": 5,
            "emotion_primary": "sad",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["visibility"] == "private"
    assert body["content"] == "Updated dream text."
    assert body["emotion_intensity"] == 5
    assert body["emotion_primary"] == "sad"
    # 未提交字段保持不变
    assert body["emotion_primary"] == "sad" and body["source"] == "manual"


@pytest.mark.asyncio
async def test_patch_replaces_tags(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """PATCH tags 为全量替换：旧标签被移除。"""
    created = await create_dream(client, auth_headers, tags=["snake", "ocean"])
    resp = await client.patch(
        f"/api/v1/dreams/{created['id']}", json={"tags": ["flying"]}, headers=auth_headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["tags"] == ["flying"]


@pytest.mark.asyncio
async def test_patch_regenerates_summary(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """内容更新后摘要重新生成。"""
    created = await create_dream(client, auth_headers)
    old_summary = created["summary_blurred"]
    resp = await client.patch(
        f"/api/v1/dreams/{created['id']}",
        json={"content": "Completely new long dream content for the summary."},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["summary_blurred"] != old_summary
    assert resp.json()["summary_blurred"].startswith("Completely new long dream")


@pytest.mark.asyncio
async def test_patch_title_can_be_cleared(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """PATCH title=null 清空标题。"""
    created = await create_dream(client, auth_headers, title="Nightmare")
    resp = await client.patch(
        f"/api/v1/dreams/{created['id']}", json={"title": None}, headers=auth_headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] is None


@pytest.mark.asyncio
async def test_soft_delete(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """软删除：204 → 详情 404 → 列表排除 → deleted_at 落库（行还在）。"""
    from app.models import Dream

    created = await create_dream(client, auth_headers)
    resp = await client.delete(f"/api/v1/dreams/{created['id']}", headers=auth_headers)
    assert resp.status_code == 204

    resp = await client.get(f"/api/v1/dreams/{created['id']}", headers=auth_headers)
    assert resp.status_code == 404
    resp = await client.get("/api/v1/dreams", headers=auth_headers)
    assert resp.json()["total"] == 0

    async with session_factory() as session:
        row = await session.get(Dream, uuid.UUID(created["id"]))
    assert row is not None and row.deleted_at is not None


@pytest.mark.asyncio
async def test_delete_twice_returns_404(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """软删后再次删除 → 404（查询已过滤）。"""
    created = await create_dream(client, auth_headers)
    assert (await client.delete(f"/api/v1/dreams/{created['id']}", headers=auth_headers)).status_code == 204
    resp = await client.delete(f"/api/v1/dreams/{created['id']}", headers=auth_headers)
    assert resp.status_code == 404
