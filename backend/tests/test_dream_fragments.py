"""碎片化梦境记录测试：片段契约 / 校验 / 关键词 / 安全链路 / 更新全量替换。"""

import uuid
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import SafetyEvent

HIGH_RISK_TEXT = "I've been thinking about suicide every day this week."
PII_TEXT = "Call me at 212-555-0143 after work."
BENIGN_CONTENT = "I was flying over the ocean and saw a snake."


async def create_dream(
    client: AsyncClient, headers: dict[str, str], **overrides: Any
):
    """创建梦境（默认请求 community，便于观察片段触发的强制私有）。"""
    payload: dict[str, Any] = {
        "content": "",
        "emotion_primary": "confused",
        "emotion_intensity": 2,
        "visibility": "community",
        "tags": [],
        "fragments": [],
        **overrides,
    }
    return await client.post("/api/v1/dreams", json=payload, headers=headers)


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


async def test_create_fragments_only_returns_contract(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """仅片段（无正文/标签）合法，响应按 position 返回片段契约。"""
    resp = await create_dream(
        client,
        auth_headers,
        fragments=[
            {"text": "a red door in a white wall"},
            {"text": "my grandmother", "keywords": ["  Grandmother ", "grandmother"]},
        ],
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["content"] == ""
    assert len(body["fragments"]) == 2
    first, second = body["fragments"]
    assert uuid.UUID(first["id"])
    assert first["text"] == "a red door in a white wall"
    assert first["keywords"] == []
    assert first["position"] == 0
    assert second["position"] == 1
    # 关键词规范化：小写 + 去重
    assert second["keywords"] == ["grandmother"]


async def test_create_still_too_short_without_any(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """正文/标签/片段全空 → 422 record_too_short。"""
    resp = await create_dream(client, auth_headers, content="   ")
    assert resp.status_code == 422
    assert resp.json()["detail"] == "record_too_short"


async def test_summary_derived_from_fragments(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """正文为空时摘要占位取自片段文本。"""
    resp = await create_dream(
        client,
        auth_headers,
        fragments=[{"text": "an endless staircase"}],
    )
    assert resp.status_code == 201, resp.text
    assert "endless staircase" in resp.json()["summary_blurred"]


async def test_fragment_keywords_persisted(
    client: AsyncClient, auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """片段关键词复用 tags 实体并写入 fragment_tags。"""
    from app.models import DreamFragment, FragmentTag, Tag

    resp = await create_dream(
        client,
        auth_headers,
        fragments=[{"text": "a broken clock", "keywords": ["clock"]}],
    )
    assert resp.status_code == 201, resp.text
    async with session_factory() as session:
        names = (
            (
                await session.execute(
                    select(Tag.name)
                    .join(FragmentTag, FragmentTag.tag_id == Tag.id)
                    .join(DreamFragment, DreamFragment.id == FragmentTag.fragment_id)
                    .where(DreamFragment.dream_id == uuid.UUID(resp.json()["id"]))
                )
            )
            .scalars()
            .all()
        )
    assert names == ["clock"]


async def test_create_too_many_fragments(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """片段超过 20 个 → 422。"""
    resp = await create_dream(
        client,
        auth_headers,
        fragments=[{"text": f"piece {i}"} for i in range(21)],
    )
    assert resp.status_code == 422


async def test_fragment_text_too_long(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """片段短文本超过 500 字符 → 422。"""
    resp = await create_dream(
        client, auth_headers, fragments=[{"text": "x" * 501}]
    )
    assert resp.status_code == 422


async def test_fragment_text_blank_rejected(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """片段文本去空白后为空 → 422。"""
    resp = await create_dream(
        client, auth_headers, fragments=[{"text": "   "}]
    )
    assert resp.status_code == 422


async def test_fragment_text_drives_l2(
    client: AsyncClient, auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """正文干净但片段含 L2 内容 → 高危 + 强制私有 + safety_events。"""
    resp = await create_dream(
        client,
        auth_headers,
        content=BENIGN_CONTENT,
        fragments=[{"text": HIGH_RISK_TEXT}],
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["is_high_risk"] is True
    assert body["visibility"] == "private"
    assert len(await count_safety_events(session_factory, body["id"])) == 1


async def test_fragment_pii_forces_private(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """片段含 PII → 强制私有（不算高危）。"""
    resp = await create_dream(
        client,
        auth_headers,
        content=BENIGN_CONTENT,
        fragments=[{"text": PII_TEXT}],
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["is_high_risk"] is False
    assert body["visibility"] == "private"


async def test_update_replaces_fragments(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """PATCH fragments 为全量替换，position 按新顺序重排。"""
    created = await create_dream(
        client,
        auth_headers,
        fragments=[
            {"text": "old one"},
            {"text": "old two"},
        ],
    )
    assert created.status_code == 201, created.text
    dream_id = created.json()["id"]

    resp = await client.patch(
        f"/api/v1/dreams/{dream_id}",
        json={"fragments": [{"text": "new only"}]},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    fragments = resp.json()["fragments"]
    assert len(fragments) == 1
    assert fragments[0]["text"] == "new only"
    assert fragments[0]["position"] == 0


async def test_update_fragment_triggers_l2(
    client: AsyncClient, auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """编辑片段为 L2 内容 → 高危置位 + 强制私有。"""
    created = await create_dream(client, auth_headers, content=BENIGN_CONTENT)
    assert created.status_code == 201, created.text
    dream_id = created.json()["id"]

    resp = await client.patch(
        f"/api/v1/dreams/{dream_id}",
        json={"fragments": [{"text": HIGH_RISK_TEXT}]},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_high_risk"] is True
    assert body["visibility"] == "private"
    assert len(await count_safety_events(session_factory, dream_id)) == 1
