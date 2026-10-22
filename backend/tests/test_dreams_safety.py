"""梦境创建/编辑的安全集成测试：PII 强制私有 + L2 高危链路（文档「四、5」）。"""

import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import SafetyEvent

BENIGN_CONTENT = "I was flying over the ocean and saw a snake."
PII_CONTENT = "Call me at 212-555-0143 after work."
HIGH_RISK_CONTENT = "I've been thinking about suicide every day this week."
L1_CONTENT = "I keep having panic attacks in my dreams lately."


async def create_dream(
    client: AsyncClient, headers: dict[str, str], content: str
) -> dict:
    """创建梦境助手（默认请求 community，便于观察强制私有）。"""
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


async def patch_dream(
    client: AsyncClient, headers: dict[str, str], dream_id: str, content: str
) -> dict:
    """PATCH 正文助手。"""
    resp = await client.patch(
        f"/api/v1/dreams/{dream_id}", json={"content": content}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def count_safety_events(
    session_factory: async_sessionmaker[AsyncSession], dream_id: str
) -> list[SafetyEvent]:
    async with session_factory() as session:
        return list(
            (
                await session.scalars(
                    select(SafetyEvent).where(SafetyEvent.dream_id == uuid.UUID(dream_id))
                )
            ).all()
        )


async def test_benign_community_stays_community(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """正常内容：community 保持 community，无高危无事件。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    assert dream["is_high_risk"] is False
    assert dream["visibility"] == "community"
    assert await count_safety_events(session_factory, dream["id"]) == []


async def test_pii_content_forces_private_without_event(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """PII 命中 → 强制 private 但不算高危、不落 safety_events。"""
    dream = await create_dream(client, auth_headers, PII_CONTENT)
    assert dream["is_high_risk"] is False
    assert dream["visibility"] == "private"
    assert await count_safety_events(session_factory, dream["id"]) == []


async def test_l2_content_high_risk_with_self_harm_event(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """L2 自伤内容 → private + is_high_risk + SafetyEvent(flag=self_harm)。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)
    assert dream["is_high_risk"] is True
    assert dream["visibility"] == "private"
    events = await count_safety_events(session_factory, dream["id"])
    assert len(events) == 1
    assert events[0].flag_type == "self_harm"


async def test_l1_distress_keeps_community_without_event(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """L1 痛苦内容：不强制私有、不落事件（仅 L2 进安全链路）。"""
    dream = await create_dream(client, auth_headers, L1_CONTENT)
    assert dream["is_high_risk"] is False
    assert dream["visibility"] == "community"
    assert await count_safety_events(session_factory, dream["id"]) == []


async def test_patch_to_l2_sets_high_risk_sticky_once(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """编辑为 L2 → 高危置位 + 1 条事件；再次编辑不清除高危、不重复落事件。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    assert dream["is_high_risk"] is False

    updated = await patch_dream(client, auth_headers, dream["id"], HIGH_RISK_CONTENT)
    assert updated["is_high_risk"] is True
    assert updated["visibility"] == "private"
    assert len(await count_safety_events(session_factory, dream["id"])) == 1

    again = await patch_dream(client, auth_headers, dream["id"], "just a strange dream")
    assert again["is_high_risk"] is True  # 粘性：不随编辑清除
    assert len(await count_safety_events(session_factory, dream["id"])) == 1


async def test_patch_to_pii_forces_private(
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    """编辑为含 PII 正文 → 强制 private（未高危）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    updated = await patch_dream(client, auth_headers, dream["id"], PII_CONTENT)
    assert updated["is_high_risk"] is False
    assert updated["visibility"] == "private"
