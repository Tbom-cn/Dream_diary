"""B6 RAG 测试：嵌入任务 / 语义检索混合重排 / 来源标注 / 回退策略。"""

import json
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.services.analysis.service as analysis_service
from app.core.config import settings
from app.db.base import utc_now
from app.models import Dream, DreamEmbedding, Emotion, User, UserStatus
from app.services.rag import EmbeddingError, embed_dream, retrieve_context

# ---------------------------------------------------------------------------
# 公共 helper
# ---------------------------------------------------------------------------


async def make_user(
    session_factory: async_sessionmaker[AsyncSession], email: str
) -> User:
    async with session_factory() as session:
        user = User(
            email=email,
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$fakefakesalt$fakefakefake",
            status=UserStatus.active,
            birth_year=1990,
            country="US",
            timezone="America/New_York",
        )
        session.add(user)
        await session.commit()
        return user


async def make_dream(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    *,
    title: str,
    content: str,
    days_ago: float | None = None,
) -> Dream:
    async with session_factory() as session:
        dream = Dream(
            user_id=user_id,
            title=title,
            content=content,
            summary_blurred=content,
            emotion_primary=Emotion.calm,
            emotion_intensity=2,
            occurred_at=utc_now(),
        )
        if days_ago is not None:
            dream.created_at = utc_now() - timedelta(days=days_ago)
        session.add(dream)
        await session.commit()
        return dream


async def _store_embedding(
    session_factory: async_sessionmaker[AsyncSession],
    dream_id: uuid.UUID,
    vector: list[float],
    *,
    model: str = "embed-model-v1",
) -> None:
    async with session_factory() as session:
        session.add(DreamEmbedding(dream_id=dream_id, model=model, embedding=vector))
        await session.commit()


def _install_embed_transport(
    monkeypatch: pytest.MonkeyPatch, handler: Any
) -> dict[str, Any]:
    """给 rag 服务的 httpx 客户端注入 MockTransport，并收集请求元数据。"""
    seen: dict[str, Any] = {}

    def wrapped_handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        try:
            seen["body"] = json.loads(request.content)
        except ValueError:
            seen["body"] = None
        return handler(request)

    transport = httpx.MockTransport(wrapped_handler)
    real_client = httpx.AsyncClient

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_client(**kwargs)

    monkeypatch.setattr("app.services.rag.httpx.AsyncClient", factory)
    return seen


def _enable_rag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "rag_enabled", True)
    monkeypatch.setattr(settings, "rag_embedding_api_key", "secret-key")
    monkeypatch.setattr(settings, "rag_embedding_base_url", "https://embed.test/v1")
    monkeypatch.setattr(settings, "rag_embedding_model", "embed-model-v1")


def _ok_vector_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"embedding": [1.0, 0.0]}]})


