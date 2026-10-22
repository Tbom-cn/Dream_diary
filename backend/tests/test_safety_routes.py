"""安全路由测试：危机转介展示/确认 + 所有权隔离（文档「四、5」）。

ASGITransport 不触发 lifespan，转介资源需在测试内显式种子。
"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import EventLog, ReferralResource, SafetyEvent
from app.services.referral_resources import PRESET_REFERRALS, ensure_referral_resources
from tests.conftest import register_user

HIGH_RISK_CONTENT = "I've been thinking about suicide every day this week."
PII_CONTENT = "Call me at 212-555-0143 after work."
BENIGN_CONTENT = "I was flying over the ocean and saw a snake."


async def create_dream(
    client: AsyncClient, headers: dict[str, str], content: str
) -> dict:
    """创建梦境的通用助手（默认 community，便于观察强制私有）。"""
    resp = await client.post(
        "/api/v1/dreams",
        json={
            "content": content,
            "emotion_primary": "sad",
            "emotion_intensity": 3,
            "visibility": "community",
            "tags": ["dream"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
async def seeded_referrals(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """种入 988 转介资源（替代 lifespan 种子）。"""
    async with session_factory() as session:
        await ensure_referral_resources(session)
        await session.commit()


async def test_high_risk_create_forces_private_with_event(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """L2 正文 → 201 + is_high_risk + 强制 private + safety_events 落一条。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)
    assert dream["is_high_risk"] is True
    assert dream["visibility"] == "private"

    async with session_factory() as session:
        events = (
            await session.scalars(
                select(SafetyEvent).where(
                    SafetyEvent.dream_id == uuid.UUID(dream["id"])
                )
            )
        ).all()
    assert len(events) == 1
    assert events[0].flag_type == "self_harm"
    assert events[0].referral_shown is False
    assert events[0].referral_ack is False


async def test_referrals_benign_dream_404(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
) -> None:
    """非高危梦境不开放转介资源（404 dream_not_found）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    resp = await client.get(
        "/api/v1/safety/referrals", params={"dream_id": dream["id"]}, headers=auth_headers
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "dream_not_found"


async def test_referrals_first_show_marks_and_tracks(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """首次拉取返回 988 资源 + 置 referral_shown + 1 条展示埋点；二次拉取不重复。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)
    resp = await client.get(
        "/api/v1/safety/referrals", params={"dream_id": dream["id"]}, headers=auth_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["flag_type"] == "self_harm"
    referrals = body["referrals"]
    assert len(referrals) == 1
    assert referrals[0]["name"] == "988 Suicide & Crisis Lifeline"
    assert referrals[0]["contact"] == "988"
    assert referrals[0]["url"] == "https://988lifeline.org"

    async with session_factory() as session:
        event = (await session.scalars(select(SafetyEvent))).one()
        assert event.referral_shown is True
        shown = (
            await session.scalars(
                select(EventLog).where(EventLog.event_name == "safety_referral_shown")
            )
        ).all()
        assert len(shown) == 1

    resp2 = await client.get(
        "/api/v1/safety/referrals", params={"dream_id": dream["id"]}, headers=auth_headers
    )
    assert resp2.status_code == 200
    async with session_factory() as session:
        shown = (
            await session.scalars(
                select(EventLog).where(EventLog.event_name == "safety_referral_shown")
            )
        ).all()
        assert len(shown) == 1  # 幂等：不重复埋点


async def test_referrals_other_users_dream_404(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
    register_payload: dict,
) -> None:
    """他人梦境不可拉取转介资源（404，无越权泄露）。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)

    other_payload = {**register_payload, "email": "other@example.com"}
    other = await register_user(client, other_payload)
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}

    resp = await client.get(
        "/api/v1/safety/referrals", params={"dream_id": dream["id"]}, headers=other_headers
    )
    assert resp.status_code == 404


async def test_ack_referral_once_and_idempotent(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """确认转介 → 204 + referral_ack + 1 条确认埋点；重复确认幂等。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)
    resp = await client.get(
        "/api/v1/safety/referrals", params={"dream_id": dream["id"]}, headers=auth_headers
    )
    event_id = resp.json()["event_id"]

    ack_resp = await client.post(
        f"/api/v1/safety/events/{event_id}/ack", headers=auth_headers
    )
    assert ack_resp.status_code == 204

    async with session_factory() as session:
        event = (await session.scalars(select(SafetyEvent))).one()
        assert event.referral_ack is True
        acks = (
            await session.scalars(
                select(EventLog).where(EventLog.event_name == "safety_referral_ack")
            )
        ).all()
        assert len(acks) == 1

    ack_resp2 = await client.post(
        f"/api/v1/safety/events/{event_id}/ack", headers=auth_headers
    )
    assert ack_resp2.status_code == 204
    async with session_factory() as session:
        acks = (
            await session.scalars(
                select(EventLog).where(EventLog.event_name == "safety_referral_ack")
            )
        ).all()
        assert len(acks) == 1  # 幂等


async def test_ack_other_users_event_404(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
    register_payload: dict,
) -> None:
    """他人不可确认非本人梦境的转介事件（404）。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)
    resp = await client.get(
        "/api/v1/safety/referrals", params={"dream_id": dream["id"]}, headers=auth_headers
    )
    event_id = resp.json()["event_id"]

    other_payload = {**register_payload, "email": "stranger@example.com"}
    other = await register_user(client, other_payload)
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}

    ack_resp = await client.post(
        f"/api/v1/safety/events/{event_id}/ack", headers=other_headers
    )
    assert ack_resp.status_code == 404


async def test_referrals_unknown_dream_404(
    client: AsyncClient,
    auth_headers: dict[str, str],
    seeded_referrals: None,
) -> None:
    """不存在的 dream_id → 404。"""
    resp = await client.get(
        "/api/v1/safety/referrals",
        params={"dream_id": str(uuid.uuid4())},
        headers=auth_headers,
    )
    assert resp.status_code == 404


async def test_ensure_referral_resources_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """重复调用种子不产生重复（回归：曾因 scalars 取多列使判断永真、每次启动重复插入）。"""
    for _ in range(3):
        async with session_factory() as session:
            await ensure_referral_resources(session)
            await session.commit()
    async with session_factory() as session:
        rows = (await session.scalars(select(ReferralResource))).all()
    assert len(rows) == len(PRESET_REFERRALS)
    assert {r.country for r in rows} == {"US", "CN", "JP"}
    assert sum(1 for r in rows if r.country == "US") == 1
    assert sum(1 for r in rows if r.country == "CN") == 1
    assert sum(1 for r in rows if r.country == "JP") == 1
