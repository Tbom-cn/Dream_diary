"""设备推送令牌路由测试：POST/DELETE /api/v1/devices/push-token（均需登录）。"""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import DevicePushToken
from tests.conftest import register_user

TOKEN_A = "ExponentPushToken[AAAAAAAAAAAAAAAAAAAAAA]"
TOKEN_B = "ExponentPushToken[BBBBBBBBBBBBBBBBBBBBBB]"


async def fetch_rows(
    session_factory: async_sessionmaker[AsyncSession], token: str
) -> list[DevicePushToken]:
    """直接查库返回该 token 的记录（用于断言归属与去重）。"""
    async with session_factory() as session:
        return list(
            (
                await session.scalars(
                    select(DevicePushToken).where(DevicePushToken.token == token)
                )
            ).all()
        )


@pytest.mark.asyncio
async def test_register_requires_login(client: AsyncClient) -> None:
    """未登录 → 401。"""
    resp = await client.post(
        "/api/v1/devices/push-token",
        json={"token": TOKEN_A, "platform": "ios"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_register_creates_token(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """首次登记 → status=registered，库中落一条记录。"""
    resp = await client.post(
        "/api/v1/devices/push-token",
        json={
            "token": TOKEN_A,
            "platform": "ios",
            "device_id": None,
            "app_version": "1.0.0",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "registered"

    rows = await fetch_rows(session_factory, TOKEN_A)
    assert len(rows) == 1
    assert rows[0].platform == "ios"
    assert rows[0].app_version == "1.0.0"


@pytest.mark.asyncio
async def test_register_is_idempotent(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """同一 token 重复登记 → status=updated，不产生重复行。"""
    payload: dict[str, Any] = {"token": TOKEN_A, "platform": "ios"}
    first = await client.post("/api/v1/devices/push-token", json=payload, headers=auth_headers)
    assert first.json()["status"] == "registered"

    second = await client.post(
        "/api/v1/devices/push-token",
        json={**payload, "platform": "android"},
        headers=auth_headers,
    )
    assert second.json()["status"] == "updated"

    rows = await fetch_rows(session_factory, TOKEN_A)
    assert len(rows) == 1
    assert rows[0].platform == "android"


@pytest.mark.asyncio
async def test_register_reassigns_owner(
    client: AsyncClient,
    auth_headers: dict[str, str],
    register_payload: dict[str, Any],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """同设备换账号登录 → token 归属改判到新用户（旧账号不再收到推送）。"""
    await client.post(
        "/api/v1/devices/push-token",
        json={"token": TOKEN_A, "platform": "ios"},
        headers=auth_headers,
    )

    other = await register_user(client, {**register_payload, "email": "other@example.com"})
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    resp = await client.post(
        "/api/v1/devices/push-token",
        json={"token": TOKEN_A, "platform": "ios"},
        headers=other_headers,
    )
    assert resp.json()["status"] == "updated"

    rows = await fetch_rows(session_factory, TOKEN_A)
    assert len(rows) == 1
    assert str(rows[0].user_id) == other["id"]


@pytest.mark.asyncio
async def test_unregister_deletes_own_token(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """注销令牌 → 204，记录被删除。"""
    await client.post(
        "/api/v1/devices/push-token",
        json={"token": TOKEN_A, "platform": "ios"},
        headers=auth_headers,
    )

    resp = await client.delete(
        "/api/v1/devices/push-token", params={"token": TOKEN_A}, headers=auth_headers
    )
    assert resp.status_code == 204, resp.text
    assert await fetch_rows(session_factory, TOKEN_A) == []


@pytest.mark.asyncio
async def test_unregister_only_own_token(
    client: AsyncClient,
    auth_headers: dict[str, str],
    register_payload: dict[str, Any],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """不能删除他人名下的令牌（越权删除无效）。"""
    other = await register_user(client, {**register_payload, "email": "other@example.com"})
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    await client.post(
        "/api/v1/devices/push-token",
        json={"token": TOKEN_B, "platform": "ios"},
        headers=other_headers,
    )

    resp = await client.delete(
        "/api/v1/devices/push-token", params={"token": TOKEN_B}, headers=auth_headers
    )
    assert resp.status_code == 204, resp.text
    assert len(await fetch_rows(session_factory, TOKEN_B)) == 1


@pytest.mark.asyncio
async def test_register_rejects_unknown_platform(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """platform 只接受 ios / android → 422。"""
    resp = await client.post(
        "/api/v1/devices/push-token",
        json={"token": TOKEN_A, "platform": "web"},
        headers=auth_headers,
    )
    assert resp.status_code == 422