@pytest.fixture
def background_to_test_db(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """后台任务延迟读取 app.db.session.AsyncSessionLocal，指向测试库。"""
    monkeypatch.setattr("app.db.session.AsyncSessionLocal", session_factory)


# ---------------------------------------------------------------------------
# embed_dream 后台任务
# ---------------------------------------------------------------------------


async def test_embed_dream_success_stores_vector(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "embed@example.com")
    dream = await make_dream(
        session_factory, user.id, title="Night Flight", content="soaring above the sea"
    )
    _enable_rag(monkeypatch)
    seen = _install_embed_transport(monkeypatch, _ok_vector_handler)

    await embed_dream({}, dream.id, session_factory=session_factory)

    assert seen["url"] == "https://embed.test/v1/embeddings/multimodal"
    assert seen["auth"] == "Bearer secret-key"
    assert seen["body"]["model"] == "embed-model-v1"
    assert seen["body"]["input"] == [
        {"type": "text", "text": "Night Flight\nsoaring above the sea"}
    ]
    async with session_factory() as session:
        row = await session.scalar(
            select(DreamEmbedding).where(DreamEmbedding.dream_id == dream.id)
        )
    assert row is not None
    assert row.model == "embed-model-v1"
    assert row.embedding == [1.0, 0.0]


async def test_embed_dream_handles_multimodal_data_object(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """多模态 API 的 data 是对象 {embedding: [...], object: "embedding"}，非数组。"""
    user = await make_user(session_factory, "embed-nested@example.com")
    dream = await make_dream(session_factory, user.id, title="T", content="c")
    _enable_rag(monkeypatch)
    _install_embed_transport(
        monkeypatch,
        lambda request: httpx.Response(
            200, json={"data": {"embedding": [1.0, 0.0], "object": "embedding"}}
        ),
    )

    await embed_dream({}, dream.id, session_factory=session_factory)

    async with session_factory() as session:
        row = await session.scalar(
            select(DreamEmbedding).where(DreamEmbedding.dream_id == dream.id)
        )
    assert row is not None
    assert row.embedding == [1.0, 0.0]


async def test_embed_dream_idempotent_overwrite(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "embed2@example.com")
    dream = await make_dream(session_factory, user.id, title="T", content="c")
    await _store_embedding(session_factory, dream.id, [0.0, 0.0], model="old-model")
    _enable_rag(monkeypatch)
    _install_embed_transport(monkeypatch, _ok_vector_handler)

    await embed_dream({}, dream.id, session_factory=session_factory)

    async with session_factory() as session:
        rows = (
            (await session.scalars(select(DreamEmbedding))).all()
        )
    assert len([r for r in rows if r.dream_id == dream.id]) == 1
    updated = next(r for r in rows if r.dream_id == dream.id)
    assert updated.model == "embed-model-v1"
    assert updated.embedding == [1.0, 0.0]


async def test_embed_dream_skips_without_key(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "embed3@example.com")
    dream = await make_dream(session_factory, user.id, title="T", content="c")
    monkeypatch.setattr(settings, "rag_embedding_api_key", "")
    assert settings.rag_embedding_api_key == ""
    _install_embed_transport(
        monkeypatch,
        lambda request: (_ for _ in ()).throw(AssertionError("httpx must not be called")),
    )

    await embed_dream({}, dream.id, session_factory=session_factory)  # 不发请求、不落行

    async with session_factory() as session:
        row = await session.scalar(
            select(DreamEmbedding).where(DreamEmbedding.dream_id == dream.id)
        )
    assert row is None


async def test_embed_dream_skips_when_disabled(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """RAG_ENABLED=false：即便已配置密钥也不嵌入、不发请求。"""
    user = await make_user(session_factory, "embed-disabled@example.com")
    dream = await make_dream(session_factory, user.id, title="T", content="c")
    _enable_rag(monkeypatch)
    monkeypatch.setattr(settings, "rag_enabled", False)
    _install_embed_transport(
        monkeypatch,
        lambda request: (_ for _ in ()).throw(AssertionError("httpx must not be called")),
    )

    await embed_dream({}, dream.id, session_factory=session_factory)

    async with session_factory() as session:
        row = await session.scalar(
            select(DreamEmbedding).where(DreamEmbedding.dream_id == dream.id)
        )
    assert row is None


async def test_embed_dream_skips_missing_and_deleted_dream(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "embed4@example.com")
    deleted = await make_dream(session_factory, user.id, title="T", content="c")
    async with session_factory() as session:
        row = await session.get(Dream, deleted.id)
        row.deleted_at = utc_now()
        await session.commit()
    _enable_rag(monkeypatch)
    _install_embed_transport(
        monkeypatch,
        lambda request: (_ for _ in ()).throw(AssertionError("httpx must not be called")),
    )

    await embed_dream({}, uuid.uuid4(), session_factory=session_factory)
    await embed_dream({}, deleted.id, session_factory=session_factory)

    async with session_factory() as session:
        count = len((await session.scalars(select(DreamEmbedding))).all())
    assert count == 0


async def test_embed_dream_http_error_raises_and_no_row(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "embed5@example.com")
    dream = await make_dream(session_factory, user.id, title="T", content="c")
    _enable_rag(monkeypatch)
    _install_embed_transport(monkeypatch, lambda request: httpx.Response(500, text="boom"))

    with pytest.raises(EmbeddingError, match="embedding_http_error"):
        await embed_dream({}, dream.id, session_factory=session_factory)

    async with session_factory() as session:
        row = await session.scalar(
            select(DreamEmbedding).where(DreamEmbedding.dream_id == dream.id)
        )
    assert row is None


async def test_embed_dream_invalid_response_raises(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "embed6@example.com")
    dream = await make_dream(session_factory, user.id, title="T", content="c")
    _enable_rag(monkeypatch)
    _install_embed_transport(
        monkeypatch, lambda request: httpx.Response(200, json={"data": []})
    )

    with pytest.raises(EmbeddingError, match="embedding_invalid_response"):
        await embed_dream({}, dream.id, session_factory=session_factory)


# ---------------------------------------------------------------------------
# retrieve_context：语义检索 / 混合重排 / 来源标注
# ---------------------------------------------------------------------------


async def test_retrieve_context_semantic_ranking_and_top_k(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "rag1@example.com")
    current = await make_dream(
        session_factory, user.id, title="Flying Again", content="flying over the city"
    )
    d_a = await make_dream(
        session_factory, user.id, title="Ocean Depths", content="diving into deep water", days_ago=10
    )
    d_b = await make_dream(
        session_factory, user.id, title="City Chase", content="being chased through streets", days_ago=2
    )
    d_c = await make_dream(
        session_factory, user.id, title="Silent Room", content="sitting in a silent room", days_ago=10
    )
    await _store_embedding(session_factory, d_a.id, [1.0, 0.0])
    await _store_embedding(session_factory, d_b.id, [0.8, 0.6])
    await _store_embedding(session_factory, d_c.id, [0.0, 1.0])
    _enable_rag(monkeypatch)
    monkeypatch.setattr(settings, "rag_top_k", 2)
    _install_embed_transport(monkeypatch, _ok_vector_handler)

    async with session_factory() as session:
        dream = await session.get(Dream, current.id)
        notes = await retrieve_context(session, dream)

    # 混合分：B = 0.7*0.8 + 0.3*1 = 0.86 > A = 0.7*1 + 0.3*0 = 0.70 > C = 0；
    # top_k=2 截断
    assert notes == [
        "[from your dream 'City Chase'] being chased through streets",
        "[from your dream 'Ocean Depths'] diving into deep water",
    ]


async def test_retrieve_context_excludes_self_other_users_and_model_mismatch(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "rag2@example.com")
    other = await make_user(session_factory, "rag2-other@example.com")
    current = await make_dream(session_factory, user.id, title="Current", content="c")
    other_model = await make_dream(
        session_factory, user.id, title="Other Model", content="old vectors", days_ago=1
    )
    await _store_embedding(
        session_factory, other_model.id, [1.0, 0.0], model="other-model"
    )
    foreign = await make_dream(
        session_factory, other.id, title="Foreign Dream", content="not mine", days_ago=1
    )
    await _store_embedding(session_factory, foreign.id, [1.0, 0.0])
    valid = await make_dream(
        session_factory, user.id, title="Valid Dream", content="shared imagery", days_ago=5
    )
    await _store_embedding(session_factory, valid.id, [0.0, 1.0])
    _enable_rag(monkeypatch)
    _install_embed_transport(monkeypatch, _ok_vector_handler)

    async with session_factory() as session:
        dream = await session.get(Dream, current.id)
        notes = await retrieve_context(session, dream)

    assert notes == ["[from your dream 'Valid Dream'] shared imagery"]


async def test_retrieve_context_fallback_titles_without_key(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rag_enabled", True)
    monkeypatch.setattr(settings, "rag_embedding_api_key", "")
    user = await make_user(session_factory, "rag3@example.com")
    other = await make_user(session_factory, "rag3-other@example.com")
    current = await make_dream(session_factory, user.id, title="Current", content="c", days_ago=0.5)
    titles: list[str] = []
    for i in range(6):
        title = f"D{i}"
        titles.append(title)
        await make_dream(session_factory, user.id, title=title, content="x", days_ago=i + 1)
    await make_dream(session_factory, user.id, title="Too Old", content="x", days_ago=40)
    deleted = await make_dream(session_factory, user.id, title="Deleted", content="x", days_ago=1)
    async with session_factory() as session:
        row = await session.get(Dream, deleted.id)
        row.deleted_at = utc_now()
        await session.commit()
    await make_dream(session_factory, other.id, title="Foreign", content="x", days_ago=1)
    assert settings.rag_embedding_api_key == ""

    async with session_factory() as session:
        dream = await session.get(Dream, current.id)
        notes = await retrieve_context(session, dream)

    # 近 30 天、created_at 倒序、限 5 条，排除 current / 已删 / 他人 / 超期
    assert notes == ["D0", "D1", "D2", "D3", "D4"]


async def test_retrieve_context_disabled_returns_empty(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """RAG_ENABLED=false：不检索、不注入任何历史上下文（含近因回退标题）。"""
    user = await make_user(session_factory, "rag-disabled@example.com")
    current = await make_dream(session_factory, user.id, title="Current", content="c")
    await make_dream(session_factory, user.id, title="Recent", content="x", days_ago=1)
    monkeypatch.setattr(settings, "rag_enabled", False)

    async with session_factory() as session:
        dream = await session.get(Dream, current.id)
        notes = await retrieve_context(session, dream)

    assert notes == []


async def test_retrieve_context_fallback_on_embedding_error(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session_factory, "rag4@example.com")
    current = await make_dream(session_factory, user.id, title="Current", content="c")
    await make_dream(session_factory, user.id, title="Recent One", content="x", days_ago=1)
    _enable_rag(monkeypatch)
    _install_embed_transport(monkeypatch, lambda request: httpx.Response(503, text="down"))

    async with session_factory() as session:
        dream = await session.get(Dream, current.id)
        notes = await retrieve_context(session, dream)

    assert notes == ["Recent One"]


async def test_retrieve_context_fallback_when_no_comparable_vectors(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """查询向量可得但库内无同模型向量 → 回退标题。"""
    user = await make_user(session_factory, "rag5@example.com")
    current = await make_dream(session_factory, user.id, title="Current", content="c")
    await make_dream(session_factory, user.id, title="Recent One", content="x", days_ago=1)
    _enable_rag(monkeypatch)
    _install_embed_transport(monkeypatch, _ok_vector_handler)

    async with session_factory() as session:
        dream = await session.get(Dream, current.id)
        notes = await retrieve_context(session, dream)

    assert notes == ["Recent One"]


# ---------------------------------------------------------------------------
# 解读链路注入：personal_meaning 上下文带来源标注
# ---------------------------------------------------------------------------


async def test_interpretation_injects_rag_source_annotation(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RAG 检索命中时，解读 user message 注入 '[from your dream ...]' 来源标注。"""
    _enable_rag(monkeypatch)
    _install_embed_transport(monkeypatch, _ok_vector_handler)

    async with session_factory() as session:
        user_id = await session.scalar(
            select(User.id).where(User.email == "user@example.com")
        )
    hist = await make_dream(
        session_factory, user_id, title="Night Flight", content="soaring above a moonlit ocean", days_ago=3
    )
    await embed_dream({}, hist.id, session_factory=session_factory)

    # 通过 API 创建当前梦境（后台任务链：tags / sanitize / embed）
    resp = await client.post(
        "/api/v1/dreams",
        json={
            "content": "I flew over the ocean again last night.",
            "emotion_primary": "sad",
            "emotion_intensity": 3,
            "visibility": "private",
            "tags": ["dream"],
        },
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    dream_id = resp.json()["id"]

    captured: dict[str, Any] = {}
    real_call_llm = analysis_service.call_llm

    async def spy(session: AsyncSession, **kwargs: Any) -> Any:
        captured["messages"] = kwargs["messages"]
        return await real_call_llm(session, **kwargs)

    monkeypatch.setattr(analysis_service, "call_llm", spy)

    resp = await client.post(f"/api/v1/dreams/{dream_id}/analysis", headers=auth_headers)
    assert resp.status_code == 202, resp.text
    resp = await client.get(f"/api/v1/dreams/{dream_id}/analysis", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"

    user_message = captured["messages"][-1]["content"]
    assert "[from your dream 'Night Flight']" in user_message
