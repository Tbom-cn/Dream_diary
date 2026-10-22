"""设备推送令牌相关 Pydantic 模型。"""

from typing import Literal

from pydantic import BaseModel, Field


class PushTokenRegisterIn(BaseModel):
    """注册推送令牌请求（与 iOS 端 devicesApi.registerPushToken 对齐）。"""

    token: str = Field(min_length=1, max_length=255)
    platform: Literal["ios", "android"]
    device_id: str | None = Field(default=None, max_length=128)
    app_version: str | None = Field(default=None, max_length=32)


class PushTokenRegisterOut(BaseModel):
    """注册推送令牌响应：status=registered（新建）/ updated（改判归属或刷新元信息）。"""

    status: str
