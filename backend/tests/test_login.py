"""登录流程：凭证校验 + 状态机拦截（pending / banned）。"""

import uuid
from typing import Any

from conftest import login, register_user
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models import User, UserStatus


async def test_login_success(client: AsyncClient, register_payload: dict) -> None:
    """正确凭证 → 200 token 对。"""
    await register_user(client, register_payload)
    data = await login(client, register_payload["email"], register_payload["password"])
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["token_type"] == "bearer"


async def test_login_wrong_password(client: AsyncClient, register_payload: dict) -> None:
    """密码错误 → 401 invalid_credentials。"""
    await register_user(client, register_payload)
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": register_payload["email"], "password": "wrong-password"},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "invalid_credentials"


async def test_login_unknown_email(client: AsyncClient, register_payload: dict) -> None:
    """邮箱不存在 → 401（与密码错误同 detail，防枚举）。"""
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": "ghost@example.com", "password": "whatever-pass"},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "invalid_credentials"


async def test_login_pending_verification_rejected(
    client: AsyncClient,
    register_payload: dict,
    monkeypatch,
) -> None:
    """未验证邮箱（email_auto_verify=False 注册）→ 403 email_not_verified。"""
    monkeypatch.setattr(settings, "email_auto_verify", False)
    data = await register_user(client, register_payload)
    assert data["status"] == "pending_verification"
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": register_payload["email"], "password": register_payload["password"]},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "email_not_verified"


async def test_login_banned_rejected(
    client: AsyncClient,
    register_payload: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """banned 用户 → 403 account_banned。"""
    data = await register_user(client, register_payload)

    async with session_factory() as s:
        user = await s.get(User, uuid.UUID(data["id"]))
        assert user is not None
        user.status = UserStatus.banned
        await s.commit()

    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": register_payload["email"], "password": register_payload["password"]},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "account_banned"


async def test_me_requires_valid_token(client: AsyncClient, register_payload: dict) -> None:
    """/auth/me：有效 access → 200；无 token / 伪造 token → 401。"""
    data = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    resp = await client.get("/api/v1/auth/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["email"] == register_payload["email"]

    no_auth = await client.get("/api/v1/auth/me")
    assert no_auth.status_code in (401, 403)

    bad = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401


async def test_me_rejects_access_token_of_inactive_user(
    client: AsyncClient,
    register_payload: dict,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """access token 有效但用户被 ban → 401。"""
    data: dict[str, Any] = await register_user(client, register_payload)
    async with session_factory() as s:
        user = await s.get(User, uuid.UUID(data["id"]))
        assert user is not None
        user.status = UserStatus.banned
        await s.commit()
    resp = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"}
    )
    assert resp.status_code == 401
