"""邮箱验证落地页（根路径 /verify-email，非 /api/v1）。"""

from conftest import register_user
from httpx import AsyncClient

from app.core.config import settings
from app.core.security import create_email_verification_token


async def test_verify_email_activates_pending_user(
    client: AsyncClient, register_payload: dict, monkeypatch
) -> None:
    """auto-verify 关闭：注册得 pending，验证链接点击后激活，可正常登录。"""
    monkeypatch.setattr(settings, "email_auto_verify", False)
    data = await register_user(client, register_payload)
    assert data["status"] == "pending_verification"
    assert data["access_token"] is None

    token = create_email_verification_token(data["id"])
    resp = await client.get("/verify-email", params={"token": token})
    assert resp.status_code == 200
    assert "Email verified" in resp.text

    # 激活后可登录
    login_resp = await client.post(
        "/api/v1/auth/login",
        data={"username": register_payload["email"], "password": register_payload["password"]},
    )
    assert login_resp.status_code == 200


async def test_verify_email_rejects_invalid_token(client: AsyncClient) -> None:
    """伪 token → 400 HTML。"""
    resp = await client.get("/verify-email", params={"token": "forged-token"})
    assert resp.status_code == 400


async def test_verify_email_link_single_use(
    client: AsyncClient, register_payload: dict, monkeypatch
) -> None:
    """已激活用户再次点击链接 → 400（链接视为已使用）。"""
    monkeypatch.setattr(settings, "email_auto_verify", False)
    data = await register_user(client, register_payload)
    token = create_email_verification_token(data["id"])

    first = await client.get("/verify-email", params={"token": token})
    assert first.status_code == 200
    second = await client.get("/verify-email", params={"token": token})
    assert second.status_code == 400


async def test_verify_email_unknown_user_token(client: AsyncClient) -> None:
    """token 指向不存在的用户 → 400。"""
    import uuid

    token = create_email_verification_token(uuid.uuid4())
    resp = await client.get("/verify-email", params={"token": token})
    assert resp.status_code == 400
