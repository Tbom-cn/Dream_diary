"""创建梦境接口测试（POST /api/v1/dreams）：契约 / 校验 / 埋点 / 后台标签抽取。"""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import EventLog
from app.services.preset_tags import ensure_preset_tags
from tests.conftest import register_user

VALID_PAYLOAD: dict[str, Any] = {
    "content": "I was flying over the ocean and saw a snake.",
    "emotion_primary": "anxious",
    "emotion_intensity": 3,
    "tags": ["custom one"],
    "source": "manual",
}


async def create_dream(client: AsyncClient, headers: dict[str, str], **overrides: Any):
    """用合法载荷创建梦境（可覆盖字段），返回响应。"""
    payload = {**VALID_PAYLOAD, **overrides}
    return await client.post("/api/v1/dreams", json=payload, headers=headers)


async def latest_event(
    session_factory: async_sessionmaker[AsyncSession], name: str
) -> EventLog | None:
    """取测试库中某事件名的记录（同秒 dedup 下最多一条）。"""
    async with session_factory() as session:
        rows = (
            await session.scalars(select(EventLog).where(EventLog.event_name == name))
        ).all()
        return rows[-1] if rows else None


@pytest.mark.asyncio
async def test_create_success(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """合法创建返回 201 与完整字段契约。"""
    resp = await create_dream(client, auth_headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert uuid.UUID(body["id"])  # 合法 UUID
    assert body["title"] is None
    assert body["content"] == VALID_PAYLOAD["content"]
    assert body["emotion_primary"] == "anxious"
    assert body["emotion_intensity"] == 3
    assert body["occurred_at"]  # 服务端补当前时间
    assert body["source"] == "manual"
    assert body["visibility"] == "community"
    assert body["is_high_risk"] is False
    assert body["tags"] == ["custom one"]
    assert body["summary_blurred"]  # 摘要占位已生成
    assert body["created_at"] and body["updated_at"]


@pytest.mark.asyncio
async def test_create_writes_record_submit_event(
    client: AsyncClient, auth_headers: dict[str, str], session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """服务端权威埋点：创建成功写 record_submit，props 符合事件字典。"""
    resp = await create_dream(client, auth_headers)
    assert resp.status_code == 201, resp.text
    dream_id = resp.json()["id"]

    event = await latest_event(session_factory, "record_submit")
    assert event is not None
    assert event.props == {
        "dream_id": dream_id,
        "emotion_primary": "anxious",
        "emotion_intensity": 3,
        "has_voice": False,
        "source": "manual",
    }


@pytest.mark.asyncio
async def test_create_voice_sets_has_voice(
    client: AsyncClient, auth_headers: dict[str, str], session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """语音来源：响应 source=voice，埋点 has_voice=True。"""
    resp = await create_dream(client, auth_headers, source="voice")
    assert resp.status_code == 201, resp.text
    assert resp.json()["source"] == "voice"
    event = await latest_event(session_factory, "record_submit")
    assert event is not None and event.props["has_voice"] is True


@pytest.mark.asyncio
async def test_create_too_short(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """正文（去空白）与标签同时为空 → 422 record_too_short。"""
    resp = await create_dream(client, auth_headers, content="   ", tags=[])
    assert resp.status_code == 422
    assert resp.json()["detail"] == "record_too_short"


@pytest.mark.asyncio
async def test_create_tags_only(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """仅标签无正文也合法（用户可以只挑关键词）。"""
    resp = await create_dream(client, auth_headers, content="", tags=["snake"])
    assert resp.status_code == 201, resp.text
    assert resp.json()["tags"] == ["snake"]


@pytest.mark.asyncio
async def test_create_invalid_emotion(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """非法情绪枚举 → 422。"""
    resp = await create_dream(client, auth_headers, emotion_primary="ecstatic")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_intensity_out_of_range(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """强度 0 / 6 → 422。"""
    for bad in (0, 6):
        resp = await create_dream(client, auth_headers, emotion_intensity=bad)
        assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_unauthorized(client: AsyncClient) -> None:
    """未登录 → 401。"""
    resp = await client.post("/api/v1/dreams", json=VALID_PAYLOAD)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_create_title_too_long(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """标题超过 120 字符 → 422。"""
    resp = await create_dream(client, auth_headers, title="x" * 121)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_too_many_tags(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """标签超过 5 个 → 422。"""
    resp = await create_dream(client, auth_headers, tags=[f"tag{i}" for i in range(6)])
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_tag_too_long(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """单标签超过 40 字符 → 422。"""
    resp = await create_dream(client, auth_headers, tags=["x" * 41])
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_normalizes_tags(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """标签规范化：小写、去空白项、去重。"""
    resp = await create_dream(client, auth_headers, tags=["  Snake ", "SNAKE", "", "Cat"])
    assert resp.status_code == 201, resp.text
    # tags 响应按 Tag.name 字母序返回（relationship order_by）
    assert resp.json()["tags"] == ["cat", "snake"]


@pytest.mark.asyncio
async def test_custom_tags_persisted(
    client: AsyncClient, auth_headers: dict[str, str], session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """库中没有的标签按自定义标签（category=custom, is_preset=False）落库。"""
    from app.models import Tag

    resp = await create_dream(client, auth_headers, tags=["purple elephant"])
    assert resp.status_code == 201, resp.text
    async with session_factory() as session:
        tag = await session.scalar(select(Tag).where(Tag.name == "purple elephant"))
    assert tag is not None
    assert tag.category == "custom"
    assert tag.is_preset is False


@pytest.mark.asyncio
async def test_background_extraction(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """后台标签抽取：预置词命中并写入 dream_tags（BackgroundTasks 随响应同步执行完）。"""
    from app.models import Dream, DreamTag, Tag

    # 测试库手动种子预置标签 + 让后台任务会话指向测试库
    async with session_factory() as session:
        await ensure_preset_tags(session)
        await session.commit()
    monkeypatch.setattr("app.db.session.AsyncSessionLocal", session_factory)

    resp = await create_dream(
        client, auth_headers, tags=[], content="I was flying over the ocean and saw a snake."
    )
    assert resp.status_code == 201, resp.text
    dream_id = uuid.UUID(resp.json()["id"])

    async with session_factory() as session:
        names = (
            (
                await session.execute(
                    select(Tag.name)
                    .join(DreamTag, DreamTag.tag_id == Tag.id)
                    .where(DreamTag.dream_id == dream_id)
                )
            )
            .scalars()
            .all()
        )
        assert await session.scalar(select(Dream.id).where(Dream.id == dream_id)) is not None
    assert {"flying", "ocean", "snake"}.issubset(set(names))


@pytest.mark.asyncio
async def test_background_extraction_idempotent(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """重跑抽取任务不产生重复关联（幂等）。"""
    from app.models import DreamTag
    from app.tasks.runner import TASK_REGISTRY

    async with session_factory() as session:
        await ensure_preset_tags(session)
        await session.commit()
    monkeypatch.setattr("app.db.session.AsyncSessionLocal", session_factory)

    resp = await create_dream(client, auth_headers, tags=[], content="I was flying.")
    assert resp.status_code == 201, resp.text
    dream_id = uuid.UUID(resp.json()["id"])

    # 手动重跑同一任务
    await TASK_REGISTRY["extract_dream_tags"]({}, dream_id)

    async with session_factory() as session:
        count = len(
            (
                await session.scalars(
                    select(DreamTag.tag_id).where(DreamTag.dream_id == dream_id)
                )
            ).all()
        )
    assert count == 1


@pytest.mark.asyncio
async def test_second_user_isolated(
    client: AsyncClient, register_payload: dict[str, Any]
) -> None:
    """两名用户各自创建互不可见（所有权隔离的基础冒烟）。"""
    first = await register_user(client, register_payload)
    headers_a = {"Authorization": f"Bearer {first['access_token']}"}
    other_payload = {**register_payload, "email": "other@example.com"}
    second = await register_user(client, other_payload)
    headers_b = {"Authorization": f"Bearer {second['access_token']}"}

    resp = await create_dream(client, headers_a)
    assert resp.status_code == 201, resp.text
    list_a = (await client.get("/api/v1/dreams", headers=headers_a)).json()
    list_b = (await client.get("/api/v1/dreams", headers=headers_b)).json()
    assert list_a["total"] == 1 and list_b["total"] == 0
