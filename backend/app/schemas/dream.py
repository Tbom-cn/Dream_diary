"""梦境记录 Pydantic 模型（请求/响应契约，API 错误信息英文）。"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.dream import DreamVisibility, Emotion, RecordSource
from app.services.safety.pii import redact_pii

# 摘要占位截断长度（里程碑 5 接入 PII 检测 + 小模型摘要后替换）
_SUMMARY_MAX_CHARS = 160
# 单个片段短文本上限（碎片化记录：只言片语，不追求完整叙述）
_FRAGMENT_MAX_CHARS = 500


def build_summary(
    content: str, tag_names: list[str], fragment_texts: list[str] | None = None
) -> str:
    """朴素摘要占位：PII 掩码（摘要是对外暴露面，先掩码再截断）后截断正文；
    正文为空时用片段文本拼接，再空用标签拼接，再空用语音占位。"""
    text = content.strip()
    if not text and fragment_texts:
        text = " ".join(t.strip() for t in fragment_texts if t.strip())
    if not text and tag_names:
        text = ", ".join(tag_names)
    if not text:
        text = "Voice entry"
    text, _ = redact_pii(text)
    if len(text) > _SUMMARY_MAX_CHARS:
        text = text[: _SUMMARY_MAX_CHARS - 3] + "..."
    return text


def build_blurred_content(
    content: str, fragment_texts: list[str] | None = None
) -> str:
    """完整脱敏正文：PII 掩码（对外暴露面先掩码）后不再截断，供社区卡片详情
    完整展示梦境原文；正文与片段并存时先正文后片段（空格连接，一并掩码），
    正文为空时只用片段拼接，均为空返回空串（由前端条件渲染）。"""
    text = content.strip()
    extra = " ".join(t.strip() for t in fragment_texts or [] if t.strip())
    if extra:
        text = f"{text} {extra}".strip()
    if not text:
        return ""
    redacted, _ = redact_pii(text)
    return redacted


def normalize_tag_names(raw_tags: list[str]) -> list[str]:
    """标签规范化：去空白、小写、去空项与去重（保持顺序），单条 1-40 字符。"""
    names: list[str] = []
    for raw in raw_tags:
        name = raw.strip().lower()
        if not name:
            continue
        if len(name) > 40:
            raise ValueError("each tag must be at most 40 characters")
        if name not in names:
            names.append(name)
    return names


class FragmentIn(BaseModel):
    """片段输入：短文本 + 可选关键词（关键词复用标签规范化，最多 5 个）。"""

    text: str = Field(min_length=1, max_length=_FRAGMENT_MAX_CHARS)
    keywords: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("text", mode="before")
    @classmethod
    def _strip_text(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @field_validator("keywords", mode="before")
    @classmethod
    def _normalize_keywords(cls, v: list[str]) -> list[str]:
        return normalize_tag_names(v)


class FragmentOut(BaseModel):
    """片段响应：关键词已展开为名称列表（按名称排序）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    keywords: list[str] = []
    position: int

    @field_validator("keywords", mode="before")
    @classmethod
    def _keywords_to_names(cls, v: object) -> list[str]:
        """兼容 ORM relationship（list[Tag]）与已展开的 list[str] 两种输入。"""
        if v is None:
            return []
        return [t.name if hasattr(t, "name") else t for t in v]  # type: ignore[union-attr]


class DreamCreate(BaseModel):
    """创建梦境请求。content / tags / fragments 不可同时为空（路由层校验 record_too_short）。"""

    title: str | None = Field(default=None, max_length=120)
    content: str = Field(default="", max_length=20000)
    emotion_primary: Emotion
    emotion_intensity: int = Field(ge=1, le=5)
    # 不传则服务端取当前时间
    occurred_at: datetime | None = None
    source: RecordSource = RecordSource.manual
    # 里程碑 7：不传时按用户 community_default_public 全局默认解析
    visibility: DreamVisibility | None = None
    tags: list[str] = Field(default_factory=list, max_length=5)
    # 碎片化记录：醒来只记得零散片段时的结构化记录单位
    fragments: list[FragmentIn] = Field(default_factory=list, max_length=20)

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, v: list[str]) -> list[str]:
        return normalize_tag_names(v)


class DreamUpdate(BaseModel):
    """更新梦境（PATCH 语义，全部可选）；tags / fragments 提供时为全量替换。"""

    title: str | None = Field(default=None, max_length=120)
    content: str | None = Field(default=None, max_length=20000)
    emotion_primary: Emotion | None = None
    emotion_intensity: int | None = Field(default=None, ge=1, le=5)
    occurred_at: datetime | None = None
    visibility: DreamVisibility | None = None
    tags: list[str] | None = Field(default=None, max_length=5)
    fragments: list[FragmentIn] | None = Field(default=None, max_length=20)

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_tag_names(v)


class DreamOut(BaseModel):
    """梦境响应；tags 与 fragments 已展开。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    content: str
    summary_blurred: str
    emotion_primary: Emotion
    emotion_intensity: int
    occurred_at: datetime
    source: RecordSource
    visibility: DreamVisibility
    is_high_risk: bool
    tags: list[str] = []
    fragments: list[FragmentOut] = []
    created_at: datetime
    updated_at: datetime

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_to_names(cls, v: object) -> list[str]:
        """兼容 ORM relationship（list[Tag]）与已展开的 list[str] 两种输入。"""
        if v is None:
            return []
        return [t.name if hasattr(t, "name") else t for t in v]  # type: ignore[union-attr]


class DreamListOut(BaseModel):
    """分页列表响应（created_at 倒序）。"""

    items: list[DreamOut]
    total: int
    page: int
    page_size: int
