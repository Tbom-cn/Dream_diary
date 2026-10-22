"""解读 API 请求/响应模型（里程碑 6）。"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AnalysisOut(BaseModel):
    """解读单条响应；payload 仅在 status=ready 时非空（pending/failed 为 null）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dream_id: uuid.UUID
    version: int
    is_current: bool
    status: str
    schema_version: str
    payload: dict | None
    model_used: str | None
    prompt_version: str
    lens_set: str
    # 生成时内容语言快照：前端据此判断「内容语言 ≠ 当前 UI 语言」并提示重新生成
    language: str
    # 解读过时标记：正文/片段在解读后被编辑过（content_hash 与当前内容不一致）→ True。
    # 仅 GET 计算返回；发起解读的 pending 响应恒为 False。NULL 指纹（存量解读）不过时。
    is_stale: bool = False
    created_at: datetime


class AnalysisFeedbackIn(BaseModel):
    """满意度反馈：helpful=false 时可选 reason_code（前端固定预设码）。"""

    helpful: bool
    reason_code: str | None = Field(default=None, max_length=32)


class AnalysisFeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    analysis_id: uuid.UUID
    helpful: bool
    reason_code: str | None


class FollowUpIn(BaseModel):
    """追问请求：单条问题文本（长度上限服务端按 QUESTION_MAX_CHARS 校验）。"""

    content: str = Field(min_length=1, max_length=500)


class AnalysisMessageOut(BaseModel):
    """追问消息单条响应（safety_flag：None / "language"）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    safety_flag: str | None
    created_at: datetime
