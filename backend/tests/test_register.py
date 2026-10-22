"""注册流程：三同意项 + 年龄门槛 + 邮箱唯一性 + 合规证据落库。"""

import uuid

from conftest import register_user
from httpx import AsyncClient
from sqlalchemy import select

from app.models import Consent, ConsentType


async def test_register_success_returns_tokens(client: AsyncClient, register_payload: dict) -> None:
    """auto-verify 模式：201 直接激活并附带 token 对。"""
    data = await register_user(client, register_payload)
    assert data["status"] == "active"
    assert data["email"] == "user@example.com"
    assert data["country"] == "US"
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["token_type"] == "bearer"


async def test_register_persists_consent_evidence(
    client: AsyncClient, register_payload: dict, session_factory
) -> None:
    """注册成功落三条同意记录（合规证据链）。"""
    data = await register_user(client, register_payload)
    async with session_factory() as s:
        rows = (
            (await s.execute(select(Consent).where(Consent.user_id == uuid.UUID(data["id"]))))
            .scalars()
            .all()
        )
    assert {c.consent_type for c in rows} == set(ConsentType)
    assert all(c.accepted for c in rows)


async def test_register_rejects_missing_consent(client: AsyncClient, register_payload: dict) -> None:
    """任一同意项为 false → 422 consents_required。"""
    payload = {**register_payload, "consents": {**register_payload["consents"], "privacy_policy": False}}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422
    assert resp.json()["detail"] == "consents_required"


async def test_register_rejects_duplicate_email(client: AsyncClient, register_payload: dict) -> None:
    """重复邮箱 → 409 email_already_registered。"""
    await register_user(client, register_payload)
    resp = await client.post("/api/v1/auth/register", json=register_payload)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "email_already_registered"


async def test_register_email_normalized_to_lowercase(client: AsyncClient, register_payload: dict) -> None:
    """邮箱统一小写：大写变体重复注册同样 409。"""
    await register_user(client, register_payload)
    payload = {**register_payload, "email": "USER@EXAMPLE.COM"}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 409


async def test_register_rejects_short_password(client: AsyncClient, register_payload: dict) -> None:
    """密码 < 8 位 → 422（pydantic 校验）。"""
    payload = {**register_payload, "password": "short"}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422


async def test_register_rejects_invalid_timezone(client: AsyncClient, register_payload: dict) -> None:
    """非法 IANA 时区 → 422 invalid_timezone。"""
    payload = {**register_payload, "timezone": "Mars/Olympus_Mons"}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422
    assert resp.json()["detail"] == "invalid_timezone"


async def test_register_rejects_bad_email_format(client: AsyncClient, register_payload: dict) -> None:
    """非法邮箱格式 → 422（pydantic EmailStr）。"""
    payload = {**register_payload, "email": "not-an-email"}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422


async def test_register_rejects_invalid_country(client: AsyncClient, register_payload: dict) -> None:
    """国家码非两位字母 → 422（pydantic pattern）。"""
    payload = {**register_payload, "country": "USA"}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422


async def test_register_language_defaults_from_accept_language(
    client: AsyncClient, register_payload: dict
) -> None:
    """未带 language：按请求 Accept-Language 首选子标签归一化落库（zh → zh-CN）。"""
    resp = await client.post(
        "/api/v1/auth/register",
        json=register_payload,
        headers={"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["language"] == "zh-CN"


async def test_register_language_explicit_body_overrides(
    client: AsyncClient, register_payload: dict
) -> None:
    """显式 body.language 优先于 Accept-Language，且做 BCP-47 归一化（ja → ja-JP）。"""
    payload = {**register_payload, "language": "ja"}
    resp = await client.post(
        "/api/v1/auth/register",
        json=payload,
        headers={"Accept-Language": "en-US"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["language"] == "ja-JP"


async def test_update_preferences_normalizes_language(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """PATCH 偏好：变体语言归一化后落库（zh-Hans → zh-CN），/me 同步返回。"""
    resp = await client.patch(
        "/api/v1/account/preferences",
        json={"language": "zh-Hans"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["language"] == "zh-CN"

    me = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["language"] == "zh-CN"


async def test_me_returns_language_default(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """/me 默认返回 DEFAULT_LANGUAGE（en-US）。"""
    me = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["language"] == "en-US"
