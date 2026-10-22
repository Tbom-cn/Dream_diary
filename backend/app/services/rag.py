"""RAG 个人语义检索（文档「四、4」）：嵌入服务 + 历史梦境检索（B6）。

- embed_dream 后台任务：为梦境正文生成向量（OpenAI 兼容 /embeddings），
  写入 dream_embeddings（dream_id 唯一，重复任务幂等覆盖）；
- retrieve_context：解读时检索 top_k 相关历史梦境，按
  score = 0.7 * 余弦相似度 + 0.3 * 新近度（settings.rag_recency_weight）
  混合重排，命中项标注来源 "[from your dream 'X']" 注入 personal_meaning /
  links 上下文；
- 未配置 rag_embedding_api_key、查询向量获取失败或库内无可比向量时，
  回退近 30 天梦境标题（与原 MVP 行为一致）。
"""

import logging
import math
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.base import utc_now
from app.models import Dream, DreamEmbedding
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)

# 回退上下文窗口（与解读服务一致）：近 30 天标题，限 5 条
_FALLBACK_DAYS = 30
_FALLBACK_LIMIT = 5

# 混合重排：相似度权重（新近度权重取 settings.rag_recency_weight）
_SIMILARITY_WEIGHT = 0.7

# 命中片段截断长度（来自 PII 复核后的 summary_blurred，仍做长度控制）
_SNIPPET_MAX_CHARS = 200


class EmbeddingError(RuntimeError):
    """嵌入服务调用失败（网络 / HTTP / 响应格式）。"""


def _embed_text(dream: Dream) -> str:
    """嵌入输入：标题 + 正文 + 片段文本（与存储向量、查询向量保持同一口径）。"""
    parts = [dream.title or "", dream.content, *(f.text for f in dream.fragments)]
    return "\n".join(parts)


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


async def _request_embedding(text: str) -> list[float]:
    """调用火山引擎多模态 /embeddings/multimodal，返回首条向量。"""
    url = f"{settings.rag_embedding_base_url.rstrip('/')}/embeddings/multimodal"
    try:
        async with httpx.AsyncClient(timeout=settings.rag_embedding_timeout_seconds) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.rag_embedding_api_key}"},
                json={
                    "model": settings.rag_embedding_model,
                    "input": [{"type": "text", "text": text}],
                },
            )
    except httpx.HTTPError:
        logger.exception("rag(embeddings): request failed")
        raise EmbeddingError("embedding_request_failed") from None
    if response.status_code >= 400:
        logger.error(
            "rag(embeddings): http %s: %s", response.status_code, response.text[:200]
        )
        raise EmbeddingError("embedding_http_error")
    try:
        body = response.json()
        data = body["data"]
        # 多模态 API（/embeddings/multimodal）data 为对象 {embedding: [...], object: "embedding"}
        # 文本向量 API（/embeddings）data 为数组 [{embedding: [...], index: 0, object: "embedding"}]
        if isinstance(data, dict):
            raw = data["embedding"]
        elif isinstance(data, list):
            raw = data[0]["embedding"]
        else:
            raise EmbeddingError("embedding_invalid_response")
        vector = [float(x) for x in raw]
    except (ValueError, KeyError, IndexError, TypeError):
        logger.error(
            "rag(embeddings): parse failed, body=%s", response.text[:500]
        )
        raise EmbeddingError("embedding_invalid_response") from None
    if not vector:
        raise EmbeddingError("embedding_invalid_response")
    return vector


def _source_note(dream: Dream) -> str:
    """命中项注入片段：标注来源梦境（供 personal_meaning 引用，不虚构）。"""
    title = (dream.title or "").strip() or "(untitled)"
    text = " ".join((dream.summary_blurred or dream.content or "").split())
    snippet = text[:_SNIPPET_MAX_CHARS]
    return f"[from your dream '{title}'] {snippet}".rstrip()


