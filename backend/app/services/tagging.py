"""标签抽取服务与后台任务（文档「四、6」标签与里程碑 4）。

- LLM 通道（llm_provider=openai_compatible 且配置 key）：经网关 small 档抽取，
  结果与预置标签库交集（只保留预置标签），temperature=0.4；
- 规则通道（dev / LLM 失败兜底）：对文本做词边界匹配预置标签库；
- 后台任务 extract_dream_tags 注册进 TASK_REGISTRY，经 run_in_background 提交；
  生产形态切 ARQ 时业务代码不变（文档「四、2」降级策略）。
"""

import logging
import re
import uuid
from collections.abc import Callable

from pydantic import BaseModel
from sqlalchemy import select

from app.core.config import settings
from app.models.dream import Dream
from app.models.tag import DreamTag, Tag
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)

# 非字母数字（含连字符等）折叠为单个空格，用于词边界匹配
_NON_WORD = re.compile(r"[^a-z0-9]+")

_TAGS_PROMPT_VERSION = "tags-v1"
_TAGS_SYSTEM_PROMPT = (
    "You tag dream journal entries. Choose at most 5 tags, ONLY from the preset "
    "tag vocabulary below. Copy tag names exactly as listed. Respond as JSON: "
    '{"tags": ["tag1", "tag2"]}.'
)


class _TagsOut(BaseModel):
    """LLM 标签抽取 Schema：网关按此校验，格式不符触发 schema_failed 重试。"""

    tags: list[str]


def normalize_text(text: str) -> str:
    """小写 + 非字母数字折叠为单空格 + 首尾补空格（让 " word " 匹配成为词边界匹配）。"""
    return f" {_NON_WORD.sub(' ', text.lower()).strip()} "


def match_tags(text: str, preset_names: list[str]) -> list[str]:
    """在文本中按词边界匹配预置标签名，命中结果保持预置库传入顺序。"""
    normalized = normalize_text(text)
    matched: list[str] = []
    for name in preset_names:
        if normalize_text(name) in normalized:
            matched.append(name)
    return matched


async def _llm_extract_tags(
    session, dream: Dream, text: str, preset_names: list[str]
) -> list[str]:
    """LLM 标签抽取：结果归一化后与预置库取交集；失败返回空列表走规则兜底。

    记账沿用任务会话；LLM 全部候选耗尽时先 commit 保留失败账本行（全量留痕）。
    """
    from app.services.llm.gateway import LlmGatewayError, call_llm

    allowed = {normalize_text(name): name for name in preset_names}
    try:
        result = await call_llm(
            session,
            task="extract_tags",
            tier="small",
            temperature=0.4,
            messages=[
                {
                    "role": "system",
                    "content": f"{_TAGS_SYSTEM_PROMPT}\nPreset tags: {', '.join(preset_names)}",
                },
                {
                    "role": "user",
                    "content": f"Dream title: {dream.title or '(none)'}\n\nDream content:\n{text}",
                },
            ],
            prompt_version=_TAGS_PROMPT_VERSION,
            schema=_TagsOut,
            user_id=dream.user_id,
            dream_id=dream.id,
        )
    except LlmGatewayError:
        logger.exception(
            "extract_dream_tags: llm extraction failed, falling back to rules: dream=%s",
            dream.id,
        )
        await session.commit()  # 保留失败账本行
        return []
    matched: list[str] = []
    for raw in result.data.tags:
        name = allowed.get(normalize_text(str(raw)))
        if name and name not in matched:
            matched.append(name)
    return matched


@register_task("extract_dream_tags")
async def extract_dream_tags(
    ctx: dict, dream_id: uuid.UUID, session_factory: Callable | None = None
) -> None:
    """后台任务：为新梦境抽取标签并落 dream_tags（幂等）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev 内联形态传 {}），下同。
    session_factory 仅供测试注入；运行时延迟读取 app.db.session.AsyncSessionLocal，
    使测试可通过 monkeypatch 指向内存库。
    """
    import app.db.session as db_session_mod  # 延迟导入：支持测试替换会话工厂

    factory = session_factory or db_session_mod.AsyncSessionLocal
    async with factory() as session:
        dream = await session.scalar(
            select(Dream).where(Dream.id == dream_id, Dream.deleted_at.is_(None))
        )
        if dream is None:
            return
        preset_names = list(
            (await session.scalars(select(Tag.name).where(Tag.is_preset.is_(True)))).all()
        )
        text = " ".join(
            t for t in [dream.title or "", dream.content, *(f.text for f in dream.fragments)] if t
        )
        matched: list[str] = []
        if settings.llm_provider == "openai_compatible" and settings.llm_api_key:
            matched = await _llm_extract_tags(session, dream, text, preset_names)
        if not matched:
            matched = match_tags(text, preset_names)  # dev / LLM 失败兜底
        if not matched:
            return
        # 已有关联跳过（任务可能重跑，幂等）
        existing_ids = set(
            (
                await session.scalars(
                    select(Tag.id)
                    .join(DreamTag, DreamTag.tag_id == Tag.id)
                    .where(DreamTag.dream_id == dream.id)
                )
            ).all()
        )
        tag_rows = (await session.scalars(select(Tag).where(Tag.name.in_(matched)))).all()
        for tag in tag_rows:
            if tag.id not in existing_ids:
                session.add(DreamTag(dream_id=dream.id, tag_id=tag.id))
        await session.commit()
        logger.info("extract_dream_tags: dream=%s matched=%s", dream_id, matched)
