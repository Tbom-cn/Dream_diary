"""语音转写（ASR）Pydantic 模型。"""

from pydantic import BaseModel


class TranscribeOut(BaseModel):
    """转写响应：transcript 供用户编辑后提交；provider 标识引擎（dev 为 mock）。"""

    transcript: str
    provider: str
