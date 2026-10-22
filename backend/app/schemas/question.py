"""引导问题 Pydantic 模型（记录向导第 3 步：依据所选情绪/关键词经 AI 生成）。

与前端 Record.tsx 的向导状态对应：情绪必选（含强度），关键词可选（最多 5 个）；
无关键词时前端直接使用通用引导问题，不调用本接口。
"""

from pydantic import BaseModel, Field

from app.models.dream import Emotion


class GuidedQuestionsIn(BaseModel):
    """引导问题请求：情绪（必选）+ 强度 + 已选关键词（至少 1 个，最多 5 个）。"""

    emotion_primary: Emotion
    emotion_intensity: int = Field(default=3, ge=1, le=5)
    keywords: list[str] = Field(min_length=1, max_length=5)


class GuidedQuestionsOut(BaseModel):
    """引导问题响应：面向记录的开放式问题（AI 生成失败时为空，前端回退通用问题）。"""

    questions: list[str]
