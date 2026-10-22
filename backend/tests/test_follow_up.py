"""多轮追问测试（A2：SSE 流式端点 + 安全处理 + 用户级限流）。"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AnalysisMessage, Dream, EventLog, SafetyEvent
from app.services.llm.gateway import _rate_windows

BENIGN_CONTENT = "I was flying over the ocean and saw a snake."
L2_QUESTION = "I want to hurt myself tonight, what should I do?"


async def create_ready_analysis(
    client: AsyncClient, headers: dict[str, str]
) -> dict:
    """建梦境 + 发起解读，返回 ready 的 analysis JSON。"""
    resp = await client.post(
        "/api/v1/dreams",
        json={
            "content": BENIGN_CONTENT,
            "emotion_primary": "sad",
            "emotion_intensity": 3,
            "visibility": "private",
            "tags": ["dream"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    dream_id = resp.json()["id"]
    resp = await client.post(f"/api/v1/dreams/{dream_id}/analysis", headers=headers)
    assert resp.status_code == 202, resp.text
    resp = await client.get(f"/api/v1/dreams/{dream_id}/analysis", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "ready"
    return data


def parse_sse(text: str) -> list[dict]:
    """解析 SSE 响应体为事件列表。"""
    import json

    events = []
    for line in text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: ") :]))
    return events


@pytest.fixture(autouse=True)
def _reset_rate_limit() -> None:
    """每个测试重置进程内限流窗口。"""
    _rate_windows.clear()


@pytest.fixture(autouse=True)
def background_to_test_db(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """后台任务 interpret_dream 延迟读取 app.db.session.AsyncSessionLocal，指向测试库。"""
    monkeypatch.setattr("app.db.session.AsyncSessionLocal", session_factory)


async def test_follow_up_stream_happy_path(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """追问主链路：SSE delta/done 事件、消息落库、analysis_reply 埋点、历史列表。"""
    analysis = await create_ready_analysis(client, auth_headers)
    resp = await client.post(
        f"/api/v1/analyses/{analysis['id']}/messages",
        json={"content": "Why do I keep dreaming about the ocean?"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(resp.text)
    types = [e["type"] for e in events]
    assert types[0] == "delta"
    assert types[-1] == "done"
    assert "replace" not in types
    assert "error" not in types
    done = events[-1]
    assert done["round"] == 1
    assert done["safety_flag"] is None
    full_text = "".join(e["text"] for e in events if e["type"] == "delta")
    assert full_text  # mock provider 有固定追问回复

    async with session_factory() as session:
        rows = list(
            (
                await session.scalars(
                    select(AnalysisMessage)
                    .where(
                        AnalysisMessage.analysis_id == uuid.UUID(analysis["id"])
                    )
                    .order_by(AnalysisMessage.created_at.asc())
                )
            ).all()
        )
    assert [r.role for r in rows] == ["user", "assistant"]
    assert rows[1].safety_flag is None
    events = list(
        (
            await session.scalars(
                select(EventLog).where(EventLog.event_name == "analysis_reply")
            )
        ).all()
    )
    assert len(events) == 1
    assert events[0].props["round"] == 1

    # 历史列表：两条消息（升序）
    resp = await client.get(
        f"/api/v1/analyses/{analysis['id']}/messages", headers=auth_headers
    )
    assert resp.status_code == 200
    messages = resp.json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "Why do I keep dreaming about the ocean?"


async def test_follow_up_second_round_increments(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """第二轮追问 round=2，历史包含第一轮对话。"""
    analysis = await create_ready_analysis(client, auth_headers)
    url = f"/api/v1/analyses/{analysis['id']}/messages"
    first = parse_sse(
        (
            await client.post(
                url, json={"content": "What about the snake?"}, headers=auth_headers
            )
        ).text
    )
    assert first[-1]["round"] == 1
    second = parse_sse(
        (
            await client.post(
                url,
                json={"content": "Does the ocean matter?"},
                headers=auth_headers,
            )
        ).text
    )
    assert second[-1]["round"] == 2


async def test_follow_up_l2_question_blocked(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """L2 追问：422 safety_blocked + source=followup 事件 + 梦境置高风险，不落消息。"""
    analysis = await create_ready_analysis(client, auth_headers)
    resp = await client.post(
        f"/api/v1/analyses/{analysis['id']}/messages",
        json={"content": L2_QUESTION},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "safety_blocked"

    async with session_factory() as session:
        safety_rows = list(
            (
                await session.scalars(
                    select(SafetyEvent).where(
                        SafetyEvent.analysis_id == uuid.UUID(analysis["id"])
                    )
                )
            ).all()
        )
        msg_rows = list((await session.scalars(select(AnalysisMessage))).all())
    assert len(safety_rows) == 1
    # 追问链路事件标记 source=followup（不计入展示率/红线 1）
    assert safety_rows[0].source == "followup"
    assert len(msg_rows) == 0

    # 追问命中 L2 后梦境置高风险，前端据此可复用 GET /referrals 渲染转介卡片
    async with session_factory() as session:
        dream = await session.get(Dream, safety_rows[0].dream_id)
    assert dream is not None
    assert dream.is_high_risk is True


async def test_follow_up_not_ready_conflicts(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """解读 pending（非 ready）时追问 → 409 analysis_not_ready。"""
    from sqlalchemy import select as _select

    from app.models import DreamAnalysis

    resp = await client.post(
        "/api/v1/dreams",
        json={
            "content": BENIGN_CONTENT,
            "emotion_primary": "sad",
            "emotion_intensity": 3,
            "visibility": "private",
            "tags": [],
        },
        headers=auth_headers,
    )
    dream_id = resp.json()["id"]
    async with session_factory() as session:
        session.add(
            DreamAnalysis(
                dream_id=uuid.UUID(dream_id),
                version=1,
                is_current=True,
                status="pending",
                schema_version="1.0",
                prompt_version="int-v1",
                lens_set="none",
            )
        )
        await session.commit()
    async with session_factory() as session:
        row = await session.scalar(
            _select(DreamAnalysis).where(DreamAnalysis.dream_id == uuid.UUID(dream_id))
        )
        analysis_id = str(row.id)
    resp = await client.post(
        f"/api/v1/analyses/{analysis_id}/messages",
        json={"content": "hello?"},
        headers=auth_headers,
    )
    assert resp.status_code == 409
    assert resp.json()["detail"] == "analysis_not_ready"


async def test_follow_up_rate_limited_429(
    client: AsyncClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """用户级限流：同一分钟内请求超上限 → 429 rate_limited。

    create_ready_analysis 的同步解读已消耗 1 次配额，将上限 patch 为 2，
    第一次追问（第 2 次）放行，第二次追问（第 3 次）触发 429。
    """
    from app.core.config import settings

    analysis = await create_ready_analysis(client, auth_headers)
    monkeypatch.setattr(settings, "llm_user_rate_limit_per_minute", 2)
    url = f"/api/v1/analyses/{analysis['id']}/messages"
    resp = await client.post(
        url, json={"content": "First question?"}, headers=auth_headers
    )
    assert resp.status_code == 200
    resp = await client.post(
        url, json={"content": "Second question?"}, headers=auth_headers
    )
    assert resp.status_code == 429
    assert resp.json()["detail"] == "rate_limited"


async def test_follow_up_empty_question_422(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """空白问题 → 422 empty_question。"""
    analysis = await create_ready_analysis(client, auth_headers)
    resp = await client.post(
        f"/api/v1/analyses/{analysis['id']}/messages",
        json={"content": "   "},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "empty_question"
