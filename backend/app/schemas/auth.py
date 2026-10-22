"""认证相关 Pydantic 模型（请求/响应契约，API 错误信息英文）。"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.language import DEFAULT_LANGUAGE
from app.models.user import UserStatus


class ConsentIn(BaseModel):
    """注册时的三同意项；服务端要求全部为 true 才放行。"""

    terms_of_service: bool
    privacy_policy: bool
    age_declaration: bool


class RegisterIn(BaseModel):
    """注册请求：年龄门槛 + 同意项 + 强密码。"""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    # 服务端按当前年份计算年龄，< 18 拒绝注册（age_gate_failed）
    birth_year: int = Field(ge=1900, le=2100)
    country: str = Field(min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$")
    timezone: str = Field(min_length=1, max_length=64)
    consents: ConsentIn
    # 内容语言（AI 解读/追问输出语言）：缺省按请求 Accept-Language 归一化，再缺省 en-US
    language: str | None = Field(default=None, max_length=16)
    # 里程碑 10：分享落地页 CTA 带入的转介归因（/register?ref={token}），可为空
    referrer_share_token: str | None = Field(default=None, max_length=64)


class RefreshIn(BaseModel):
    refresh_token: str


class TokenPairOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class MeOut(BaseModel):
    """当前登录用户信息。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    status: UserStatus
    birth_year: int
    country: str
    timezone: str
    # 内容语言（AI 解读/追问输出语言）
    language: str = DEFAULT_LANGUAGE
    created_at: datetime
    # 里程碑 7：社区设置（注册路径手工构造 RegisterOut 时依赖以下默认值）
    community_default_public: bool = True
    display_name: str | None = None
    anonymous_alias: str | None = None


class PreferencesIn(BaseModel):
    """更新个人偏好：目前仅内容语言（其余外部输入先经 normalize_language 归一化）。"""

    language: str = Field(min_length=2, max_length=16)


class PreferencesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    language: str


class DisplayNameUpdateIn(BaseModel):
    """更新社区展示名：1~20 字符，仅允许字母/数字/中文/下划线/连字符。"""

    display_name: str = Field(min_length=1, max_length=20, pattern=r"^[\w\u4e00-\u9fff\-]+$")


class RegisterOut(MeOut):
    """注册响应：auto-verify 模式下附带 token，客户端可直接进入应用。"""

    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str | None = None
