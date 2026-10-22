"""情绪路由测试：GET /api/v1/emotions/mine（我的常用情绪，需登录）。"""

from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest import register_user


async def create_dream(client: AsyncClient, headers: dict[str, str], emotion: str) -> str:
    """创建一条最简梦境（只有正文 + 情绪），返回梦境 id。"""
    resp = await client.post(
        "/api/v1/dreams",
        json={
            "content": "I floated above the city lights.",
            "emotion_primary": emotion,
            "emotion_intensity": 2,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def get_my_emotions(client: AsyncClient, headers: dict[str, str]) -> list[str]:
    """GET /api/v1/emotions/mine（断言 200）并返回情绪列表。"""
    resp = await client.get("/api/v1/emotions/mine", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["emotions"]


@pytest.mark.asyncio
async def test_my_emotions_requires_login(client: AsyncClient) -> None:
    """未登录 → 401。"""
    resp = await client.get("/api/v1/emotions/mine")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_my_emotions_empty_for_new_user(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """没有记录时返回空列表（未用过的情绪由前端按兜底顺序补齐）。"""
    assert await get_my_emotions(client, auth_headers) == []


@pytest.mark.asyncio
async def test_my_emotions_orders_by_usage_desc(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """按使用频次降序：calm 用 2 次 > sad 用 1 次。"""
    await create_dream(client, auth_headers, "sad")
    await create_dream(client, auth_headers, "calm")
    await create_dream(client, auth_headers, "calm")
    assert await get_my_emotions(client, auth_headers) == ["calm", "sad"]


@pytest.mark.asyncio
async def test_my_emotions_excludes_deleted(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """软删除的梦境不计入频次。"""
    dream_id = await create_dream(client, auth_headers, "awe")
    assert await get_my_emotions(client, auth_headers) == ["awe"]

    resp = await client.delete(f"/api/v1/dreams/{dream_id}", headers=auth_headers)
    assert resp.status_code == 204, resp.text
    assert await get_my_emotions(client, auth_headers) == []


@pytest.mark.asyncio
async def test_my_emotions_isolated_per_user(
    client: AsyncClient,
    auth_headers: dict[str, str],
    register_payload: dict[str, Any],
) -> None:
    """只统计本人梦境，不串号。"""
    await create_dream(client, auth_headers, "lonely")

    other = await register_user(client, {**register_payload, "email": "other@example.com"})
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    await create_dream(client, other_headers, "proud")

    assert await get_my_emotions(client, auth_headers) == ["lonely"]
    assert await get_my_emotions(client, other_headers) == ["proud"]
