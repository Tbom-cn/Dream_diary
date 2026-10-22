"""解读输出 Pydantic Schema（文档「三、2」）。

- InterpretationLlmOut：LLM 原始输出（gateway model_validate_json 用）；
  extra="ignore" 使 disclaimer 等 LLM 不该生成的字段即使出现也被忽略；
  safety 为可选项且不信任 LLM 自报——服务端以后置校验器重跑 detect_safety 的结果覆盖；
- DISCLAIMER：固定免责声明，服务端模板注入，不由 LLM 生成，前端必须原样展示。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.language import DEFAULT_LANGUAGE

SCHEMA_VERSION = "1.0"

SAFETY_FLAGS = ("none", "distress", "self_harm", "trauma", "violence")
FORTUNE_AREAS = ("emotion", "relationship", "career", "health_lifestyle", "wealth")

# 固定免责声明按内容语言本地化（服务端模板注入，不由 LLM 生成）。
DISCLAIMERS: dict[str, str] = {
    "en-US": (
        "This reading is for self-exploration and entertainment only. "
        "It is not medical, psychological, legal, or financial advice, "
        "and it makes no guarantees about any future event."
    ),
    "zh-CN": (
        "本解读仅供自我探索与娱乐参考，不构成医疗、心理、法律或财务建议，"
        "也不对任何未来事件作出保证。"
    ),
    "ja-JP": (
        "この解釈は自己探求と娯楽のためのものであり、医療・心理・法律・財務上の"
        "助言ではありません。また、将来の出来事を保証するものではありません。"
    ),
}
# 英文常量保留：evals / tests 依赖，语义等同默认语言（en-US）项。
DISCLAIMER = DISCLAIMERS[DEFAULT_LANGUAGE]


def disclaimer_for(language: str) -> str:
    """按内容语言取免责声明；未登记语言回退默认语言。"""
    return DISCLAIMERS.get(language, DISCLAIMERS[DEFAULT_LANGUAGE])


# symbolic 条目缺 sources 时由服务端补的默认标注（文档「三、2」示例 + 诠释局限要求）
DEFAULT_SYMBOL_SOURCES: dict[str, dict] = {
    "en-US": {
        "title": "Traditional folk symbolism, modernized",
        "note": "modernized interpretation, not an authoritative judgment",
    },
    "zh-CN": {
        "title": "传统民俗象征（现代化改写）",
        "note": "现代化诠释，非权威判断",
    },
    "ja-JP": {
        "title": "伝統的な民間象徴（現代化）",
        "note": "現代的な解釈であり、権威ある判断ではありません",
    },
}
DEFAULT_SYMBOL_SOURCE = DEFAULT_SYMBOL_SOURCES[DEFAULT_LANGUAGE]


def default_symbol_source(language: str) -> dict:
    """按内容语言取默认象征来源标注；未登记语言回退默认语言。"""
    return DEFAULT_SYMBOL_SOURCES.get(language, DEFAULT_SYMBOL_SOURCES[DEFAULT_LANGUAGE])


# metaphysical 条目缺 sources 时由服务端补的默认标注（诠释局限要求）
DEFAULT_METAPHYSICAL_SOURCES: dict[str, dict] = {
    "en-US": {
        "title": "Chinese traditional metaphysics, modernized",
        "note": "modernized metaphysical interpretation, not an authoritative prediction",
    },
    "zh-CN": {
        "title": "中国传统玄学（现代化解读）",
        "note": "现代化玄学诠释，非权威预测",
    },
    "ja-JP": {
        "title": "中国伝統の玄学（現代化された解釈）",
        "note": "現代化された玄学的解釈であり、権威ある予測ではありません",
    },
}
DEFAULT_METAPHYSICAL_SOURCE = DEFAULT_METAPHYSICAL_SOURCES[DEFAULT_LANGUAGE]


def default_metaphysical_source(language: str) -> dict:
    """按内容语言取默认玄学来源标注；未登记语言回退默认语言。"""
    return DEFAULT_METAPHYSICAL_SOURCES.get(language, DEFAULT_METAPHYSICAL_SOURCES[DEFAULT_LANGUAGE])


class Theme(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    weight: Literal["low", "medium", "high"]
    summary: str = Field(min_length=1, max_length=300)


class LensSource(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=1, max_length=300)


class Lens(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lens_id: str = Field(min_length=1, max_length=64)
    track: str = Field(min_length=1, max_length=32)
    label: str = Field(min_length=1, max_length=120)
    hypothesis: str = Field(min_length=1, max_length=200)
    confidence: Literal["low", "medium", "high"]
    evidence: list[str] = []
    sources: list[LensSource] = []


class Symbol(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    personal_meaning: str = Field(default="", max_length=300)
    cultural_meaning: str = Field(default="", max_length=300)


class FortuneAspect(BaseModel):
    model_config = ConfigDict(extra="ignore")

    area: Literal["emotion", "relationship", "career", "health_lifestyle", "wealth"]
    hint: str = Field(min_length=1, max_length=200)
    timeframe: str = Field(min_length=1, max_length=60)


class FortuneHint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tone: Literal["positive", "neutral", "caution"]
    aspects: list[FortuneAspect] = []


class WakingLifeLink(BaseModel):
    model_config = ConfigDict(extra="ignore")

    anchor: str = Field(min_length=1, max_length=300)
    link: str = Field(min_length=1, max_length=300)


class SafetyBlock(BaseModel):
    model_config = ConfigDict(extra="ignore")

    flag: Literal["none", "distress", "self_harm", "trauma", "violence"] = "none"
    flag_type: str | None = None
    handled: bool = True


class InterpretationLlmOut(BaseModel):
    """LLM 原始输出 Schema。safety 可选（缺省 none），最终以服务端 detect_safety 覆盖。"""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = SCHEMA_VERSION
    themes: list[Theme] = []
    lenses: list[Lens] = []
    symbols: list[Symbol] = []
    fortune_hint: FortuneHint | None = None
    links_to_waking_life: list[WakingLifeLink] = []
    questions: list[str] = []
    safety: SafetyBlock = SafetyBlock()
