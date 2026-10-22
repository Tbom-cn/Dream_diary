"""refresh 轮换与登出：旧 refresh 立即失效、只存哈希、幂等登出。"""

from conftest import login, register_user
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AuthSession


async def test_refresh_rotates_tokens(client: AsyncClient, register_payload: dict) -> None:
    """refresh 成功 → 新 token 对；旧 refresh 复用 → 401（轮换防重放）。"""
    await register_user(client, register_payload)
    tokens = await login(client, register_payload["email"], register_payload["password"])

    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert resp.status_code == 200
    new_tokens = resp.json()
    assert new_tokens["access_token"]
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # 旧 refresh 已被轮换撤销
    replay = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert replay.status_code == 401


async def test_refresh_with_invalid_token(client: AsyncClient) -> None:
    """伪 JWT / 随机串 → 401。"""
    for bad in ("not-a-jwt", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.invalid-sig"):
        resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": bad})
        assert resp.status_code == 401


async def test_refresh_after_logout_fails(client: AsyncClient, register_payload: dict) -> None:
    """登出后 refresh → 401。"""
    await register_user(client, register_payload)
    tokens = await login(client, register_payload["email"], register_payload["password"])

    resp = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert resp.status_code == 204

    after = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert after.status_code == 401


async def test_logout_is_idempotent(client: AsyncClient, register_payload: dict) -> None:
    """重复登出同一 refresh 仍返回 204（幂等）。"""
    await register_user(client, register_payload)
    tokens = await login(client, register_payload["email"], register_payload["password"])
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    body = {"refresh_token": tokens["refresh_token"]}
    first = await client.post("/api/v1/auth/logout", json=body, headers=headers)
    second = await client.post("/api/v1/auth/logout", json=body, headers=headers)
    assert first.status_code == 204
    assert second.status_code == 204


async def test_refresh_token_stored_as_hash_only(
    client: AsyncClient,
    register_payload: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """数据库只存 sha256 哈希，明文 refresh token 不落库。"""
    await register_user(client, register_payload)
    tokens = await login(client, register_payload["email"], register_payload["password"])

    async with session_factory() as s:
        hashes = (
            (await s.execute(select(AuthSession.refresh_token_hash))).scalars().all()
        )
    assert tokens["refresh_token"] not in hashes
    assert all(len(h) == 64 for h in hashes)
