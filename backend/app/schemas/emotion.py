"""情绪相关 Pydantic 模型。"""

from pydantic import BaseModel


class MyEmotionsOut(BaseModel):
    """「我常用的情绪」响应（只含用过的情绪，按使用频次降序）。"""

    emotions: list[str]