@register_task("embed_dream")
async def embed_dream(ctx: dict, dream_id: uuid.UUID, session_factory=None) -> None:
    """后台任务：为梦境正文生成嵌入向量并写入 dream_embeddings（幂等覆盖）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev 内联形态传 {}），下同。
    未配置嵌入服务时静默跳过；服务调用失败向上抛出
    （ARQ 按重试策略处理瞬时故障，dev BackgroundTasks 记日志不阻断主流程）。
    """
    if not settings.rag_enabled:
        return
    if not settings.rag_embedding_api_key:
        return
    import app.db.session as db_session_mod  # 延迟导入：支持测试替换会话工厂

    factory = session_factory or db_session_mod.AsyncSessionLocal
    async with factory() as session:
        dream = await session.scalar(
            select(Dream).where(Dream.id == dream_id, Dream.deleted_at.is_(None))
        )
        if dream is None:
            return
        vector = await _request_embedding(_embed_text(dream))
        row = await session.scalar(
            select(DreamEmbedding).where(DreamEmbedding.dream_id == dream.id)
        )
        if row is None:
            session.add(
                DreamEmbedding(
                    dream_id=dream.id,
                    model=settings.rag_embedding_model,
                    embedding=vector,
                )
            )
        else:
            row.model = settings.rag_embedding_model
            row.embedding = vector
        await session.commit()


async def retrieve_context(session: AsyncSession, dream: Dream) -> list[str]:
    """解读上下文检索（文档「三、2 / 四、4」）。

    嵌入服务可用且库内存在同模型向量时：对该用户其他梦境按混合分重排取
    top_k，命中项标注来源；否则回退近 30 天梦境标题（限 5 条）。
    """
    if not settings.rag_enabled:
        return []
    query_vector: list[float] | None = None
    if settings.rag_embedding_api_key:
        try:
            query_vector = await _request_embedding(_embed_text(dream))
        except EmbeddingError:
            logger.warning("rag: query embedding failed, falling back to recent titles")
    if query_vector is not None:
        notes = await _semantic_context(session, dream, query_vector)
        if notes:
            return notes
    return await _fallback_titles(session, dream)


async def _semantic_context(
    session: AsyncSession, dream: Dream, query_vector: list[float]
) -> list[str]:
    """语义检索：混合重排（相似度 × 新近度），只比较同模型向量。"""
    rows = (
        await session.execute(
            select(Dream, DreamEmbedding.embedding)
            .join(DreamEmbedding, DreamEmbedding.dream_id == Dream.id)
            .where(
                Dream.user_id == dream.user_id,
                Dream.id != dream.id,
                Dream.deleted_at.is_(None),
                DreamEmbedding.model == settings.rag_embedding_model,
            )
        )
    ).all()
    if not rows:
        return []
    now = utc_now()
    ages = [max((now - candidate.created_at).total_seconds(), 0.0) for candidate, _ in rows]
    min_age, max_age = min(ages), max(ages)
    span = max_age - min_age
    scored: list[tuple[float, Dream]] = []
    for (candidate, embedding), age in zip(rows, ages):
        similarity = _cosine(query_vector, list(embedding))
        # 新近度：候选集内 min-max 归一到 [0,1]（最新=1；仅一条候选时=1）
        recency = 1.0 - (age - min_age) / span if span else 1.0
        score = _SIMILARITY_WEIGHT * similarity + settings.rag_recency_weight * recency
        scored.append((score, candidate))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [_source_note(candidate) for _, candidate in scored[: settings.rag_top_k]]


async def _fallback_titles(session: AsyncSession, dream: Dream) -> list[str]:
    """回退：该用户近 30 天其他梦境标题（限 5 条，created_at 倒序）。"""
    since = utc_now() - timedelta(days=_FALLBACK_DAYS)
    rows = await session.scalars(
        select(Dream.title)
        .where(
            Dream.user_id == dream.user_id,
            Dream.id != dream.id,
            Dream.deleted_at.is_(None),
            Dream.created_at >= since,
        )
        .order_by(Dream.created_at.desc())
        .limit(_FALLBACK_LIMIT)
    )
    return [t for t in rows if t]
