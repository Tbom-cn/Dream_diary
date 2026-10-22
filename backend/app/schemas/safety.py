"""安全链路响应模型（文档「三、1」安全链路对外契约）。"""

import uuid

from pydantic import BaseModel


class ReferralOut(BaseModel):
    """单条危机转介资源。"""

    name: str
    contact: str
    url: str
    region_label: str


class ReferralsOut(BaseModel):
    """GET /safety/referrals 响应：关联的安全事件 + 按国家匹配的资源列表。"""

    event_id: uuid.UUID
    flag_type: str
    referrals: list[ReferralOut]
