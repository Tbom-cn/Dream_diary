"""标签相关 Pydantic 模型（预置标签 / 关键词推荐）。"""

from pydantic import BaseModel, Field


class PresetTagOut(BaseModel):
    """预置标签项。"""

    name: str
    category: str


class PresetTagsOut(BaseModel):
    """预置标签响应。"""

    tags: list[PresetTagOut]


class MyTagsOut(BaseModel):
    """「我的常用关键词」响应（含自定义词，按使用频次降序）。"""

    tags: list[str]


class TagSuggestIn(BaseModel):
    """关键词推荐请求：一段梦境描述文本。"""

    text: str = Field(min_length=1, max_length=10000)


class TagSuggestOut(BaseModel):
    """关键词推荐响应：命中的预置标签名（最多 20 个）。"""

    tags: list[str]
